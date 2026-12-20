#!/usr/bin/env python3
"""Publish one queued X thread through the official X API v2.

Examples:
    python scripts/publish_x.py --post-id x-abc123 --dry-run
    python scripts/publish_x.py --post-id x-abc123

What it does live:
  * Requires X_USER_ACCESS_TOKEN (OAuth 2.0 user-context access token).
  * If media_url is a public video URL, uploads it with the v2 chunked media endpoints.
  * Creates posts with POST /2/tweets, chaining replies into a thread.
  * Every post must be <= 280 characters.

Optional env:
    X_API_BASE_URL (default https://api.x.com/2)
    X_UPLOAD_TIMEOUT_SECONDS (default 600), X_MAX_MEDIA_MB (default 512)
    metadata.x_media_id on the queue post skips upload and uses an existing media id.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from trojan_core.config import env_float, env_int, env_str  # noqa: E402
from trojan_core.http import HttpError, request_json  # noqa: E402
from trojan_core.queue_store import QueueError, QueueStore  # noqa: E402
from trojan_core.utils import to_iso, utc_now  # noqa: E402

MAX_TWEET_CHARS = 280
CHUNK_BYTES = 4 * 1024 * 1024  # 4 MB keeps base64/multipart overhead safely under the 8 MB segment limit.


class PublishError(RuntimeError):
    pass


def _print_json(data: Any) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False))


def _config() -> dict[str, str]:
    return {
        "token": env_str("X_USER_ACCESS_TOKEN"),
        "base": env_str("X_API_BASE_URL", "https://api.x.com/2").rstrip("/"),
    }


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _thread_from_post(post: dict[str, Any]) -> list[str]:
    raw_thread = post.get("thread") or []
    if isinstance(raw_thread, str):
        raw_thread = [raw_thread]
    thread = [str(item).strip() for item in raw_thread if str(item).strip()]
    if not thread:
        fallback = (post.get("caption") or post.get("title") or "").strip()
        if fallback:
            thread = [fallback]
    if not thread:
        raise PublishError("Post has no thread, caption, or title to publish on X.")
    too_long = [(index, len(text)) for index, text in enumerate(thread, start=1) if len(text) > MAX_TWEET_CHARS]
    if too_long:
        details = ", ".join(f"post {index} ({length} chars)" for index, length in too_long)
        raise PublishError(f"X limit exceeded (max {MAX_TWEET_CHARS} characters per post): {details}. Shorten before publishing.")
    return thread


def _preview_payloads(thread: list[str], *, media_url: str, provided_media_id: str) -> list[dict[str, Any]]:
    payloads: list[dict[str, Any]] = []
    for index, text in enumerate(thread, start=1):
        payload: dict[str, Any] = {"text": text}
        if index > 1:
            payload["reply"] = {"in_reply_to_tweet_id": "<previous tweet id>"}
        if index == 1 and (media_url or provided_media_id):
            media_ref = provided_media_id or "<media id from video upload>"
            payload["media"] = {"media_ids": [media_ref]}
        payloads.append(payload)
    return payloads


def _download_video(url: str) -> tuple[str, str, int]:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise PublishError("media_url must be a public http(s) URL.")
    max_mb = env_int("X_MAX_MEDIA_MB", 512, minimum=1)
    max_bytes = max_mb * 1024 * 1024
    request = urllib.request.Request(url, headers={"User-Agent": "trojan-socials/1.0"})
    temp_path = ""
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            content_type = (response.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if not content_type.startswith("video/"):
                raise PublishError(
                    f"media_url returned Content-Type {content_type or 'unknown'!r}. This stub uploads video only; "
                    "remove media_url or set metadata.x_media_id."
                )
            length_header = response.headers.get("Content-Length")
            if length_header and int(length_header) > max_bytes:
                raise PublishError(f"Video is larger than X_MAX_MEDIA_MB={max_mb} MB.")
            with tempfile.NamedTemporaryFile(delete=False, suffix=".mp4") as temp:
                temp_path = temp.name
                shutil.copyfileobj(response, temp)
    except PublishError:
        if temp_path:
            Path(temp_path).unlink(missing_ok=True)
        raise
    except (urllib.error.URLError, OSError, ValueError) as exc:
        if temp_path:
            Path(temp_path).unlink(missing_ok=True)
        raise PublishError(f"Could not download media_url: {exc}") from exc

    size = Path(temp_path).stat().st_size
    if size <= 0:
        Path(temp_path).unlink(missing_ok=True)
        raise PublishError("Downloaded video is empty.")
    if size > max_bytes:
        Path(temp_path).unlink(missing_ok=True)
        raise PublishError(f"Video is larger than X_MAX_MEDIA_MB={max_mb} MB.")
    return temp_path, content_type, size


def _post_multipart(url: str, headers: dict[str, str], fields: dict[str, str], file_bytes: bytes) -> dict[str, Any]:
    boundary = f"----trojan{uuid.uuid4().hex}"
    parts: list[bytes] = []
    for key, value in fields.items():
        parts.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{key}\"\r\n\r\n{value}\r\n".encode("utf-8")
        )
    parts.append(
        (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"media\"; filename=\"chunk.mp4\"\r\n"
            "Content-Type: video/mp4\r\n\r\n"
        ).encode("utf-8")
        + file_bytes
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))
    body = b"".join(parts)
    request = urllib.request.Request(
        url,
        data=body,
        headers={**headers, "Content-Type": f"multipart/form-data; boundary={boundary}", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            raw = response.read().decode("utf-8", errors="replace")
            return json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        raise PublishError(f"Media append failed with HTTP {exc.code}: {raw[:500]}") from exc
    except urllib.error.URLError as exc:
        raise PublishError(f"Media append network error: {exc.reason}") from exc


def _wait_for_media(token: str, base: str, media_id: str, processing_info: dict[str, Any] | None) -> None:
    timeout = env_float("X_UPLOAD_TIMEOUT_SECONDS", 600.0, minimum=5.0)
    deadline = time.monotonic() + timeout
    info = processing_info
    while info and str(info.get("state")) not in {"succeeded", "failed"}:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise PublishError(f"X media upload {media_id} was still processing after {timeout:.0f}s.")
        wait = min(float(info.get("check_after_secs") or 2), remaining)
        time.sleep(max(0.5, wait))
        url = f"{base}/media/upload?command=STATUS&media_id={quote(media_id)}"
        response = request_json("GET", url, headers=_auth(token), timeout=30)
        info = (response.get("data") or {}).get("processing_info")
    if info and str(info.get("state")) == "failed":
        error = info.get("error") or {}
        raise PublishError(f"X media processing failed: {error.get('message') or info}")


def upload_video(token: str, base: str, url: str) -> str:
    """Download a public video URL and upload it with the official v2 chunked media flow."""
    path, content_type, size = _download_video(url)
    try:
        headers = _auth(token)
        init = request_json(
            "POST",
            f"{base}/media/upload/initialize",
            headers=headers,
            json_body={
                "media_type": content_type.split(";")[0].strip() or "video/mp4",
                "total_bytes": size,
                "media_category": "tweet_video",
            },
            timeout=60,
        )
        media_id = str((init.get("data") or {}).get("id") or "")
        if not media_id:
            raise PublishError("X media initialize did not return a media id.")

        with Path(path).open("rb") as handle:
            segment_index = 0
            while True:
                chunk = handle.read(CHUNK_BYTES)
                if not chunk:
                    break
                _post_multipart(
                    f"{base}/media/upload/{quote(media_id)}/append",
                    headers,
                    {"segment_index": str(segment_index)},
                    chunk,
                )
                segment_index += 1

        final = request_json(
            "POST",
            f"{base}/media/upload/{quote(media_id)}/finalize",
            headers=headers,
            timeout=60,
        )
        processing_info = (final.get("data") or {}).get("processing_info")
        _wait_for_media(token, base, media_id, processing_info)
        return media_id
    finally:
        Path(path).unlink(missing_ok=True)


def publish_post(post: dict[str, Any], *, dry_run: bool = False, store: QueueStore | None = None) -> dict[str, Any]:
    """Publish a queued X thread, or preview payloads with dry_run=True."""
    store = store or QueueStore()
    post_id = post.get("post_id", "")
    if post.get("platform") != "x":
        raise PublishError(f"Post {post_id} is for {post.get('platform')!r}, not x.")
    thread = _thread_from_post(post)
    metadata = post.get("metadata") or {}
    media_url = (post.get("media_url") or "").strip()
    provided_media_id = str(metadata.get("x_media_id") or "").strip()
    config = _config()

    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "platform": "x",
            "post_id": post_id,
            "payloads": _preview_payloads(thread, media_url=media_url, provided_media_id=provided_media_id),
            "media_plan": (
                "Use metadata.x_media_id without uploading."
                if provided_media_id
                else f"Upload video from {media_url} with POST /2/media/upload/initialize -> append -> finalize -> status before posting."
                if media_url
                else "No media attached."
            ),
            "character_counts": [len(text) for text in thread],
            "endpoints": {
                "create_post": f"{config['base']}/tweets",
                "media_initialize": f"{config['base']}/media/upload/initialize",
            },
            "note": "No network call was made and the queue was not changed.",
        }

    status = post.get("status")
    if status in {"published", "cancelled"}:
        raise PublishError(f"Post {post_id} is {status}; it cannot be published again.")
    tweet_ids: list[str] = []
    try:
        if not config["token"]:
            raise PublishError("Missing X_USER_ACCESS_TOKEN. Create an X developer app with user-context OAuth 2.0 and put the token in .env.")
        media_id = ""
        if provided_media_id:
            media_id = provided_media_id
        elif media_url:
            media_id = upload_video(config["token"], config["base"], media_url)

        previous_id = ""
        for index, text in enumerate(thread, start=1):
            payload: dict[str, Any] = {"text": text}
            if previous_id:
                payload["reply"] = {"in_reply_to_tweet_id": previous_id}
            if index == 1 and media_id:
                payload["media"] = {"media_ids": [media_id]}
            response = request_json(
                "POST",
                f"{config['base']}/tweets",
                headers=_auth(config["token"]),
                json_body=payload,
                timeout=60,
            )
            data = response.get("data") if isinstance(response.get("data"), dict) else {}
            tweet_id = str(data.get("id") or response.get("id") or "")
            if not tweet_id:
                raise PublishError(f"X did not return a post id for thread item {index}. Response keys: {sorted(response.keys())}")
            tweet_ids.append(tweet_id)
            previous_id = tweet_id

        updated = store.set_status(
            post_id,
            "published",
            remote_id=tweet_ids[0],
            error="",
            published_at=to_iso(utc_now()),
        )
        return {
            "ok": True,
            "dry_run": False,
            "platform": "x",
            "post_id": post_id,
            "tweet_ids": tweet_ids,
            "thread_url": f"https://x.com/i/web/status/{tweet_ids[0]}",
            "media_id": media_id or None,
            "post": updated,
        }
    except Exception as exc:
        prefix = ""
        if tweet_ids:
            prefix = f"Thread stopped after {len(tweet_ids)} of {len(thread)} posts (ids: {', '.join(tweet_ids)}). "
        message = (prefix + str(exc))[:1500]
        try:
            store.set_status(post_id, "failed", error=f"X publish failed: {message}")
        except QueueError:
            pass
        if isinstance(exc, (PublishError, HttpError, QueueError)):
            raise PublishError(message) from exc
        raise PublishError(message) from exc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Publish one queued X thread via the official X API v2.")
    parser.add_argument("--post-id", required=True, help="Queue post id.")
    parser.add_argument("--dry-run", action="store_true", help="Print planned payloads. No network call.")
    args = parser.parse_args(argv)

    try:
        store = QueueStore()
        post = store.get_post(args.post_id)
        result = publish_post(post, dry_run=args.dry_run, store=store)
        _print_json(result)
        return 0
    except (PublishError, HttpError, QueueError, ValueError) as exc:
        _print_json({"ok": False, "error": {"code": getattr(exc, "code", "publish_error"), "message": str(exc)}})
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
