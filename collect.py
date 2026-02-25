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
import logging
import socket
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests
import yaml

from dedup import cluster_l3_events, dedupe_l1_url, dedupe_l2_title
from fetchers.common import NewsItem, utc_now_iso
from health import is_circuit_open, load_health, record_empty, record_error, record_success, save_health
from push_log import write_push_log
from ranking import quota_select, rank_by_importance
from state import PushState

log = logging.getLogger("news-digest")


# ── Config ──


def load_config(path: str = "config.yaml") -> dict:
    with open(path, encoding="utf-8") as f:
        cfg: dict = yaml.safe_load(f)
    validate_config(cfg)
    return cfg


def validate_config(cfg: dict) -> None:
    """Sanity-check config; raise ValueError on fatal issues."""
    sources = cfg.get("sources")
    if not sources or not isinstance(sources, dict):
        raise ValueError("config: 'sources' must be a non-empty dict")
    for sid, src in sources.items():
        for key in ("module", "func", "name"):
            if key not in src:
                raise ValueError(f"config: source '{sid}' missing required key '{key}'")
        # Verify module+func are importable
        try:
            mod = importlib.import_module(src["module"])
            if not hasattr(mod, src["func"]):
                raise ValueError(f"config: source '{sid}': {src['module']}.{src['func']} not found")
        except ImportError as e:
            raise ValueError(f"config: source '{sid}': cannot import {src['module']}: {e}") from e


def _build_session(cfg: dict) -> requests.Session:
    s = requests.Session()
    s.headers["User-Agent"] = cfg.get("fetch", {}).get("user_agent", "")
    return s


# ── Fetch ──


@dataclass
class FetchResult:
    sid: str
    src: dict
    items: list[NewsItem]
    error: Exception | None
    elapsed: float


def fetch_source(
    session: requests.Session,
    sid: str,
    src: dict,
    cfg: dict,
    retries: int = 1,
    backoff: float = 2.0,
) -> list[NewsItem]:
    """Dynamically call the configured fetcher function for a source.

    Retries up to `retries` times with exponential backoff on failure.
    """
    mod = importlib.import_module(src["module"])
    func = getattr(mod, src["func"])

    timeout = (
        cfg.get("fetch", {}).get("timeout_connect", 15),
        cfg.get("fetch", {}).get("timeout_read", 45),
    )

    _INTERNAL_KEYS = {"module", "func", "name", "type", "flow", "tier"}
    kwargs: dict[str, Any] = {"site_id": sid, "site_name": src["name"], "timeout": timeout}
    kwargs.update({k: v for k, v in src.items() if k not in _INTERNAL_KEYS})

    last_err: Exception | None = None
    for attempt in range(1 + retries):
        try:
            result: list[NewsItem] = func(session, **kwargs)
            return result
        except Exception as e:
            last_err = e
            if attempt < retries:
                time.sleep(backoff * (2**attempt))
    raise last_err  # type: ignore[misc]


def collect_all(
    cfg: dict,
    flow: str | None = None,
    health_path: str = "data/source_health.json",
) -> tuple[list[NewsItem], list[dict]]:
    """Fetch from all configured sources concurrently.

    Each thread gets its own requests.Session (Session is not thread-safe).
    """
    socket.setdefaulttimeout(cfg.get("fetch", {}).get("socket_timeout", 60))

    sources = cfg.get("sources", {})
    active = {sid: src for sid, src in sources.items() if not flow or src.get("flow") == flow}

    health = load_health(health_path)
    alerts: list[dict] = []
    all_items: list[NewsItem] = []
    max_workers = cfg.get("fetch", {}).get("max_workers", 8)

    # Filter out circuit-broken sources
    cb_skipped: list[str] = []
    fetch_active: dict[str, dict] = {}
    for sid, src in active.items():
        if is_circuit_open(health, sid):
            cb_skipped.append(sid)
        else:
            fetch_active[sid] = src
    if cb_skipped:
        log.info(f"circuit breaker: skipping {cb_skipped}")

    def _fetch_one(sid: str, src: dict) -> FetchResult:
        # Per-thread session for thread safety
        session = _build_session(cfg)
        t0 = time.time()
        try:
            items = fetch_source(session, sid, src, cfg)
            return FetchResult(sid, src, items, None, time.time() - t0)
        except Exception as e:
            return FetchResult(sid, src, [], e, time.time() - t0)

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {pool.submit(_fetch_one, sid, src): sid for sid, src in fetch_active.items()}

        for fut in as_completed(futures, timeout=cfg.get("fetch", {}).get("pool_timeout", 120)):
            r = fut.result()

            if r.error is not None:
                log.warning(f"[{r.sid}] ERROR: {r.error} ({r.elapsed:.1f}s)")
                alert = record_error(health, r.sid, r.src["name"], r.error)
                if alert:
                    alerts.append(alert)

            elif len(r.items) == 0:
                log.info(f"[{r.sid}] 0 items ({r.elapsed:.1f}s)")
                alert = record_empty(health, r.sid, r.src["name"])
                if alert:
                    alerts.append(alert)

            else:
                log.info(f"[{r.sid}] {len(r.items)} items ({r.elapsed:.1f}s)")
                record_success(health, r.sid, r.src["name"], len(r.items))
                # Don't fill fallback time — empty means "no real publish time"
                all_items.extend(r.items)

    save_health(health_path, health)
    return all_items, alerts


