#!/usr/bin/env python3
"""Cooldown and hook-rotation enforcer.

Examples:
    python scripts/cooldown_guard.py check --platform tiktok --hook "Before GlowMint vs. after GlowMint."
    python scripts/cooldown_guard.py check --platform tiktok --hook "..." --scheduled-for 2026-12-21T18:00:00Z
    python scripts/cooldown_guard.py next --platform instagram
    python scripts/cooldown_guard.py audit

Exit codes: 0 = allowed/clean, 1 = blocked/violations found, 2 = invalid input.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from trojan_core.queue_store import QueueError, QueueStore  # noqa: E402
from trojan_core.strategy import StrategyError, normalize_platform  # noqa: E402


def _print_json(data: Any) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False))


def _fail(code: str, message: str) -> int:
    _print_json({"ok": False, "error": {"code": code, "message": message}})
    return 2


def cmd_check(args: argparse.Namespace) -> int:
    try:
        platform = normalize_platform(args.platform)
        result = QueueStore().preview_schedule(
            platform,
            args.hook,
            scheduled_for=args.scheduled_for or None,
            ignore_post_id=args.ignore_post_id or None,
        )
        _print_json({"ok": result["ok"], **result})
        return 0 if result["ok"] else 1
    except (StrategyError, QueueError, ValueError) as exc:
        return _fail(getattr(exc, "code", "invalid_input"), getattr(exc, "message", str(exc)))


def cmd_next(args: argparse.Namespace) -> int:
    try:
        platform = normalize_platform(args.platform)
        store = QueueStore()
        slot = store.compute_next_slot(platform)
        active = [post for post in store.list_posts(platform=platform, limit=1000) if post["status"] != "cancelled"]
        latest = active[0] if active else None
        _print_json(
            {
                "ok": True,
                "platform": platform,
                "next_available": slot["next_available"],
                "random_gap_minutes": slot["random_gap_minutes"],
                "cooldown_window_minutes": slot["cooldown_window_minutes"],
                "global_min_gap_minutes": slot["global_min_gap_minutes"],
                "last_same_platform_post": slot["last_same_platform_post"],
                "last_other_platform_post": slot["last_other_platform_post"],
                "hook_to_avoid": latest["hook_used"] if latest else None,
                "last_post_id": latest["post_id"] if latest else None,
            }
        )
        return 0
    except (StrategyError, QueueError, ValueError) as exc:
        return _fail(getattr(exc, "code", "invalid_input"), getattr(exc, "message", str(exc)))


def cmd_audit(args: argparse.Namespace) -> int:
    try:
        result = QueueStore().audit()
        _print_json({"ok": result["ok"], **result})
        return 0 if result["ok"] else 1
    except (QueueError, ValueError) as exc:
        return _fail(getattr(exc, "code", "error"), getattr(exc, "message", str(exc)))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Check cooldowns and opening-hook rotation before scheduling.")
    sub = parser.add_subparsers(dest="command", required=True)

    check = sub.add_parser("check", help="Check one hook and optional scheduled time against the guardrails.")
    check.add_argument("--platform", required=True)
    check.add_argument("--hook", required=True)
    check.add_argument("--scheduled-for", default="", help="UTC ISO-8601 time. Omit to preview the next safe slot.")
    check.add_argument("--ignore-post-id", default="", help="Exclude this post id from the checks.")
    check.set_defaults(func=cmd_check)

    nxt = sub.add_parser("next", help="Show the next safe slot with the random cooldown window.")
    nxt.add_argument("--platform", required=True)
    nxt.set_defaults(func=cmd_next)

    audit = sub.add_parser("audit", help="Audit stored posts for hook repeats and spacing violations.")
    audit.set_defaults(func=cmd_audit)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
