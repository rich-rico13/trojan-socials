#!/usr/bin/env python3
"""Upload a video or image to S3-compatible storage (AWS S3 or Cloudflare R2).

Examples:
    python scripts/upload_media.py reel.mp4 --dry-run
    python scripts/upload_media.py reel.mp4 --key socials/2026/12/reel.mp4

Required env for a live upload:
    S3_ENDPOINT_URL or R2_ACCOUNT_ID, S3_BUCKET or R2_BUCKET,
    S3_ACCESS_KEY_ID or R2_ACCESS_KEY_ID, S3_SECRET_ACCESS_KEY or R2_SECRET_ACCESS_KEY.
    Set S3_PUBLIC_BASE_URL or R2_PUBLIC_BASE_URL so the printed URL is publicly reachable.
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import sys
from pathlib import Path
from typing import Any
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from trojan_core.config import env_str  # noqa: E402
from trojan_core.utils import utc_now  # noqa: E402


def _print_json(data: Any) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False))


def resolve_storage_config() -> dict[str, Any]:
    endpoint = env_str("S3_ENDPOINT_URL")
    account_id = env_str("R2_ACCOUNT_ID")
    if not endpoint and account_id:
        endpoint = f"https://{account_id}.r2.cloudflarestorage.com"
    access_key = env_str("S3_ACCESS_KEY_ID") or env_str("R2_ACCESS_KEY_ID")
    secret_key = env_str("S3_SECRET_ACCESS_KEY") or env_str("R2_SECRET_ACCESS_KEY")
    bucket = env_str("S3_BUCKET") or env_str("R2_BUCKET")
    public_base = env_str("S3_PUBLIC_BASE_URL") or env_str("R2_PUBLIC_BASE_URL")
    region = env_str("S3_REGION") or ("auto" if endpoint else "us-east-1")
    return {
        "endpoint_url": endpoint or None,
        "region": region,
        "access_key_id": access_key,
        "secret_access_key": secret_key,
        "bucket": bucket,
        "public_base_url": public_base.rstrip("/") if public_base else "",
        "prefix": env_str("S3_PREFIX", "socials").strip("/") or "socials",
    }


def build_object_key(filename: str, *, prefix: str, key: str | None = None) -> str:
    if key:
        return key.strip().lstrip("/")
    safe_name = filename.replace(" ", "-")
    return f"{prefix}/{utc_now():%Y/%m}/{safe_name}"


def public_url_for(config: dict[str, Any], key: str) -> str | None:
    base = config.get("public_base_url") or ""
    if not base:
        return None
    return f"{base}/{quote(key)}"


def upload_file(file_path: str | Path, *, key: str | None = None, content_type: str | None = None) -> dict[str, Any]:
    """Upload one file with the official S3 API (boto3) and return its location."""
    path = Path(file_path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"File not found: {path}")
    size = path.stat().st_size
    if size <= 0:
        raise ValueError("Refusing to upload an empty file.")

    config = resolve_storage_config()
    missing = [name for name in ("bucket", "access_key_id", "secret_access_key") if not config.get(name)]
    if missing:
        friendly = {
            "bucket": "S3_BUCKET or R2_BUCKET",
            "access_key_id": "S3_ACCESS_KEY_ID or R2_ACCESS_KEY_ID",
            "secret_access_key": "S3_SECRET_ACCESS_KEY or R2_SECRET_ACCESS_KEY",
        }
        raise RuntimeError("Missing storage config: " + ", ".join(friendly[name] for name in missing))

    object_key = build_object_key(path.name, prefix=config["prefix"], key=key)
    guessed_type = content_type or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    url = public_url_for(config, object_key)

    try:
        import boto3  # imported lazily so other scripts do not need boto3 at import time
    except ImportError as exc:
        raise RuntimeError("boto3 is required for uploads. Run: pip install -r requirements.txt") from exc

    client_kwargs: dict[str, Any] = {
        "aws_access_key_id": config["access_key_id"],
        "aws_secret_access_key": config["secret_access_key"],
        "region_name": config["region"],
    }
    if config["endpoint_url"]:
        client_kwargs["endpoint_url"] = config["endpoint_url"]
    client = boto3.client("s3", **client_kwargs)

    with path.open("rb") as handle:
        response = client.put_object(
            Bucket=config["bucket"],
            Key=object_key,
            Body=handle,
            ContentType=guessed_type,
        )

    return {
        "ok": True,
        "bucket": config["bucket"],
        "key": object_key,
        "bytes": size,
        "content_type": guessed_type,
        "url": url,
        "etag": response.get("ETag", ""),
        "note": (
            "Use this public URL as media_url in schedule_post."
            if url
            else "No public base URL is configured. Set S3_PUBLIC_BASE_URL or R2_PUBLIC_BASE_URL (or the bucket's public/custom domain) before publishing."
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Upload media to S3 or Cloudflare R2 with the official S3 API.")
    parser.add_argument("file", help="Local path to the video or image.")
    parser.add_argument("--key", default=None, help="Exact object key. Default: {S3_PREFIX}/YYYY/MM/{filename}.")
    parser.add_argument("--content-type", default=None, help="Override the guessed MIME type.")
    parser.add_argument("--dry-run", action="store_true", help="Print the planned upload without network calls or credentials.")
    args = parser.parse_args(argv)

    try:
        path = Path(args.file).expanduser().resolve()
        if args.dry_run:
            if not path.is_file():
                raise FileNotFoundError(f"File not found: {path}")
            size = path.stat().st_size
            config = resolve_storage_config()
            object_key = build_object_key(path.name, prefix=config["prefix"], key=args.key)
            content_type = args.content_type or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            _print_json(
                {
                    "ok": True,
                    "dry_run": True,
                    "file": str(path),
                    "bucket": config["bucket"] or "<S3_BUCKET or R2_BUCKET>",
                    "key": object_key,
                    "bytes": size,
                    "content_type": content_type,
                    "endpoint_url": config["endpoint_url"] or "<AWS S3 default>",
                    "url": public_url_for(config, object_key),
                    "note": "No network call made. Provide storage env vars and omit --dry-run to upload.",
                }
            )
            return 0

        result = upload_file(path, key=args.key, content_type=args.content_type)
        _print_json(result)
        return 0
    except (RuntimeError, ValueError, OSError) as exc:
        _print_json({"ok": False, "error": {"code": "upload_failed", "message": str(exc)}})
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