# ── Pipeline ──


def run_dedup(items: list[NewsItem], cfg: dict) -> list[NewsItem]:
    """Apply L1 URL + L2 title dedup."""
    dedup_cfg = cfg.get("dedup", {})
    items = dedupe_l1_url(items)
    items = dedupe_l2_title(
        items,
        threshold=dedup_cfg.get("l2_title_similarity", 0.7),
        priority_sources=set(dedup_cfg.get("l2_priority_sources", [])),
        max_items=dedup_cfg.get("l2_max_items", 800),
    )
    return items


def filter_seen(items: list[NewsItem], push_state: PushState) -> list[NewsItem]:
    """Filter out items already pushed (by item_id or event_key)."""
    out: list[NewsItem] = []
    for it in items:
        if push_state.is_seen(it.item_id):
            continue
        ek = it.meta.get("event_key", "")
        if ek and push_state.is_event_seen(ek):
            continue
        out.append(it)
    return out


def _filter_by_max_age(items: list[NewsItem], max_age_days: int) -> list[NewsItem]:
    """Drop items older than max_age_days based on published_at."""
    from datetime import datetime, timedelta, timezone

    cutoff = datetime.now(timezone.utc) - timedelta(days=max_age_days)
    cutoff_iso = cutoff.isoformat()
    out: list[NewsItem] = []
    dropped = 0
    for it in items:
        if it.published_at and it.published_at < cutoff_iso:
            dropped += 1
            continue
        out.append(it)
    if dropped:
        log.info(f"max_age filter: dropped {dropped} items older than {max_age_days}d")
    return out


def run_pipeline(cfg: dict, flow: str | None, state_dir: str = ".", max_items: int = 0, max_age_days: int = 0) -> dict:
    """Core pipeline: fetch → dedup → cluster → rank → filter → quota."""
    flow_label = flow or "all"
    state_path = Path(state_dir) / f".state.{flow_label}.json"
    ttl_days = cfg.get("state", {}).get("ttl_days", 7)
    push_state = PushState(state_path, ttl_days=ttl_days)
    log.info(f"state: {state_path} ({push_state.size} tracked, TTL={ttl_days}d)")

    # Fetch
    log.info(f"fetching sources (flow={flow_label})...")
    items, alerts = collect_all(cfg, flow=flow, health_path=str(Path(state_dir) / "source_health.json"))
    log.info(f"raw: {len(items)} items")
    raw_count = len(items)

    # Max age filter (before dedup for efficiency)
    if max_age_days > 0:
        items = _filter_by_max_age(items, max_age_days)

    if alerts:
        log.warning(f"⚠️ {len(alerts)} source alert(s)")
        for a in alerts:
            log.warning(f"  {a['msg']}")

    # Dedup
    items = run_dedup(items, cfg)
    deduped_count = raw_count - len(items)
    log.info(f"after dedup: {len(items)} items")

    # Sort by time, then cluster
    items.sort(key=lambda x: x.published_at or "", reverse=True)
    dedup_cfg = cfg.get("dedup", {})
    prio = dedup_cfg.get("l2_priority_sources", [])
    items = cluster_l3_events(items, threshold=dedup_cfg.get("l3_cluster_similarity", 0.55), source_priority=prio)

    # Rank (after L3 so multi_source_count is available)
    items = rank_by_importance(items, cfg)

    # Cross-cycle dedup
    before = len(items)
    items = filter_seen(items, push_state)
    filtered_count = before - len(items)
    if filtered_count:
        log.info(f"filtered {filtered_count} already-pushed items")

    # Quota
    if flow:
        items = quota_select(items, cfg, flow=flow)
    if max_items > 0:
        items = items[:max_items]

    return {
        "items": items,
        "alerts": alerts,
        "push_state": push_state,
        "flow": flow_label,
        "stats": {"raw": raw_count, "deduped": deduped_count, "filtered_seen": filtered_count},
    }


