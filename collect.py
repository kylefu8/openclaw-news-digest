#!/usr/bin/env python3
"""
openclaw-news-digest: 多源新闻聚合引擎。

用法:
    python collect.py                          # 抓取所有源，写入 data/latest.json
    python collect.py --flow fast              # 只抓快讯源
    python collect.py --flow deep              # 只抓深度源
    python collect.py --config custom.yaml     # 指定配置文件
    python collect.py --state-dir .            # State 文件目录（默认当前目录）
"""
from __future__ import annotations

import argparse
import importlib
import json
import socket
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

import requests
import yaml

from fetchers.common import NewsItem, utc_now_iso
from dedup import dedupe_l1_url, dedupe_l2_title, cluster_l3_events
from state import PushState


# ── 重要性评分 ──
def _importance_score(item: NewsItem, cfg: dict) -> float:
    """Calculate importance score for ranking.

    Score = multi_source × 3 + tier_weight × 2 + freshness_score

    - multi_source_count: 多家报道 = 重要事件（最强信号）
    - tier_weight: Tier1=3, Tier2=2, Tier3=1
    - freshness: <1h=3, <6h=2, <24h=1, else=0
    """
    # Multi-source signal
    multi = item.meta.get("multi_source_count", 1) or 1
    multi_score = multi * 3

    # Tier weight
    sources_cfg = cfg.get("sources", {})
    src = sources_cfg.get(item.site_id, {})
    tier = src.get("tier", 99)
    tier_weight = {1: 3, 2: 2, 3: 1}.get(tier, 0) * 2

    # Freshness
    freshness = 0
    if item.published_at:
        try:
            pub = datetime.fromisoformat(item.published_at)
            if pub.tzinfo is None:
                pub = pub.replace(tzinfo=timezone.utc)
            age_hours = (time.time() - pub.timestamp()) / 3600
            if age_hours < 1:
                freshness = 3
            elif age_hours < 6:
                freshness = 2
            elif age_hours < 24:
                freshness = 1
        except Exception:
            pass

    score = multi_score + tier_weight + freshness
    item.meta["importance_score"] = score
    return score


def rank_by_importance(items: list[NewsItem], cfg: dict) -> list[NewsItem]:
    """Sort items by importance score (descending)."""
    for it in items:
        _importance_score(it, cfg)
    items.sort(key=lambda x: x.meta.get("importance_score", 0), reverse=True)
    scored = sum(1 for it in items if it.meta.get("importance_score", 0) > 0)
    print(f"  [rank] scored {scored} items, top={items[0].meta.get('importance_score', 0) if items else 0}", file=sys.stderr)
    return items


def load_config(path: str = "config.yaml") -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def build_session(cfg: dict) -> requests.Session:
    s = requests.Session()
    s.headers["User-Agent"] = cfg.get("fetch", {}).get("user_agent", "")
    return s


def fetch_source(
    session: requests.Session, sid: str, src: dict, cfg: dict,
    retries: int = 1, backoff: float = 2.0,
) -> list[NewsItem]:
    """Dynamically call the configured fetcher function for a source.

    Retries up to `retries` times with exponential backoff on failure.
    """
    module_name = src["module"]
    func_name = src["func"]
    timeout = (
        cfg.get("fetch", {}).get("timeout_connect", 15),
        cfg.get("fetch", {}).get("timeout_read", 45),
    )

    mod = importlib.import_module(module_name)
    func = getattr(mod, func_name)

    # Build kwargs: pass all source config keys except internal ones
    _INTERNAL_KEYS = {"module", "func", "name", "type", "flow", "tier"}
    kwargs = {"site_id": sid, "site_name": src["name"], "timeout": timeout}
    kwargs.update({k: v for k, v in src.items() if k not in _INTERNAL_KEYS})

    last_err = None
    for attempt in range(1 + retries):
        try:
            return func(session, **kwargs)
        except Exception as e:
            last_err = e
            if attempt < retries:
                time.sleep(backoff * (2 ** attempt))
    raise last_err  # type: ignore[misc]


# ── 抓取容错 & 健康追踪 ──


def _load_health(path: str) -> dict:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_health(path: str, health: dict):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(health, ensure_ascii=False, indent=2), encoding="utf-8")


