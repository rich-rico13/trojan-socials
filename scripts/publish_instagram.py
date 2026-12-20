#!/usr/bin/env python3
"""Publish one queued Instagram Reel (or Trial Reel) through the official Meta Graph API.

Examples:
    python scripts/publish_instagram.py --post-id ig-abc123 --dry-run
    python scripts/publish_instagram.py --post-id ig-abc123 --followers-count 850 --dry-run
    python scripts/publish_instagram.py --post-id ig-abc123

Trial Reel rules enforced:
  * trial_params.graduation_strategy is MANUAL or SS_PERFORMANCE.
  * Below IG_TRIAL_MIN_FOLLOWERS (default 1000) followers, the post becomes a regular Reel.
  * With --dry-run or no live call, followers are not fetched; pass --followers-count to preview.
  * When live, followers_count is read from the IG user before the container is created.

Env:
    IG_USER_ID, IG_ACCESS_TOKEN (or META_ACCESS_TOKEN)
    IG_GRAPH_BASE_URL (default https://graph.facebook.com)
    META_GRAPH_API_VERSION (default v27.0)
    IG_TRIAL_MIN_FOLLOWERS (default 1000)
    IG_TRIAL_FALLBACK_ON_ERROR (default true)
    IG_POLL_INTERVAL_SECONDS (default 5), IG_POLL_TIMEOUT_SECONDS (default 300)
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from trojan_core.config import env_float, env_int, env_str, ig_fallback_on_error, ig_min_followers  # noqa: E402
from trojan_core.http import HttpError, request_json  # noqa: E402
from trojan_core.posts import resolve_trial_mode  # noqa: E402
from trojan_core.queue_store import QueueError, QueueStore  # noqa: E402
from trojan_core.utils import to_iso, utc_now  # noqa: E402


class PublishError(RuntimeError):
    pass


def _print_json(data: Any) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False))


def _config() -> dict[str, str]:
    return {
        "token": env_str("IG_ACCESS_TOKEN") or env_str("META_ACCESS_TOKEN"),
        "user_id": env_str("IG_USER_ID"),
        "base": env_str("IG_GRAPH_BASE_URL", "https://graph.facebook.com").rstrip("/"),
        "version": env_str("META_GRAPH_API_VERSION", "v27.0").strip("/"),
    }


def _missing_live_env(config: dict[str, str]) -> list[str]:
    missing: list[str] = []
    if not config["user_id"]:
        missing.append("IG_USER_ID")
    if not config["token"]:
        missing.append("IG_ACCESS_TOKEN or META_ACCESS_TOKEN")
    if not config["base"]:
        missing.append("IG_GRAPH_BASE_URL")
    if not config["version"]:
        missing.append("META_GRAPH_API_VERSION")
    return missing


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _api_url(config: dict[str, str], suffix: str) -> str:
    return f"{config['base']}/{config['version']}/{suffix.lstrip('/')}"


def _display_url(config: dict[str, str], suffix: str) -> str:
    base = config["base"] or "https://graph.facebook.com"
    version = config["version"] or "v27.0"
    user = config["user_id"] or "{IG_USER_ID}"
    return f"{base}/{version}/{suffix.lstrip('/').replace('{IG_USER_ID}', user, 1)}"


def fetch_followers_count(config: dict[str, str]) -> int:
    """Read followers_count from the official IG user endpoint."""
    url = _api_url(config, f"{config['user_id']}?fields=followers_count")
    data = request_json("GET", url, headers=_headers(config["token"]), timeout=30)
    count = data.get("followers_count")
    if count is None:
        raise PublishError("Meta response did not include followers_count.")
    return int(count)


def _container_payload(post: dict[str, Any], trial: dict[str, Any]) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "media_type": "REELS",
        "video_url": post["media_url"],
        "caption": post.get("caption") or "",
    }
    if trial["use_trial"] and trial["trial_params"]:
        payload["trial_params"] = trial["trial_params"]
    return payload


def _create_container(config: dict[str, str], payload: dict[str, Any]) -> str:
    url = _api_url(config, f"{config['user_id']}/media")
    data = request_json("POST", url, headers=_headers(config["token"]), json_body=payload, timeout=60)
    container_id = str(data.get("id") or "")
    if not container_id:
        raise PublishError(f"Meta did not return a container id. Response keys: {sorted(data.keys())}")
    return container_id


def _poll_container(config: dict[str, str], container_id: str) -> None:
    interval = env_float("IG_POLL_INTERVAL_SECONDS", 5.0, minimum=0.1)
    timeout = env_float("IG_POLL_TIMEOUT_SECONDS", 300.0, minimum=1.0)
    deadline = time.monotonic() + timeout
    url = _api_url(config, f"{container_id}?fields=status_code")
    while True:
        data = request_json("GET", url, headers=_headers(config["token"]), timeout=30)
        status = str(data.get("status_code") or "").upper()
        if status == "FINISHED":
            return
        if status in {"ERROR", "EXPIRED"}:
            raise PublishError(f"Instagram container {container_id} ended with status {status}.")
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise PublishError(
                f"Instagram container {container_id} was not ready after {timeout:.0f}s (last status: {status or 'unknown'}). "
                "It was not published."
            )
        time.sleep(min(interval, remaining))


def _publish_container(config: dict[str, str], container_id: str) -> str:
    url = _api_url(config, f"{config['user_id']}/media_publish")
    data = request_json(
        "POST",
        url,
        headers=_headers(config["token"]),
        json_body={"creation_id": container_id},
        timeout=60,
    )
    media_id = str(data.get("id") or "")
    if not media_id:
        raise PublishError("Meta did not return a published media id.")
    return media_id


def build_instagram_plan(
    post: dict[str, Any],
    *,
    followers_count: int | None = None,
    min_followers: int | None = None,
) -> dict[str, Any]:
    """Return the planned payload and trial decision without making network calls."""
    if post.get("platform") != "instagram":
        raise PublishError(f"Post {post.get('post_id')} is for {post.get('platform')!r}, not instagram.")
    if not (post.get("media_url") or "").strip():
        raise PublishError(
            "media_url is required. Upload the video with scripts/upload_media.py and put the public URL in the queue post."
        )
    floor = ig_min_followers() if min_followers is None else int(min_followers)
    trial = resolve_trial_mode(post.get("trial_graduation") or "", followers_count, floor)
    payload = _container_payload(post, trial)
    config = _config()
    return {
        "trial": trial,
        "payload": payload,
        "endpoints": {
            "create_container": _display_url(config, "{IG_USER_ID}/media"),
            "poll_status": _display_url(config, "{CONTAINER_ID}?fields=status_code"),
            "publish": _display_url(config, "{IG_USER_ID}/media_publish"),
        },
        "steps": [
            "Resolve Trial Reel eligibility from followers_count and IG_TRIAL_MIN_FOLLOWERS.",
            "POST /{IG_USER_ID}/media with media_type=REELS, video_url, caption, and trial_params only if eligible.",
            "Poll GET /{CONTAINER_ID}?fields=status_code until FINISHED (max 5 minutes by default).",
            "POST /{IG_USER_ID}/media_publish with creation_id.",
            "Mark the queue post published with the returned media id.",
        ],
    }


def publish_post(
    post: dict[str, Any],
    *,
    dry_run: bool = False,
    followers_count: int | None = None,
    min_followers: int | None = None,
    store: QueueStore | None = None,
) -> dict[str, Any]:
    """Publish one Instagram post from the queue, or preview the exact plan with dry_run=True."""
    store = store or QueueStore()
    post_id = post.get("post_id", "")
    floor = ig_min_followers() if min_followers is None else int(min_followers)
    plan = build_instagram_plan(post, followers_count=followers_count, min_followers=floor)

    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "platform": "instagram",
            "post_id": post_id,
            "followers_count": followers_count,
            **plan,
            "warning": (
                "Followers count was not supplied. Live publishing reads it first and falls back to a regular Reel below "
                f"{floor} followers."
                if plan["trial"]["unknown_followers"] and plan["trial"]["trial_requested"]
                else None
            ),
            "note": "No network call was made and the queue was not changed.",
        }

    status = post.get("status")
    if status in {"published", "cancelled"}:
        raise PublishError(f"Post {post_id} is {status}; it cannot be published again.")
    config = _config()
    warnings: list[str] = []
    effective_followers = followers_count
    trial_mode = ""
    try:
        missing = _missing_live_env(config)
        if missing:
            raise PublishError("Missing live Instagram config: " + ", ".join(missing) + ". Copy .env.example to .env and fill it in.")

        graduation = post.get("trial_graduation") or ""
        if graduation and effective_followers is None:
            try:
                effective_followers = fetch_followers_count(config)
            except (HttpError, PublishError) as exc:
                warnings.append(f"Could not read followers_count ({exc}); attempting trial with automatic fallback on refusal.")
                effective_followers = None

        trial = resolve_trial_mode(graduation, effective_followers, floor)
        payload = _container_payload(post, trial)
        fallback_used = False
        fallback_reason = ""
        container_id = ""

        try:
            container_id = _create_container(config, payload)
            trial_mode = "trial" if trial["use_trial"] else "regular"
        except HttpError as exc:
            allow_fallback = bool(post.get("trial_fallback")) or ig_fallback_on_error()
            if trial["use_trial"] and allow_fallback:
                fallback_used = True
                fallback_reason = f"Trial container was refused ({exc}). Retried once as a regular Reel."
                warnings.append(fallback_reason)
                trial = resolve_trial_mode("", effective_followers, floor)
                payload = _container_payload(post, trial)
                container_id = _create_container(config, payload)
                trial_mode = "fallback"
            else:
                trial_mode = "fallback" if trial["fallback_to_regular_reel"] else trial_mode
                raise

        if not trial_mode:
            trial_mode = "fallback" if (fallback_used or trial["fallback_to_regular_reel"]) else ("trial" if trial["use_trial"] else "regular")
        if trial["fallback_to_regular_reel"] and not fallback_used:
            trial_mode = "fallback"

        _poll_container(config, container_id)
        media_id = _publish_container(config, container_id)
        updated = store.set_status(
            post_id,
            "published",
            remote_id=media_id,
            error="",
            trial_mode=trial_mode,
            published_at=to_iso(utc_now()),
        )
        return {
            "ok": True,
            "dry_run": False,
            "platform": "instagram",
            "post_id": post_id,
            "media_id": media_id,
            "container_id": container_id,
            "trial_mode": trial_mode,
            "trial": trial,
            "followers_count": effective_followers,
            "fallback_reason": fallback_reason or None,
            "warnings": warnings,
            "post": updated,
        }
    except Exception as exc:
        message = str(exc)[:1500]
        try:
            store.set_status(
                post_id,
                "failed",
                error=f"Instagram publish failed: {message}",
                trial_mode=trial_mode or None,
            )
        except QueueError:
            pass
        if isinstance(exc, (PublishError, HttpError, QueueError)):
            raise
        raise PublishError(message) from exc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Publish one queued Instagram Reel or Trial Reel via the official Meta Graph API.")
    parser.add_argument("--post-id", required=True, help="Queue post id.")
    parser.add_argument("--dry-run", action="store_true", help="Print the planned API payload and fallback decision. No network call.")
    parser.add_argument("--followers-count", type=int, default=None, help="Known follower count (useful for dry-run or overrides).")
    parser.add_argument("--min-followers", type=int, default=None, help="Override IG_TRIAL_MIN_FOLLOWERS for this run.")
    args = parser.parse_args(argv)

    try:
        store = QueueStore()
        post = store.get_post(args.post_id)
        result = publish_post(
            post,
            dry_run=args.dry_run,
            followers_count=args.followers_count,
            min_followers=args.min_followers,
            store=store,
        )
        _print_json(result)
        return 0
    except (PublishError, HttpError, QueueError, ValueError) as exc:
        _print_json({"ok": False, "error": {"code": getattr(exc, "code", "publish_error"), "message": str(exc)}})
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
