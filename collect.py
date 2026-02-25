#!/usr/bin/env python3
"""
openclaw-news-digest: 多源新闻聚合引擎。

用法:
    python collect.py                          # 抓取所有源，写入 data/latest.json
    python collect.py --flow fast              # 只抓快讯源
    python collect.py --flow deep              # 只抓深度源
    python collect.py --config custom.yaml     # 指定配置文件
"""
from __future__ import annotations

import argparse
import importlib
import json
import socket
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
import yaml

from fetchers.common import NewsItem, utc_now_iso
from dedup import dedupe_l1_url, dedupe_l2_title, cluster_l3_events


def load_config(path: str = "config.yaml") -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def build_session(cfg: dict) -> requests.Session:
    s = requests.Session()
    s.headers["User-Agent"] = cfg.get("fetch", {}).get("user_agent", "")
    return s


def fetch_source(session: requests.Session, sid: str, src: dict, cfg: dict) -> list[NewsItem]:
    """Dynamically call the configured fetcher function for a source."""
    module_name = src["module"]
    func_name = src["func"]
    timeout = (
        cfg.get("fetch", {}).get("timeout_connect", 15),
        cfg.get("fetch", {}).get("timeout_read", 45),
    )

    mod = importlib.import_module(module_name)
    func = getattr(mod, func_name)

    # Build kwargs from source config
    kwargs = {"site_id": sid, "site_name": src["name"], "timeout": timeout}

    # Pass extra config keys (feed_url, fallback_urls, author_id, etc.)
    for key in ("feed_url", "fallback_urls", "author_id"):
        if key in src:
            kwargs[key] = src[key]

    if src["type"] == "rss":
        # RSS fetcher uses 'session' as first positional arg
        return func(session, **kwargs)
    else:
        return func(session, **kwargs)


def collect_all(cfg: dict, flow: str | None = None) -> list[NewsItem]:
    """Fetch from all configured sources (optionally filtered by flow)."""
    session = build_session(cfg)
    socket_timeout = cfg.get("fetch", {}).get("socket_timeout", 60)
    socket.setdefaulttimeout(socket_timeout)

    all_items: list[NewsItem] = []
    sources = cfg.get("sources", {})

    for sid, src in sources.items():
        if flow and src.get("flow") != flow:
            continue
        try:
            t0 = time.time()
            items = fetch_source(session, sid, src, cfg)
            elapsed = time.time() - t0
            print(f"  [{sid}] {len(items)} items ({elapsed:.1f}s)", file=sys.stderr)
            all_items.extend(items)
        except Exception as e:
            print(f"  [{sid}] ERROR: {e}", file=sys.stderr)

    return all_items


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
        max_items=dedup_cfg.get("l2_max_items", 500),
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

    # Bucket items by tier
    buckets: dict[int, list[NewsItem]] = {}
    for it in items:
        tier = sid_tier.get(it.site_id) or name_tier.get(it.site_name, 99)
        buckets.setdefault(tier, []).append(it)

    result: list[NewsItem] = []
    for tier_num in sorted(tier_defs.keys()):
        td = tier_defs[tier_num]
        bucket = buckets.get(tier_num, [])
        if td.get("fill"):
            # Fill remaining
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


def main():
    ap = argparse.ArgumentParser(description="openclaw-news-digest collector")
    ap.add_argument("--config", default="config.yaml", help="Path to config.yaml")
    ap.add_argument("--flow", choices=["fast", "deep", "all"], default="all")
    ap.add_argument("--output", default="data/latest.json", help="Output JSON path")
    ap.add_argument("--max-items", type=int, default=0, help="Max items in output (0=all)")
    ap.add_argument("--format", choices=["json", "text"], default="json")
    args = ap.parse_args()

    cfg = load_config(args.config)
    flow = None if args.flow == "all" else args.flow

    print(f"[collect] fetching sources (flow={args.flow})...", file=sys.stderr)
    items = collect_all(cfg, flow=flow)
    print(f"[collect] raw: {len(items)} items", file=sys.stderr)

    items = run_dedup(items, cfg)
    print(f"[collect] after dedup: {len(items)} items", file=sys.stderr)

    # Sort by published_at desc (items without timestamp go last)
    items.sort(key=lambda x: x.published_at or "", reverse=True)

    # L3 clustering
    dedup_cfg = cfg.get("dedup", {})
    prio = dedup_cfg.get("l2_priority_sources", [])
    items = cluster_l3_events(items, threshold=dedup_cfg.get("l3_cluster_similarity", 0.55), source_priority=prio)

    # Quota
    if flow and flow != "all":
        items = quota_select(items, cfg, flow=flow)

    if args.max_items > 0:
        items = items[:args.max_items]

    # Output
    output = {
        "collected_at": utc_now_iso(),
        "flow": args.flow,
        "total": len(items),
        "items": [it.to_dict() for it in items],
    }

    if args.format == "json":
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(output, ensure_ascii=False, indent=2))
    else:
        for i, it in enumerate(items, 1):
            mc = it.meta.get("multi_source_count", 0)
            multi = f"（{mc}家报道）" if mc and mc > 1 else ""
            print(f"{i}. [{it.site_name}] {it.title[:44]}{multi}")
            print(f"   {it.url}")

    print(f"[collect] done: {len(items)} items output", file=sys.stderr)


if __name__ == "__main__":
    main()