def collect_all(cfg: dict, flow: str | None = None, health_path: str = "data/source_health.json") -> tuple[list[NewsItem], list[dict]]:
    """Fetch from all configured sources (optionally filtered by flow).

    Returns:
        (items, alerts): items collected, and list of alert dicts for unhealthy sources.
    """
    session = build_session(cfg)
    socket_timeout = cfg.get("fetch", {}).get("socket_timeout", 60)
    socket.setdefaulttimeout(socket_timeout)

    all_items: list[NewsItem] = []
    sources = cfg.get("sources", {})
    health = _load_health(health_path)
    alerts: list[dict] = []
    max_workers = cfg.get("fetch", {}).get("max_workers", 8)

    # Filter sources by flow
    active_sources = {sid: src for sid, src in sources.items()
                      if not flow or src.get("flow") == flow}

    def _fetch_one(sid: str, src: dict) -> tuple[str, dict, list[NewsItem] | None, Exception | None, float]:
        t0 = time.time()
        try:
            items = fetch_source(session, sid, src, cfg)
            return sid, src, items, None, time.time() - t0
        except Exception as e:
            return sid, src, None, e, time.time() - t0

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {pool.submit(_fetch_one, sid, src): sid
                   for sid, src in active_sources.items()}

        for fut in as_completed(futures):
            sid, src, items, err, elapsed = fut.result()
            h = health.setdefault(sid, {"name": src["name"], "consecutive_errors": 0,
                                         "consecutive_empty": 0, "last_ok": None, "last_error": None})

            if err is not None:
                h["consecutive_errors"] = h.get("consecutive_errors", 0) + 1
                h["consecutive_empty"] = 0
                h["last_error"] = str(err)[:200]
                h["last_error_at"] = utc_now_iso()
                print(f"  [{sid}] ERROR: {err} ({elapsed:.1f}s)", file=sys.stderr)

                if h["consecutive_errors"] >= 3:
                    alerts.append({
                        "source": sid, "name": src["name"], "type": "error",
                        "count": h["consecutive_errors"],
                        "msg": f"[{sid}] 连续 {h['consecutive_errors']} 次出错: {str(err)[:100]}",
                    })
            elif items is not None and len(items) == 0:
                h["consecutive_empty"] = h.get("consecutive_empty", 0) + 1
                h["consecutive_errors"] = 0
                print(f"  [{sid}] 0 items ({elapsed:.1f}s)", file=sys.stderr)
                if h["consecutive_empty"] >= 3:
                    alerts.append({
                        "source": sid, "name": src["name"], "type": "empty",
                        "count": h["consecutive_empty"],
                        "msg": f"[{sid}] 连续 {h['consecutive_empty']} 次返回 0 条",
                    })
            else:
                h["consecutive_errors"] = 0
                h["consecutive_empty"] = 0
                h["last_ok"] = utc_now_iso()
                h["last_count"] = len(items)  # type: ignore[arg-type]
                print(f"  [{sid}] {len(items)} items ({elapsed:.1f}s)", file=sys.stderr)  # type: ignore[arg-type]

                # published_at 兜底
                now_iso = utc_now_iso()
                for it in items:  # type: ignore[union-attr]
                    if not it.published_at:
                        it.published_at = now_iso
                all_items.extend(items)  # type: ignore[arg-type]

    _save_health(health_path, health)
    return all_items, alerts


def run_dedup(items: list[NewsItem], cfg: dict) -> list[NewsItem]:
    """Apply L1 + L2 dedup pipeline."""
    dedup_cfg = cfg.get("dedup", {})

    # L1: URL
    items = dedupe_l1_url(items)

    # L2: Title similarity
    items = dedupe_l2_title(
        items,
        threshold=dedup_cfg.get("l2_title_similarity", 0.7),
        priority_sources=set(dedup_cfg.get("l2_priority_sources", [])),
        max_items=dedup_cfg.get("l2_max_items", 800),
    )

    return items


def quota_select(items: list[NewsItem], cfg: dict, flow: str = "fast") -> list[NewsItem]:
    """Apply tier-based quota selection."""
    quota_cfg = cfg.get("quota", {}).get(flow, {})
    max_items = quota_cfg.get("max_items", 10)
    tier_defs = quota_cfg.get("tiers", {})

    # Build source→tier mapping from config
    sources_cfg = cfg.get("sources", {})
    sid_tier: dict[str, int] = {}
    name_tier: dict[str, int] = {}
    for sid, src in sources_cfg.items():
        t = src.get("tier", 99)
        sid_tier[sid] = t
        name_tier[src["name"]] = t

    # Bucket items by tier (preserving importance order within each bucket)
    buckets: dict[int, list[NewsItem]] = {}
    for it in items:
        tier = sid_tier.get(it.site_id) or name_tier.get(it.site_name, 99)
        buckets.setdefault(tier, []).append(it)

    # Items are already sorted by importance from rank_by_importance(),
    # so bucket order reflects importance within each tier.

    result: list[NewsItem] = []
    for tier_num in sorted(tier_defs.keys(), key=lambda k: int(k)):
        td = tier_defs[tier_num]
        bucket = buckets.get(tier_num, [])
        if td.get("fill"):
            budget = max(0, max_items - len(result))
            result.extend(bucket[:budget])
        else:
            cap = td.get("max", max_items)
            result.extend(bucket[:cap])

    # Backfill if still short
    if len(result) < max_items:
        used_ids = {id(it) for it in result}
        for tier_num in sorted(buckets.keys()):
            for it in buckets[tier_num]:
                if id(it) not in used_ids and len(result) < max_items:
                    result.append(it)
                    used_ids.add(id(it))

    return result[:max_items]


