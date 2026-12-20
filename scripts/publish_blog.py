#!/usr/bin/env python3
"""Publish one queued blog post as an SEO-ready Markdown file.

This stub writes a static-site-friendly file with front matter (Hugo, Astro,
Eleventy, Jekyll, Next.js content collections, and similar). Connect the output
directory to your own site's deploy pipeline. No third-party bot is used.

Examples:
    python scripts/publish_blog.py --post-id blo-abc123 --dry-run
    python scripts/publish_blog.py --post-id blo-abc123

Env (optional):
    BLOG_OUTPUT_DIR       default: published/blog inside the project
    BLOG_PUBLIC_BASE_URL  used to build the canonical URL and queue remote_id
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from trojan_core.config import blog_output_dir, env_str  # noqa: E402
from trojan_core.queue_store import QueueError, QueueStore  # noqa: E402
from trojan_core.utils import to_iso, utc_now  # noqa: E402


class PublishError(RuntimeError):
    pass


def _print_json(data: Any) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False))


def _slugify(text: str, max_chars: int = 80) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    if len(slug) > max_chars:
        slug = slug[:max_chars].rsplit("-", 1)[0].strip("-")
    return slug or "post"


def _quoted(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def build_article(post: dict[str, Any]) -> dict[str, Any]:
    metadata = post.get("metadata") or {}
    blog = metadata.get("blog") if isinstance(metadata.get("blog"), dict) else {}

    title = str(blog.get("title") or post.get("title") or post.get("hook_used") or post.get("post_id") or "Untitled").strip()
    slug = _slugify(str(blog.get("slug") or f"{post.get('video_angle') or 'post'}-{post.get('post_id') or title}"))
    description = str(blog.get("meta_description") or post.get("caption") or post.get("cta") or "").strip()
    if not description:
        description = f"{title} — a practical breakdown."

    body = str(blog.get("body_markdown") or "").strip()
    if not body:
        parts = [f"# {title}", ""]
        if post.get("caption"):
            parts.extend([str(post["caption"]).strip(), ""])
        if post.get("cta"):
            parts.extend([str(post["cta"]).strip(), ""])
        body = "\n".join(parts).strip() + "\n"

    tags = []
    for tag in post.get("hashtags") or []:
        cleaned = str(tag).lstrip("#").strip()
        if cleaned:
            tags.append(cleaned)

    written_at = to_iso(utc_now())
    public_base = env_str("BLOG_PUBLIC_BASE_URL").rstrip("/")
    canonical = f"{public_base}/{slug}" if public_base else ""
    keywords = [str(keyword) for keyword in (post.get("keywords") or []) if str(keyword).strip()]

    front_matter_lines = [
        "---",
        f"title: {_quoted(title)}",
        f"slug: {_quoted(slug)}",
        f"description: {_quoted(description)}",
        f"date: {_quoted(written_at)}",
        f"tags: {json.dumps(tags, ensure_ascii=False)}",
    ]
    if canonical:
        front_matter_lines.append(f"canonical: {_quoted(canonical)}")
    if keywords:
        front_matter_lines.append(f"keywords: {json.dumps(keywords, ensure_ascii=False)}")
    front_matter_lines.append("---")
    markdown = "\n".join(front_matter_lines) + "\n\n" + body.strip() + "\n"
    word_count = len(re.findall(r"\b\w+\b", body))
    return {
        "title": title,
        "slug": slug,
        "description": description,
        "tags": tags,
        "canonical": canonical or None,
        "written_at": written_at,
        "markdown": markdown,
        "word_count": word_count,
        "outline": blog.get("outline") or [line[3:].strip() for line in body.splitlines() if line.startswith("## ")],
    }


def publish_post(post: dict[str, Any], *, dry_run: bool = False, store: QueueStore | None = None) -> dict[str, Any]:
    """Write one queued blog post to BLOG_OUTPUT_DIR, or preview it with dry_run=True."""
    store = store or QueueStore()
    post_id = post.get("post_id", "")
    if post.get("platform") != "blog":
        raise PublishError(f"Post {post_id} is for {post.get('platform')!r}, not blog.")

    try:
        article = build_article(post)
        output_dir = blog_output_dir()
        path = output_dir / f"{article['slug']}.md"

        if dry_run:
            return {
                "ok": True,
                "dry_run": True,
                "platform": "blog",
                "post_id": post_id,
                "slug": article["slug"],
                "title": article["title"],
                "description": article["description"],
                "path": str(path),
                "canonical": article["canonical"],
                "word_count": article["word_count"],
                "outline": article["outline"],
                "markdown_preview": article["markdown"][:1400],
                "markdown_length": len(article["markdown"]),
                "note": "No file was written and the queue was not changed.",
            }

        status = post.get("status")
        if status in {"published", "cancelled"}:
            raise PublishError(f"Post {post_id} is {status}; it cannot be published again.")

        output_dir.mkdir(parents=True, exist_ok=True)
        path.write_text(article["markdown"], encoding="utf-8")
        remote_id = article["canonical"] or str(path)
        updated = store.set_status(
            post_id,
            "published",
            remote_id=remote_id,
            error="",
            published_at=to_iso(utc_now()),
        )
        return {
            "ok": True,
            "dry_run": False,
            "platform": "blog",
            "post_id": post_id,
            "slug": article["slug"],
            "title": article["title"],
            "description": article["description"],
            "path": str(path),
            "canonical": article["canonical"],
            "word_count": article["word_count"],
            "bytes": path.stat().st_size,
            "outline": article["outline"],
            "next_step": "Commit the Markdown file or let your static-site generator pick it up from BLOG_OUTPUT_DIR, then deploy through your normal pipeline.",
            "post": updated,
        }
    except Exception as exc:
        if not dry_run:
            try:
                store.set_status(post_id, "failed", error=f"Blog publish failed: {str(exc)[:1500]}")
            except QueueError:
                pass
        if isinstance(exc, (PublishError, QueueError, OSError)):
            raise
        raise PublishError(str(exc)) from exc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Publish one queued blog post as SEO-ready Markdown.")
    parser.add_argument("--post-id", required=True, help="Queue post id.")
    parser.add_argument("--dry-run", action="store_true", help="Preview the Markdown output. No file is written.")
    args = parser.parse_args(argv)

    try:
        store = QueueStore()
        post = store.get_post(args.post_id)
        result = publish_post(post, dry_run=args.dry_run, store=store)
        _print_json(result)
        return 0
    except (PublishError, QueueError, ValueError, OSError) as exc:
        _print_json({"ok": False, "error": {"code": getattr(exc, "code", "publish_error"), "message": str(exc)}})
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
