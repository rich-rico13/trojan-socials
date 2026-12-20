#!/usr/bin/env python3
"""Queue manager CLI for Trojan Socials.

Examples:
    python scripts/queue_manager.py add --platform tiktok --hook "..." --angle demo
    python scripts/queue_manager.py list
    python scripts/queue_manager.py next-slot --platform instagram
    python scripts/queue_manager.py metrics --post-id tik-abc123 --views 12000 --skip-rate 0.31 --avg-watch-time 9.4 --shares 84 --clicks 190
    python scripts/queue_manager.py export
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

from trojan_core.analytics import enrich_metrics  # noqa: E402
from trojan_core.queue_store import QueueError, QueueStore, STATUSES  # noqa: E402
from trojan_core.strategy import StrategyError, normalize_platform  # noqa: E402


def _print_json(data: Any) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False))


def _fail(error: dict[str, Any], code: int = 2) -> int:
    _print_json({"ok": False, "error": error})
    return code


def _split_csv(values: list[str] | None) -> list[str]:
    result: list[str] = []
    for value in values or []:
        for part in str(value).split(","):
            cleaned = part.strip()
            if cleaned:
                result.append(cleaned)
    return result


def _load_json_file(path: str | None) -> Any:
    if not path:
        return None
    return json.loads(Path(path).expanduser().read_text(encoding="utf-8"))


def cmd_add(args: argparse.Namespace) -> int:
    try:
        platform = normalize_platform(args.platform)
        thread: list[str] = []
        if args.thread_file:
            raw = _load_json_file(args.thread_file)
            if isinstance(raw, list):
                thread = [str(item) for item in raw]
            else:
                raise ValueError("--thread-file must contain a JSON array of strings.")
        thread.extend(args.thread or [])

        metadata: dict[str, Any] = {}
        if args.metadata_file:
            loaded = _load_json_file(args.metadata_file)
            if not isinstance(loaded, dict):
                raise ValueError("--metadata-file must contain a JSON object.")
            metadata.update(loaded)
        if args.metadata_json:
            loaded = json.loads(args.metadata_json)
            if not isinstance(loaded, dict):
                raise ValueError("--metadata-json must be a JSON object.")
            metadata.update(loaded)

        post = QueueStore().schedule(
            platform=platform,
            hook_used=args.hook,
            video_angle=args.angle,
            scheduled_for=args.scheduled_for or None,
            post_id=args.post_id or None,
            title=args.title or "",
            caption=args.caption or "",
            hashtags=_split_csv(args.hashtag),
            cta=args.cta or "",
            media_url=args.media_url or "",
            keywords=_split_csv(args.keyword),
            trial_graduation=args.trial_graduation or "",
            trial_fallback=bool(args.trial_fallback),
            thread=thread,
            metadata=metadata,
        )
        _print_json({"ok": True, "post": post})
        return 0
    except QueueError as exc:
        return _fail(exc.to_dict())
    except (StrategyError, ValueError, OSError, json.JSONDecodeError) as exc:
        message = getattr(exc, "message", str(exc))
        return _fail({"code": getattr(exc, "code", "invalid_input"), "message": message})


def cmd_list(args: argparse.Namespace) -> int:
    try:
        if args.status and args.status not in STATUSES:
            return _fail({"code": "invalid_input", "message": f"status must be one of: {', '.join(STATUSES)}."})
        platform = normalize_platform(args.platform) if args.platform else None
        posts = QueueStore().list_posts(status=args.status or None, platform=platform, limit=args.limit)
        if args.json:
            _print_json({"ok": True, "count": len(posts), "posts": posts})
            return 0
        if not posts:
            print("Queue is empty for this filter.")
            return 0
        print(f"{'SCHEDULED (UTC)':<22} {'POST ID':<18} {'PLATFORM':<15} {'STATUS':<10} {'ANGLE':<16} HOOK")
        for post in posts:
            hook = post["hook_used"].replace("\n", " ")
            if len(hook) > 60:
                hook = hook[:57] + "..."
            print(
                f"{post['scheduled_for']:<22} {post['post_id']:<18} {post['platform']:<15} "
                f"{post['status']:<10} {post['video_angle']:<16} {hook}"
            )
        return 0
    except (StrategyError, QueueError, ValueError) as exc:
        return _fail({"code": getattr(exc, "code", "error"), "message": getattr(exc, "message", str(exc))})


def cmd_show(args: argparse.Namespace) -> int:
    try:
        _print_json({"ok": True, "post": QueueStore().get_post(args.post_id)})
        return 0
    except QueueError as exc:
        return _fail(exc.to_dict())


def cmd_next_slot(args: argparse.Namespace) -> int:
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
                "hook_to_avoid": latest["hook_used"] if latest else None,
                "last_post_id": latest["post_id"] if latest else None,
            }
        )
        return 0
    except (StrategyError, QueueError, ValueError) as exc:
        return _fail({"code": getattr(exc, "code", "error"), "message": getattr(exc, "message", str(exc))})


def cmd_cancel(args: argparse.Namespace) -> int:
    try:
        store = QueueStore()
        post = store.get_post(args.post_id)
        if post["status"] not in {"queued", "failed"}:
            return _fail(
                {
                    "code": "invalid_transition",
                    "message": f"Post {args.post_id} is {post['status']}; only queued or failed posts can be cancelled.",
                }
            )
        updated = store.set_status(args.post_id, "cancelled")
        _print_json({"ok": True, "post": updated})
        return 0
    except QueueError as exc:
        return _fail(exc.to_dict())


def cmd_mark(args: argparse.Namespace) -> int:
    try:
        error = args.error
        if args.status == "failed" and not error:
            error = "Marked failed manually."
        updated = QueueStore().set_status(
            args.post_id,
            args.status,
            remote_id=args.remote_id,
            error=error,
            trial_mode=args.trial_mode,
            published_at=args.published_at,
        )
        _print_json({"ok": True, "post": updated})
        return 0
    except QueueError as exc:
        return _fail(exc.to_dict())


def cmd_metrics(args: argparse.Namespace) -> int:
    try:
        metrics: dict[str, Any] = {
            "views": args.views,
            "skip_rate": args.skip_rate,
            "avg_watch_time": args.avg_watch_time,
            "shares": args.shares,
            "clicks": args.clicks,
        }
        for key in ("likes", "comments", "saves", "followers_gained"):
            value = getattr(args, key)
            if value is not None:
                metrics[key] = value
        post = QueueStore().record_metrics(args.post_id, metrics)
        _print_json({"ok": True, "post": post, "derived": enrich_metrics(post["metrics"])})
        return 0
    except QueueError as exc:
        return _fail(exc.to_dict())


def cmd_export(args: argparse.Namespace) -> int:
    try:
        store = QueueStore()
        path = store.export_queue_json()
        posts = store.list_posts(limit=1000)
        _print_json({"ok": True, "queue_json": str(path), "queue_db": str(store.db_path), "posts": len(posts)})
        return 0
    except (QueueError, OSError) as exc:
        return _fail({"code": "export_failed", "message": str(exc)})


def cmd_audit(args: argparse.Namespace) -> int:
    try:
        result = QueueStore().audit()
        _print_json({"ok": result["ok"], **result})
        return 0 if result["ok"] else 1
    except (QueueError, ValueError) as exc:
        return _fail({"code": getattr(exc, "code", "error"), "message": getattr(exc, "message", str(exc))})


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Trojan Socials queue manager (SQLite source of truth + queue.json mirror).")
    sub = parser.add_subparsers(dest="command", required=True)

    add = sub.add_parser("add", help="Add a post. Omit --scheduled-for to get the next safe random slot.")
    add.add_argument("--platform", required=True, help="tiktok, instagram, youtube_shorts, x, blog, landing_page")
    add.add_argument("--hook", required=True, help="Opening hook used by this post (rotation is enforced).")
    add.add_argument("--angle", required=True, help="Angle id, for example before_after, contrarian, demo, search_answer.")
    add.add_argument("--scheduled-for", default="", help="UTC ISO-8601 time. Omit for the next safe slot.")
    add.add_argument("--post-id", default="", help="Optional custom id (2-64 chars: letters, numbers, . _ -).")
    add.add_argument("--title", default="")
    add.add_argument("--caption", default="")
    add.add_argument("--cta", default="")
    add.add_argument("--media-url", default="", help="Public HTTPS URL of the video or image.")
    add.add_argument("--hashtag", "--hashtags", dest="hashtag", action="append", default=[], help="Hashtag or comma-separated hashtags. Repeatable.")
    add.add_argument("--keyword", "--keywords", dest="keyword", action="append", default=[], help="Keyword or comma-separated keywords. Repeatable.")
    add.add_argument("--trial-graduation", default="", help="Instagram Trial Reels: MANUAL or SS_PERFORMANCE.")
    add.add_argument("--trial-fallback", action="store_true", help="Allow fallback to a regular Reel when trial is not eligible.")
    add.add_argument("--thread", action="append", default=[], help="X thread post text. Repeatable.")
    add.add_argument("--thread-file", default="", help="JSON file containing an array of X thread posts.")
    add.add_argument("--metadata-file", default="", help="JSON file with a metadata object (for example draft_posts queue_fields.metadata).")
    add.add_argument("--metadata-json", default="", help="Inline JSON metadata object.")
    add.set_defaults(func=cmd_add)

    listing = sub.add_parser("list", help="List queue posts.")
    listing.add_argument("--status", default="", help="queued, publishing, published, failed, cancelled")
    listing.add_argument("--platform", default="")
    listing.add_argument("--limit", type=int, default=50)
    listing.add_argument("--json", action="store_true", help="Print full JSON instead of a table.")
    listing.set_defaults(func=cmd_list)

    show = sub.add_parser("show", help="Show one post as JSON.")
    show.add_argument("--post-id", required=True)
    show.set_defaults(func=cmd_show)

    next_slot = sub.add_parser("next-slot", help="Show the next safe slot and the hook to avoid.")
    next_slot.add_argument("--platform", required=True)
    next_slot.set_defaults(func=cmd_next_slot)

    cancel = sub.add_parser("cancel", help="Cancel a queued or failed post.")
    cancel.add_argument("--post-id", required=True)
    cancel.set_defaults(func=cmd_cancel)

    mark = sub.add_parser("mark", help="Manually change a post status (for example after posting a TikTok by hand).")
    mark.add_argument("--post-id", required=True)
    mark.add_argument("--status", required=True, choices=["published", "failed", "queued"])
    mark.add_argument("--remote-id", default=None, help="Platform post id or URL.")
    mark.add_argument("--error", default=None, help="Failure reason.")
    mark.add_argument("--trial-mode", default=None, choices=["trial", "regular", "fallback"])
    mark.add_argument("--published-at", default=None, help="UTC ISO-8601 publish time.")
    mark.set_defaults(func=cmd_mark)

    metrics = sub.add_parser("metrics", help="Log real metrics for a post. skip-rate is a fraction 0-1.")
    metrics.add_argument("--post-id", required=True)
    metrics.add_argument("--views", type=int, required=True)
    metrics.add_argument("--skip-rate", type=float, required=True, help="Fraction 0-1, e.g. 0.35 for 35%%.")
    metrics.add_argument("--avg-watch-time", type=float, required=True, help="Seconds.")
    metrics.add_argument("--shares", type=int, required=True)
    metrics.add_argument("--clicks", type=int, required=True)
    metrics.add_argument("--likes", type=int, default=None)
    metrics.add_argument("--comments", type=int, default=None)
    metrics.add_argument("--saves", type=int, default=None)
    metrics.add_argument("--followers-gained", type=int, default=None)
    metrics.set_defaults(func=cmd_metrics)

    export = sub.add_parser("export", help="Rewrite queue.json from SQLite and print its path.")
    export.set_defaults(func=cmd_export)

    audit = sub.add_parser("audit", help="Check stored posts for hook repeats and spacing violations.")
    audit.set_defaults(func=cmd_audit)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
