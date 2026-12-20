#!/usr/bin/env python3
"""Run due posts from the queue through the available official publishing stubs.

Supported autopost platforms: instagram, x, blog.
TikTok and YouTube Shorts stay queued for manual posting; mark them with
`python scripts/queue_manager.py mark --post-id ... --status published`.

Examples:
    python scripts/run_due.py --dry-run
    python scripts/run_due.py --limit 1
    python scripts/run_due.py --platform instagram --limit 1
    python scripts/run_due.py --dry-run --now 2026-12-21T18:00:00Z
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = Path(__file__).resolve().parent
for entry in (str(ROOT), str(SCRIPTS_DIR)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

import publish_blog  # noqa: E402
import publish_instagram  # noqa: E402
import publish_x  # noqa: E402
from trojan_core.queue_store import QueueError, QueueStore  # noqa: E402
from trojan_core.strategy import StrategyError, normalize_platform  # noqa: E402
from trojan_core.utils import parse_iso, to_iso, utc_now  # noqa: E402

PUBLISHERS: dict[str, Any] = {
    "instagram": publish_instagram,
    "x": publish_x,
    "blog": publish_blog,
}


def _print_json(data: Any) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Publish posts that are due. One post per run by default; never fires back-to-back.")
    parser.add_argument("--limit", type=int, default=1, help="Maximum due posts to process in this run (1-10, default 1).")
    parser.add_argument("--platform", default="", help="Only process this platform. Supported: instagram, x, blog.")
    parser.add_argument("--dry-run", action="store_true", help="Preview due posts through the publisher dry-run. No network calls, no queue changes.")
    parser.add_argument("--now", default="", help="Override current UTC time (ISO-8601) for testing or replay.")
    args = parser.parse_args(argv)

    try:
        now = parse_iso(args.now, field="now") if args.now else utc_now()
        limit = max(1, min(int(args.limit), 10))
        platform = normalize_platform(args.platform) if args.platform else ""
    except (StrategyError, ValueError) as exc:
        _print_json({"ok": False, "error": {"code": getattr(exc, "code", "invalid_input"), "message": getattr(exc, "message", str(exc))}})
        return 2

    if platform and platform not in PUBLISHERS:
        _print_json(
            {
                "ok": False,
                "error": {
                    "code": "unsupported_platform",
                    "message": (
                        f"Autopost has no official publisher stub for {platform!r}. Supported: {', '.join(PUBLISHERS)}. "
                        "Post TikTok and YouTube Shorts manually, then mark them published with queue_manager.py."
                    ),
                },
            }
        )
        return 2

    store = QueueStore()
    allowed = (platform,) if platform else tuple(PUBLISHERS.keys())
    results: list[dict[str, Any]] = []

    if args.dry_run:
        due = []
        for name in allowed:
            due.extend(store.list_posts(platform=name, limit=limit, due_before=to_iso(now)))
        due.sort(key=lambda post: post["scheduled_for"])
        due = due[:limit]
        for post in due:
            try:
                result = PUBLISHERS[post["platform"]].publish_post(post, dry_run=True, store=store)
                results.append(result)
            except Exception as exc:  # keep the dry-run report complete
                results.append(
                    {
                        "ok": False,
                        "dry_run": True,
                        "post_id": post.get("post_id"),
                        "error": {"code": getattr(exc, "code", "dry_run_error"), "message": str(exc)},
                    }
                )
        ok = all(item.get("ok", False) for item in results)
        _print_json(
            {
                "ok": ok,
                "dry_run": True,
                "now": to_iso(now),
                "processed": len(results),
                "message": "No due posts for the supported autopost platforms." if not results else "Dry-run complete. No queue changes were made.",
                "results": results,
            }
        )
        return 0 if ok else 1

    for _ in range(limit):
        post = store.claim_next_due(now=now, platforms=allowed)
        if post is None:
            break
        module = PUBLISHERS[post["platform"]]
        try:
            result = module.publish_post(post, dry_run=False, store=store)
            results.append(result)
        except Exception as exc:
            # A publisher can fail before its own try block (for example missing credentials).
            # Do not leave the claimed post stuck in 'publishing'.
            try:
                current = store.get_post(post["post_id"])
                if current["status"] == "publishing":
                    store.set_status(
                        post["post_id"],
                        "failed",
                        error=f"Publish failed before completion: {str(exc)[:1400]}",
                    )
            except Exception:
                pass
            results.append(
                {
                    "ok": False,
                    "post_id": post.get("post_id"),
                    "platform": post.get("platform"),
                    "error": {"code": getattr(exc, "code", "publish_error"), "message": str(exc)},
                }
            )

    ok = all(item.get("ok", False) for item in results)
    _print_json(
        {
            "ok": ok,
            "dry_run": False,
            "now": to_iso(now),
            "processed": len(results),
            "published": sum(1 for item in results if item.get("ok")),
            "failed": sum(1 for item in results if not item.get("ok")),
            "message": "No due queued posts for the supported autopost platforms." if not results else "Run complete.",
            "results": results,
        }
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