def filter_seen(items: list[NewsItem], push_state: PushState) -> list[NewsItem]:
    """Filter out items that were already pushed (by item_id or event_key)."""
    out: list[NewsItem] = []
    for it in items:
        if push_state.is_seen(it.item_id):
            continue
        ek = it.meta.get("event_key", "")
        if ek and push_state.is_event_seen(ek):
            continue
        out.append(it)
    return out


def run_pipeline(cfg: dict, flow: str | None, state_dir: str = ".", max_items: int = 0) -> dict:
    """Core pipeline: fetch → dedup → cluster → filter → quota → output dict.

    Returns dict with keys: items, alerts, push_state, flow.
    """
    # Load push state (per-flow)
    flow_label = flow or "all"
    state_path = Path(state_dir) / f".state.{flow_label}.json"
    ttl_days = cfg.get("state", {}).get("ttl_days", 7)
    push_state = PushState(state_path, ttl_days=ttl_days)
    print(f"[state] {state_path}: {push_state.size} tracked items (TTL={ttl_days}d)", file=sys.stderr)

    # Fetch
    print(f"[collect] fetching sources (flow={flow_label})...", file=sys.stderr)
    items, alerts = collect_all(cfg, flow=flow,
                                health_path=str(Path(state_dir) / "source_health.json"))
    print(f"[collect] raw: {len(items)} items", file=sys.stderr)

    if alerts:
        print(f"[health] ⚠️  {len(alerts)} source alert(s):", file=sys.stderr)
        for a in alerts:
            print(f"  {a['msg']}", file=sys.stderr)

    # Dedup L1 + L2
    items = run_dedup(items, cfg)
    print(f"[collect] after dedup: {len(items)} items", file=sys.stderr)

    # Sort by published_at desc
    items.sort(key=lambda x: x.published_at or "", reverse=True)

    # L3 clustering
    dedup_cfg = cfg.get("dedup", {})
    prio = dedup_cfg.get("l2_priority_sources", [])
    items = cluster_l3_events(items, threshold=dedup_cfg.get("l3_cluster_similarity", 0.55), source_priority=prio)

    # Importance ranking (after L3 so multi_source_count is available)
    items = rank_by_importance(items, cfg)

    # Cross-cycle dedup
    before_filter = len(items)
    items = filter_seen(items, push_state)
    if before_filter != len(items):
        print(f"[state] filtered {before_filter - len(items)} already-pushed items", file=sys.stderr)

    # Quota
    if flow:
        items = quota_select(items, cfg, flow=flow)

    if max_items > 0:
        items = items[:max_items]

    return {"items": items, "alerts": alerts, "push_state": push_state, "flow": flow_label}


def format_output(result: dict, fmt: str = "json", output_path: str = "data/latest.json") -> str:
    """Format pipeline result as JSON or text. Returns formatted string."""
    items = result["items"]
    alerts = result["alerts"]

    output = {
        "collected_at": utc_now_iso(),
        "flow": result["flow"],
        "total": len(items),
        "alerts": [a["msg"] for a in alerts] if alerts else [],
        "items": [it.to_dict() for it in items],
    }

    if fmt == "json":
        out_path = Path(output_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(output, ensure_ascii=False, indent=2)
        out_path.write_text(text, encoding="utf-8")
        return text
    else:
        lines: list[str] = []
        for i, it in enumerate(items, 1):
            mc = it.meta.get("multi_source_count", 0)
            multi = f"（{mc}家报道）" if mc and mc > 1 else ""
            lines.append(f"{i}. [{it.site_name}] {it.title[:44]}{multi}")
            lines.append(f"   {it.url}")
        if alerts:
            lines.append("\n⚠️ 源健康告警：")
            for a in alerts:
                lines.append(f"  {a['msg']}")
        return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description="openclaw-news-digest collector")
    ap.add_argument("--config", default="config.yaml", help="Path to config.yaml")
    ap.add_argument("--flow", choices=["fast", "deep", "all"], default="all")
    ap.add_argument("--output", default="data/latest.json", help="Output JSON path")
    ap.add_argument("--max-items", type=int, default=0, help="Max items in output (0=all)")
    ap.add_argument("--format", choices=["json", "text"], default="json")
    ap.add_argument("--state-dir", default=".", help="Directory for state files")
    ap.add_argument("--mark-pushed", action="store_true", help="Mark output items as pushed in state")
    args = ap.parse_args()

    cfg = load_config(args.config)
    flow = None if args.flow == "all" else args.flow

    result = run_pipeline(cfg, flow=flow, state_dir=args.state_dir, max_items=args.max_items)
    text = format_output(result, fmt=args.format, output_path=args.output)
    print(text)

    # Mark items as pushed
    if args.mark_pushed:
        push_state = result["push_state"]
        items = result["items"]
        push_state.mark_batch([
            {"item_id": it.item_id, "url": it.url, "title": it.title,
             "event_key": it.meta.get("event_key", "")}
            for it in items
        ])
        print(f"[state] marked {len(items)} items as pushed", file=sys.stderr)

    print(f"[collect] done: {len(result['items'])} items output", file=sys.stderr)


if __name__ == "__main__":
    main()