# ── Output ──


def format_output(result: dict, fmt: str = "json", output_path: str = "data/latest.json") -> str:
    """Format pipeline result as JSON file or plain text."""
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


# ── CLI ──


def main():
    ap = argparse.ArgumentParser(description="openclaw-news-digest collector")
    ap.add_argument("--config", default="config.yaml", help="Path to config.yaml")
    ap.add_argument("--flow", choices=["fast", "deep", "all"], default="all")
    ap.add_argument("--output", default="data/latest.json", help="Output JSON path")
    ap.add_argument("--max-items", type=int, default=0, help="Max items (0=all)")
    ap.add_argument("--format", choices=["json", "text"], default="json")
    ap.add_argument("--state-dir", default=".", help="Directory for state files")
    ap.add_argument("--mark-pushed", action="store_true", help="Mark items as pushed")
    ap.add_argument("--check-breaking", action="store_true", help="Check for breaking news (multi_source >= threshold)")
    ap.add_argument("--breaking-threshold", type=int, default=4, help="Min multi_source_count for breaking")
    ap.add_argument("--max-age", type=int, default=0, help="Max age in days (0=no limit, drop items with published_at older than N days)")
    ap.add_argument("--verbose", "-v", action="store_true", help="Debug logging")
    args = ap.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(name)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
        stream=sys.stderr,
    )

    cfg = load_config(args.config)
    flow = None if args.flow == "all" else args.flow

    # Breaking news check mode: lightweight scan for multi-source events
    if args.check_breaking:
        result = run_pipeline(cfg, flow="fast", state_dir=args.state_dir, max_items=0)
        breaking = [it for it in result["items"] if it.meta.get("multi_source_count", 0) >= args.breaking_threshold]
        if breaking:
            lines = [f"🚨 突发事件检测到 {len(breaking)} 条："]
            for it in breaking:
                mc = it.meta.get("multi_source_count", 0)
                lines.append(f"• [{it.site_name}] {it.title[:44]}（{mc}家报道）")
                lines.append(f"  {it.url}")
            print("\n".join(lines))
            # Mark as pushed so they don't fire again
            ps = result["push_state"]
            ps.mark_batch(
                [
                    {"item_id": it.item_id, "url": it.url, "title": it.title, "event_key": it.meta.get("event_key", "")}
                    for it in breaking
                ]
            )
        else:
            print("NO_BREAKING")
        return

    result = run_pipeline(cfg, flow=flow, state_dir=args.state_dir, max_items=args.max_items, max_age_days=args.max_age)
    text = format_output(result, fmt=args.format, output_path=args.output)
    print(text)

    if args.mark_pushed:
        ps = result["push_state"]
        ps.mark_batch(
            [
                {"item_id": it.item_id, "url": it.url, "title": it.title, "event_key": it.meta.get("event_key", "")}
                for it in result["items"]
            ]
        )
        log.info(f"marked {len(result['items'])} items as pushed")

    # Write push log
    stats = result.get("stats", {})
    write_push_log(
        log_dir=args.state_dir,
        flow=result["flow"],
        items_pushed=[{"title": it.title[:60], "source": it.site_name, "url": it.url} for it in result["items"]],
        items_deduped=stats.get("deduped", 0),
        items_filtered=stats.get("filtered_seen", 0),
        items_raw=stats.get("raw", 0),
        alerts=result["alerts"],
    )

    log.info(f"done: {len(result['items'])} items output")


if __name__ == "__main__":
    main()
