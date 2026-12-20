#!/usr/bin/env python3
"""Audit campaign bundles and spawned micro-tool sites.

Checks
------
Campaign bundle (plan, video prompts, drafts, schedule calls, queue.json):
- CTA parity across plan angles, video prompt packs, platform drafts, and queue posts.
- The custom CTA replaces the on-screen end card and appears in platform copy.
- Hooks match the plan angle across prompts, drafts, calls, and queue posts.
- Calls match queue posts, and empty media_url is flagged awaiting_render.

Spawned site bundle:
- Clean sitemap.xml structure (<loc> + <lastmod>, no keyword-stuffed slugs, no dead URLs).
- Valid WebApplication JSON-LD whose creator matches the brand anchor and carries sameAs.
- Natural alt text attribution: "<UI/shot description> — built by <brand_anchor>".
- UTM tags on every external CTA link, plus the optional X-Built-By header.

Exit codes: 0 = clean, 1 = issues found, 2 = invalid input.
"""

from __future__ import annotations

import argparse
import html as html_lib
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_CAMPAIGN_DIR = "examples/auto-dj-week-1"
DEFAULT_QUEUE = "examples/auto-dj-week-1/queue.json"

LINK_PLACEMENT_PATTERNS: list[tuple[str, str]] = [
    (r"\bopen[- ]source repo link is on the profile\b", "profile"),
    (r"\brepo link is on the profile\b", "profile"),
    (r"\blink is on the profile\b", "profile"),
    (r"\brepo link in the description\b", "description"),
    (r"\blink in the description\b", "description"),
    (r"\brepo link in bio\b", "bio"),
    (r"\blink in bio\b", "bio"),
    (r"\blink in the last post\b", "last_post"),
    (r"\blink at the end of the thread\b", "last_post"),
]
PLATFORM_PLACEMENTS: dict[str, set[str | None]] = {
    "instagram": {"bio"},
    "tiktok": {"bio"},
    "youtube_shorts": {"description"},
    "x": {"profile", "last_post"},
}
VIDEO_PLATFORMS = ("instagram", "tiktok", "youtube_shorts")
QUEUE_COMPARE_FIELDS = (
    "platform",
    "hook_used",
    "video_angle",
    "scheduled_for",
    "post_id",
    "title",
    "caption",
    "hashtags",
    "cta",
    "keywords",
    "trial_graduation",
    "trial_fallback",
    "thread",
    "media_url",
)
REQUIRED_QUEUE_FIELDS = (
    "post_id",
    "platform",
    "hook_used",
    "video_angle",
    "status",
    "scheduled_for",
    "metrics",
    "cta",
    "media_url",
)
SITEMAP_NS = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}


def cta_details(text: str) -> tuple[str, str | None]:
    """Return (offer core, link placement) so platform-adapted CTAs compare fairly."""
    raw = re.sub(r"\s+", " ", str(text or "").strip().lower())
    placement: str | None = None
    core = raw
    for pattern, name in LINK_PLACEMENT_PATTERNS:
        if re.search(pattern, core):
            placement = name
            core = re.sub(pattern, "<link>", core)
            break
    core = re.sub(r"\bopen[- ]source\s+(?=<link>)", "", core)
    core = re.sub(r"[^a-z0-9<>\s]", " ", core)
    core = re.sub(r"\s+", " ", core).strip()
    return core, placement


def _issue(code: str, where: str, message: str, scope: str = "") -> dict[str, Any]:
    item: dict[str, Any] = {"code": code, "where": where, "message": message}
    if scope:
        item["scope"] = scope
    return item


def _load_json(path: Path, label: str, issues: list[dict[str, Any]]) -> Any:
    if not path.exists():
        issues.append(_issue("missing_artifact", str(path), f"{label} is missing: {path}"))
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        issues.append(_issue("invalid_artifact", str(path), f"{label} is not valid JSON: {exc}"))
        return None


# ---------------------------------------------------------------------------
# Campaign bundle audit


def audit_campaign(campaign_dir: str | Path, queue_path: str | Path) -> dict[str, Any]:
    campaign = Path(campaign_dir)
    queue_file = Path(queue_path)
    issues: list[dict[str, Any]] = []

    plan = _load_json(campaign / "plan.json", "plan.json", issues)
    prompts = _load_json(campaign / "video_prompts.json", "video_prompts.json", issues)
    drafts = _load_json(campaign / "drafts.json", "drafts.json", issues)
    calls = _load_json(campaign / "schedule_post_calls.json", "schedule_post_calls.json", issues)
    queue = _load_json(queue_file, "queue.json", issues)

    if not isinstance(plan, dict) or not isinstance(prompts, dict) or not isinstance(drafts, dict) or not isinstance(calls, list) or not isinstance(queue, dict):
        return {
            "ok": False,
            "campaign_dir": str(campaign),
            "queue_path": str(queue_file),
            "summary": {},
            "cta_parity": {},
            "issues": issues,
        }

    # ---- Plan: one CTA across all angles
    plan_angles: dict[str, dict[str, Any]] = {}
    for angle in plan.get("angles") or []:
        if isinstance(angle, dict) and angle.get("angle_id"):
            plan_angles[str(angle["angle_id"])] = angle
    plan_ctas = {
        angle_id: re.sub(r"\s+", " ", str(angle.get("cta") or "").strip())
        for angle_id, angle in plan_angles.items()
    }
    plan_hooks = {
        angle_id: str(angle.get("hook_used") or "").strip()
        for angle_id, angle in plan_angles.items()
    }
    if not plan_angles:
        issues.append(_issue("plan_angles_missing", "plan.json", "Plan has no angles."))
    canonical_cta = next((cta for cta in plan_ctas.values() if cta), "")
    if not canonical_cta:
        issues.append(_issue("plan_cta_missing", "plan.json", "Plan angles have no CTA."))
    for angle_id, cta in plan_ctas.items():
        if not cta:
            issues.append(_issue("plan_cta_missing", f"plan.json:angles.{angle_id}", "Angle has no CTA."))
        elif cta != canonical_cta:
            issues.append(
                _issue(
                    "plan_cta_inconsistent",
                    f"plan.json:angles.{angle_id}",
                    f"Angle CTA {cta!r} differs from the plan canonical CTA {canonical_cta!r}.",
                )
            )
    canonical_core, canonical_placement = cta_details(canonical_cta)

    # ---- Video prompt packs
    prompt_by_angle: dict[str, dict[str, Any]] = {}
    prompt_angles = prompts.get("angles") or []
    for pack in prompt_angles:
        if not isinstance(pack, dict) or not pack.get("angle_id"):
            continue
        angle_id = str(pack["angle_id"])
        prompt_by_angle[angle_id] = pack
        where = f"video_prompts.json:angles.{angle_id}"
        plan_angle = plan_angles.get(angle_id)
        if plan_angle is None:
            issues.append(_issue("prompt_unknown_angle", where, f"Prompt pack angle {angle_id!r} is not in the plan."))
            continue
        expected_cta = plan_ctas.get(angle_id, "")
        pack_cta = re.sub(r"\s+", " ", str(pack.get("cta") or "").strip())
        if pack_cta != expected_cta:
            issues.append(
                _issue(
                    "prompt_cta_mismatch",
                    where,
                    f"Prompt pack CTA {pack_cta!r} does not match the plan CTA {expected_cta!r}.",
                )
            )
        notes = pack.get("editor_notes") or []
        if isinstance(notes, str):
            notes = [notes]
        if expected_cta and f"End CTA overlay: {expected_cta}" not in notes:
            issues.append(
                _issue(
                    "prompt_editor_cta_missing",
                    where,
                    f"Prompt editor_notes do not carry the end CTA overlay {expected_cta!r}.",
                )
            )
        if str(pack.get("hook_used") or "").strip() != plan_hooks.get(angle_id, ""):
            issues.append(
                _issue(
                    "prompt_hook_mismatch",
                    where,
                    f"Prompt hook {pack.get('hook_used')!r} does not match the plan hook for {angle_id}.",
                )
            )
    for angle_id in plan_angles:
        if angle_id not in prompt_by_angle:
            issues.append(_issue("prompt_pack_missing", "video_prompts.json", f"No prompt pack for plan angle {angle_id!r}."))

    # ---- Drafts (platform -> angle -> draft)
    draft_index: dict[tuple[str, str], dict[str, Any]] = {}
    draft_platform_ctas: dict[str, list[str]] = {}
    for platform, angle_map in drafts.items():
        if not isinstance(angle_map, dict):
            continue
        for angle_id, draft in angle_map.items():
            if not isinstance(draft, dict):
                continue
            key = (str(platform), str(angle_id))
            draft_index[key] = draft
            where = f"drafts.json:{platform}.{angle_id}"
            draft_cta = re.sub(r"\s+", " ", str(draft.get("cta") or "").strip())
            qf = draft.get("queue_fields") if isinstance(draft.get("queue_fields"), dict) else {}
            qf_cta = re.sub(r"\s+", " ", str(qf.get("cta") or "").strip())
            draft_platform_ctas.setdefault(str(platform), [])
            if draft_cta and draft_cta not in draft_platform_ctas[str(platform)]:
                draft_platform_ctas[str(platform)].append(draft_cta)
            plan_cta = plan_ctas.get(str(angle_id), canonical_cta)
            if not draft_cta:
                issues.append(_issue("draft_cta_missing", where, "Draft has no CTA."))
            if draft_cta != qf_cta:
                issues.append(
                    _issue(
                        "draft_queue_fields_cta_mismatch",
                        where,
                        f"Draft cta {draft_cta!r} does not match queue_fields.cta {qf_cta!r}.",
                    )
                )
            core, placement = cta_details(qf_cta or draft_cta)
            if plan_cta and core != cta_details(plan_cta)[0]:
                issues.append(
                    _issue(
                        "draft_cta_offer_mismatch",
                        where,
                        f"Draft CTA offer {draft_cta!r} does not match the plan offer {plan_cta!r}.",
                    )
                )
            if canonical_placement is not None or placement is not None:
                allowed = PLATFORM_PLACEMENTS.get(str(platform), {canonical_placement})
                if placement not in allowed:
                    issues.append(
                        _issue(
                            "draft_cta_placement_mismatch",
                            where,
                            f"{platform} CTA placement {placement!r} does not fit the platform (allowed: {sorted(p for p in allowed if p)}).",
                        )
                    )
            if str(draft.get("hook_used") or "").strip() != plan_hooks.get(str(angle_id), str(draft.get("hook_used") or "").strip()):
                issues.append(
                    _issue(
                        "draft_hook_mismatch",
                        where,
                        f"Draft hook {draft.get('hook_used')!r} does not match the plan hook for {angle_id}.",
                    )
                )

            inner = draft.get("draft") if isinstance(draft.get("draft"), dict) else {}
            if str(platform) in VIDEO_PLATFORMS:
                on_screen = inner.get("on_screen_text") or []
                if not on_screen or str(on_screen[-1]).strip() != (draft_cta or qf_cta):
                    issues.append(
                        _issue(
                            "draft_onscreen_cta_mismatch",
                            where,
                            "On-screen end card does not carry the draft CTA.",
                        )
                    )
                meta = qf.get("metadata") if isinstance(qf.get("metadata"), dict) else {}
                meta_on_screen = meta.get("on_screen_text") or []
                if meta_on_screen and str(meta_on_screen[-1]).strip() != (draft_cta or qf_cta):
                    issues.append(
                        _issue(
                            "draft_onscreen_cta_mismatch",
                            where,
                            "queue_fields.metadata.on_screen_text end card does not carry the draft CTA.",
                        )
                    )
                copy_text = ""
                if str(platform) in {"instagram", "tiktok"}:
                    copy_text = str(inner.get("caption") or "")
                elif str(platform) == "youtube_shorts":
                    copy_text = str(inner.get("description") or "")
                if draft_cta and copy_text and draft_cta not in copy_text:
                    issues.append(
                        _issue("draft_copy_missing_cta", where, "Caption or description does not include the CTA.")
                    )
            elif str(platform) == "x":
                thread = inner.get("thread") or []
                if not thread or str(thread[-1]).strip() != (draft_cta or qf_cta):
                    issues.append(
                        _issue("draft_copy_missing_cta", where, "Last post in the X thread is not the CTA.")
                    )
                if thread and re.search(r"https?://", str(thread[0])):
                    issues.append(_issue("x_link_in_first_post", where, "X post 1 contains a link."))

    # ---- Queue posts
    posts = queue.get("posts")
    if not isinstance(posts, list):
        issues.append(_issue("invalid_artifact", str(queue_file), "queue.json has no posts list."))
        posts = []
    queue_by_id: dict[str, dict[str, Any]] = {}
    awaiting_render = 0
    with_media = 0
    for post in posts:
        if not isinstance(post, dict):
            continue
        post_id = str(post.get("post_id") or "")
        where = f"queue.json:posts.{post_id or '?'}"
        if post_id in queue_by_id:
            issues.append(_issue("duplicate_post_id", where, f"Duplicate post_id {post_id!r}."))
        queue_by_id[post_id] = post
        for field in REQUIRED_QUEUE_FIELDS:
            if field not in post:
                issues.append(_issue("queue_missing_field", where, f"Queue post is missing required field {field!r}."))

        platform = str(post.get("platform") or "")
        angle_id = str(post.get("video_angle") or "")
        post_cta = re.sub(r"\s+", " ", str(post.get("cta") or "").strip())
        draft = draft_index.get((platform, angle_id))
        if draft is None:
            issues.append(
                _issue("queue_missing_draft", where, f"No draft found for {platform}/{angle_id}.")
            )
        else:
            qf = draft.get("queue_fields") if isinstance(draft.get("queue_fields"), dict) else {}
            expected_cta = re.sub(r"\s+", " ", str(qf.get("cta") or draft.get("cta") or "").strip())
            if post_cta != expected_cta:
                issues.append(
                    _issue(
                        "queue_cta_mismatch",
                        where,
                        f"Queue cta {post_cta!r} does not match the draft CTA {expected_cta!r}.",
                    )
                )
            plan_cta = plan_ctas.get(angle_id, canonical_cta)
            if plan_cta and cta_details(post_cta)[0] != cta_details(plan_cta)[0]:
                issues.append(
                    _issue(
                        "queue_cta_offer_mismatch",
                        where,
                        f"Queue CTA offer {post_cta!r} does not match the plan CTA {plan_cta!r}.",
                    )
                )
            if str(post.get("hook_used") or "").strip() != plan_hooks.get(angle_id, str(post.get("hook_used") or "").strip()):
                issues.append(
                    _issue(
                        "queue_hook_mismatch",
                        where,
                        f"Queue hook does not match the plan hook for {angle_id}.",
                    )
                )
            if platform in VIDEO_PLATFORMS:
                meta = post.get("metadata") if isinstance(post.get("metadata"), dict) else {}
                on_screen = meta.get("on_screen_text") or []
                if on_screen and str(on_screen[-1]).strip() != post_cta:
                    issues.append(
                        _issue(
                            "queue_onscreen_cta_mismatch",
                            where,
                            "Queue metadata on_screen_text end card does not carry the queue CTA.",
                        )
                    )

        media_url = str(post.get("media_url") or "").strip()
        meta = post.get("metadata") if isinstance(post.get("metadata"), dict) else {}
        media_status = str(meta.get("media_status") or "")
        if not media_url:
            awaiting_render += 1
            if media_status != "awaiting_render":
                issues.append(
                    _issue(
                        "media_awaiting_render_missing",
                        where,
                        "media_url is empty but metadata.media_status is not 'awaiting_render'.",
                    )
                )
        else:
            with_media += 1
            if media_status == "awaiting_render":
                issues.append(
                    _issue(
                        "media_status_stale",
                        where,
                        "media_url is set but metadata.media_status still says 'awaiting_render'.",
                    )
                )
            if not re.match(r"^https?://", media_url, re.I):
                issues.append(_issue("media_url_invalid", where, "media_url is not a public http(s) URL."))

    queue_pairs = {(str(p.get("platform") or ""), str(p.get("video_angle") or "")) for p in posts if isinstance(p, dict)}
    for platform, angle_id in sorted(set(draft_index) - queue_pairs):
        issues.append(
            _issue("missing_queue_post", f"drafts.json:{platform}.{angle_id}", "Draft has no queued post.")
        )

    # ---- Schedule calls vs queue and drafts
    for index, call in enumerate(calls):
        if not isinstance(call, dict):
            continue
        args = call.get("args") if isinstance(call.get("args"), dict) else call
        post_id = str(args.get("post_id") or "")
        where = f"schedule_post_calls.json[{index}].{post_id or '?'}"
        post = queue_by_id.get(post_id)
        if post is None:
            issues.append(_issue("call_missing_post", where, f"Schedule call post_id {post_id!r} is not in queue.json."))
            continue
        for field in QUEUE_COMPARE_FIELDS:
            if field in args and args.get(field) != post.get(field):
                issues.append(
                    _issue(
                        "call_queue_mismatch",
                        where,
                        f"Call field {field!r} does not match queue.json for {post_id}.",
                    )
                )
        args_meta = args.get("metadata") if isinstance(args.get("metadata"), dict) else {}
        post_meta = post.get("metadata") if isinstance(post.get("metadata"), dict) else {}
        for meta_key, meta_value in args_meta.items():
            if meta_key in post_meta and post_meta.get(meta_key) != meta_value:
                issues.append(
                    _issue(
                        "call_queue_mismatch",
                        where,
                        f"Call metadata.{meta_key} does not match queue.json metadata for {post_id}.",
                    )
                )
        draft = draft_index.get((str(post.get("platform") or ""), str(post.get("video_angle") or "")))
        if draft is not None:
            qf = draft.get("queue_fields") if isinstance(draft.get("queue_fields"), dict) else {}
            expected_cta = re.sub(r"\s+", " ", str(qf.get("cta") or draft.get("cta") or "").strip())
            call_cta = re.sub(r"\s+", " ", str(args.get("cta") or "").strip())
            if expected_cta and call_cta != expected_cta:
                issues.append(
                    _issue(
                        "call_cta_mismatch",
                        where,
                        f"Schedule call cta {call_cta!r} does not match the draft CTA {expected_cta!r}.",
                    )
                )

    platform_ctas = {
        platform: values[0] if len(values) == 1 else values
        for platform, values in sorted(draft_platform_ctas.items())
    }
    summary = {
        "plan_angles": len(plan_angles),
        "prompt_packs": len(prompt_by_angle),
        "drafts": len(draft_index),
        "schedule_calls": len(calls),
        "queue_posts": len(posts),
        "awaiting_render": awaiting_render,
        "with_media": with_media,
        "queued_posts": sum(1 for p in posts if isinstance(p, dict) and p.get("status") == "queued"),
    }
    return {
        "ok": not issues,
        "campaign_dir": str(campaign),
        "queue_path": str(queue_file),
        "summary": summary,
        "cta_parity": {
            "canonical_cta": canonical_cta,
            "canonical_offer_core": canonical_core,
            "plan_ctas": plan_ctas,
            "platform_ctas": platform_ctas,
            "prompt_ctas": {
                angle_id: re.sub(r"\s+", " ", str(pack.get("cta") or "").strip())
                for angle_id, pack in prompt_by_angle.items()
            },
        },
        "issues": issues,
    }


# ---------------------------------------------------------------------------
# Spawned site audit


def _parse_json_ld(html_text: str) -> tuple[list[dict[str, Any]], list[str]]:
    blocks: list[dict[str, Any]] = []
    errors: list[str] = []
    for raw in re.findall(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', html_text, re.S | re.I):
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            errors.append(str(exc))
            continue
        if isinstance(parsed, list):
            blocks.extend(item for item in parsed if isinstance(item, dict))
        elif isinstance(parsed, dict):
            blocks.append(parsed)
    return blocks, errors


def _attr(tag: str, name: str) -> str | None:
    match = re.search(rf'\b{re.escape(name)}\s*=\s*"([^"]*)"', tag, re.I) or re.search(
        rf"\b{re.escape(name)}\s*=\s*'([^']*)'", tag, re.I
    )
    return html_lib.unescape(match.group(1)) if match else None


def _check_alt_texts(html_text: str, brand_anchor: str, where: str, issues: list[dict[str, Any]]) -> int:
    checked = 0
    suffix = f"— built by {brand_anchor}"
    for tag in re.findall(r"<img\b[^>]*>", html_text, re.I):
        checked += 1
        alt = _attr(tag, "alt")
        tag_where = f"{where}:img[{checked}]"
        if alt is None or not alt.strip():
            issues.append(_issue("alt_missing", tag_where, "Image has no alt text."))
            continue
        alt_clean = re.sub(r"\s+", " ", alt).strip()
        if not alt_clean.endswith(suffix):
            issues.append(
                _issue("alt_attribution_mismatch", tag_where, f"Alt text must end with '{suffix}'. Got: {alt_clean!r}.")
            )
            continue
        description = alt_clean[: -len(suffix)].strip(" —-")
        words = re.findall(r"[A-Za-z0-9']+", description)
        if len(description) > 140 or len(words) < 3 or len(words) > 20:
            issues.append(
                _issue("alt_not_natural", tag_where, f"Alt description must be a short natural phrase (3-20 words, <=140 chars): {description!r}.")
            )
        if "|" in description or description.count(",") > 2:
            issues.append(_issue("alt_stuffed", tag_where, f"Alt description looks like a keyword list: {description!r}."))
        lowered = [word.lower() for word in words]
        if any(lowered.count(word) > 2 for word in set(lowered) if len(word) > 2):
            issues.append(_issue("alt_stuffed", tag_where, f"Alt description repeats words too often: {description!r}."))
    return checked


def _check_utm_links(html_text: str, where: str, issues: list[dict[str, Any]]) -> dict[str, Any]:
    external = 0
    tagged = 0
    sources: set[str] = set()
    for tag in re.findall(r"<a\b[^>]*>", html_text, re.I):
        href = _attr(tag, "href") or ""
        if not re.match(r"^https?://", href, re.I):
            continue
        external += 1
        query = parse_qs(urlparse(href).query)
        source = (query.get("utm_source") or [""])[0].strip()
        if not source:
            issues.append(_issue("utm_missing", where, f"External CTA link has no utm_source: {href}"))
            continue
        tagged += 1
        sources.add(source)
    if len(sources) > 1:
        issues.append(
            _issue("utm_source_inconsistent", where, f"External links use more than one utm_source: {sorted(sources)}")
        )
    return {"external_links": external, "tagged_links": tagged, "utm_sources": sorted(sources)}


def audit_site(site_dir: str | Path, expected_brand: str = "") -> dict[str, Any]:
    site = Path(site_dir)
    issues: list[dict[str, Any]] = []
    index_path = site / "index.html"
    if not site.is_dir():
        return {"ok": False, "site_dir": str(site), "brand_anchor": "", "summary": {}, "issues": [_issue("missing_site", str(site), "Site folder does not exist.")]}
    if not index_path.exists():
        return {"ok": False, "site_dir": str(site), "brand_anchor": "", "summary": {}, "issues": [_issue("missing_file", str(index_path), "index.html is missing.")]}
    index_html = index_path.read_text(encoding="utf-8", errors="replace")

    # ---- JSON-LD + brand anchor
    blocks, json_errors = _parse_json_ld(index_html)
    for error in json_errors:
        issues.append(_issue("json_ld_invalid", str(index_path), f"JSON-LD block is not valid JSON: {error}"))
    web_app = next((block for block in blocks if str(block.get("@type")) == "WebApplication"), None)
    creator_name = ""
    same_as: list[str] = []
    if web_app is None:
        issues.append(_issue("json_ld_missing", str(index_path), "No WebApplication JSON-LD block found."))
    else:
        creator = web_app.get("creator")
        if not isinstance(creator, dict) or not str(creator.get("name") or "").strip():
            issues.append(_issue("creator_missing", str(index_path), "WebApplication JSON-LD has no creator.name."))
        else:
            creator_name = str(creator["name"]).strip()
            raw_same = creator.get("sameAs")
            if isinstance(raw_same, str):
                raw_same = [raw_same]
            if isinstance(raw_same, list):
                same_as = [str(item).strip() for item in raw_same if str(item).strip()]
            if not same_as:
                issues.append(_issue("creator_sameas_missing", str(index_path), "JSON-LD creator has no sameAs profile URLs."))
            for url in same_as:
                if not re.match(r"^https?://", url, re.I):
                    issues.append(_issue("creator_sameas_invalid", str(index_path), f"creator.sameAs is not an http(s) URL: {url!r}."))
        if expected_brand and creator_name and creator_name != expected_brand:
            issues.append(
                _issue("creator_mismatch", str(index_path), f"JSON-LD creator {creator_name!r} does not match expected brand_anchor {expected_brand!r}.")
            )

    meta_brand = ""
    meta_match = re.search(r'<meta\s+name="built-by"\s+content="([^"]*)"', index_html, re.I)
    if meta_match:
        meta_brand = html_lib.unescape(meta_match.group(1)).strip()
    else:
        issues.append(_issue("brand_meta_missing", str(index_path), 'Missing <meta name="built-by" content="..."> tag.'))
    brand_anchor = expected_brand or creator_name or meta_brand
    if meta_brand and creator_name and meta_brand != creator_name:
        issues.append(
            _issue("brand_meta_mismatch", str(index_path), f"built-by meta {meta_brand!r} does not match creator {creator_name!r}.")
        )
    if expected_brand and meta_brand and meta_brand != expected_brand:
        issues.append(
            _issue("brand_meta_mismatch", str(index_path), f"built-by meta {meta_brand!r} does not match expected brand_anchor {expected_brand!r}.")
        )

    headers_path = site / "_headers"
    if headers_path.exists():
        headers_text = headers_path.read_text(encoding="utf-8", errors="replace")
        header_match = re.search(r"X-Built-By:\s*(.+)", headers_text, re.I)
        if not header_match:
            issues.append(_issue("header_brand_missing", str(headers_path), "Optional X-Built-By header is missing."))
        elif brand_anchor and header_match.group(1).strip() != brand_anchor:
            issues.append(
                _issue("header_brand_mismatch", str(headers_path), f"X-Built-By header does not match brand_anchor {brand_anchor!r}.")
            )

    # ---- Sitemap
    sitemap_path = site / "sitemap.xml"
    sitemap_urls: list[dict[str, str]] = []
    if not sitemap_path.exists():
        issues.append(_issue("missing_file", str(sitemap_path), "sitemap.xml is missing."))
    else:
        try:
            root = ET.fromstring(sitemap_path.read_text(encoding="utf-8"))
        except ET.ParseError as exc:
            issues.append(_issue("sitemap_invalid", str(sitemap_path), f"sitemap.xml is not valid XML: {exc}"))
            root = None
        if root is not None:
            if root.tag != "{http://www.sitemaps.org/schemas/sitemap/0.9}urlset":
                issues.append(_issue("sitemap_invalid", str(sitemap_path), "sitemap.xml root must be a urlset in the sitemap namespace."))
            seen_locs: set[str] = set()
            origin = ""
            for index, url_node in enumerate(root.findall("s:url", SITEMAP_NS)):
                loc_node = url_node.find("s:loc", SITEMAP_NS)
                lastmod_node = url_node.find("s:lastmod", SITEMAP_NS)
                loc = (loc_node.text or "").strip() if loc_node is not None else ""
                lastmod = (lastmod_node.text or "").strip() if lastmod_node is not None else ""
                where = f"sitemap.xml:url[{index}]"
                if not loc:
                    issues.append(_issue("sitemap_invalid", where, "Sitemap entry has no <loc>."))
                    continue
                if not lastmod:
                    issues.append(_issue("sitemap_missing_lastmod", where, f"Sitemap entry {loc} has no <lastmod>."))
                elif not re.fullmatch(r"\d{4}-\d{2}-\d{2}", lastmod):
                    issues.append(_issue("sitemap_invalid_lastmod", where, f"Sitemap <lastmod> must be YYYY-MM-DD, got {lastmod!r}."))
                parsed = urlparse(loc)
                if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                    issues.append(_issue("sitemap_invalid", where, f"Sitemap <loc> is not a full URL: {loc!r}."))
                    continue
                if parsed.query or parsed.fragment:
                    issues.append(_issue("sitemap_url_not_clean", where, f"Sitemap <loc> must not carry query strings or fragments: {loc}"))
                if not origin:
                    origin = f"{parsed.scheme}://{parsed.netloc}"
                elif f"{parsed.scheme}://{parsed.netloc}" != origin:
                    issues.append(_issue("sitemap_invalid", where, f"Sitemap <loc> is on a different host than the homepage: {loc}"))
                if loc.lower() in seen_locs:
                    issues.append(_issue("sitemap_duplicate", where, f"Duplicate sitemap URL: {loc}"))
                seen_locs.add(loc.lower())
                path = parsed.path.strip("/")
                if path:
                    segments = path.split("/")
                    leaf = segments[-1]
                    if leaf.endswith(".html"):
                        leaf = leaf[:-5]
                    words = [word for word in re.split(r"[-_]+", leaf) if word]
                    if len(words) > 6 or len(leaf) > 60:
                        issues.append(
                            _issue("sitemap_slug_stuffed", where, f"Sitemap slug looks stuffed ({len(words)} words): {leaf!r}")
                        )
                    candidate = site / path
                    if not candidate.exists():
                        issues.append(_issue("sitemap_dead_url", where, f"Sitemap URL has no local file: {path}"))
                sitemap_urls.append({"loc": loc, "lastmod": lastmod})
            if not sitemap_urls:
                issues.append(_issue("sitemap_invalid", str(sitemap_path), "sitemap.xml has no <url> entries."))
            elif not any(urlparse(entry["loc"]).path in {"", "/"} for entry in sitemap_urls):
                issues.append(_issue("sitemap_invalid", str(sitemap_path), "sitemap.xml does not include the homepage."))

    # ---- Alt text + UTM across every HTML file
    html_files = [index_path] + sorted(site.glob("blog/*.html"))
    alt_total = 0
    utm_summary: dict[str, Any] = {"external_links": 0, "tagged_links": 0, "utm_sources": []}
    all_sources: set[str] = set()
    for html_file in html_files:
        text = index_html if html_file == index_path else html_file.read_text(encoding="utf-8", errors="replace")
        relative = html_file.relative_to(site).as_posix()
        alt_total += _check_alt_texts(text, brand_anchor, relative, issues)
        utm_result = _check_utm_links(text, relative, issues)
        utm_summary["external_links"] += utm_result["external_links"]
        utm_summary["tagged_links"] += utm_result["tagged_links"]
        all_sources.update(utm_result["utm_sources"])
        if html_file != index_path:
            blocks, errors = _parse_json_ld(text)
            for error in errors:
                issues.append(_issue("json_ld_invalid", relative, f"JSON-LD block is not valid JSON: {error}"))
    utm_summary["utm_sources"] = sorted(all_sources)
    if all_sources and len(all_sources) > 1:
        issues.append(_issue("utm_source_inconsistent", str(site), f"Site pages use more than one utm_source: {sorted(all_sources)}"))
    if utm_summary["external_links"] == 0:
        issues.append(_issue("cta_links_missing", str(index_path), "No external UTM-tagged CTA links found."))

    blog_files = sorted(site.glob("blog/*.html"))
    return {
        "ok": not issues,
        "site_dir": str(site),
        "brand_anchor": brand_anchor,
        "summary": {
            "sitemap_urls": len(sitemap_urls),
            "blog_posts": len(blog_files),
            "images_checked": alt_total,
            "external_links": utm_summary["external_links"],
            "tagged_links": utm_summary["tagged_links"],
            "utm_sources": utm_summary["utm_sources"],
            "creator_name": creator_name,
            "creator_same_as": same_as,
        },
        "issues": issues,
    }


def audit_sites_dir(sites_dir: str | Path, expected_brand: str = "") -> dict[str, Any]:
    base = Path(sites_dir)
    if not base.is_dir():
        return {"ok": False, "sites_dir": str(base), "count": 0, "sites": [], "issues": [_issue("missing_sites_dir", str(base), "Sites folder does not exist.")]}
    site_dirs = sorted({path.parent for path in base.glob("*/index.html")})
    if not site_dirs:
        return {"ok": False, "sites_dir": str(base), "count": 0, "sites": [], "issues": [_issue("no_sites_found", str(base), "No site bundles with index.html found.")]}
    results = [audit_site(site, expected_brand) for site in site_dirs]
    issues = [
        _issue(item["code"], item["where"], item["message"], scope=result["site_dir"])
        for result in results
        for item in result["issues"]
    ]
    return {
        "ok": all(result["ok"] for result in results),
        "sites_dir": str(base),
        "count": len(results),
        "sites": results,
        "issues": issues,
    }


# ---------------------------------------------------------------------------
# CLI


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Audit campaign CTA parity, sitemap, JSON-LD creator, alt text, and UTM links.")
    parser.add_argument("--dir", default=DEFAULT_CAMPAIGN_DIR, help="Campaign artifact folder (default: examples/auto-dj-week-1).")
    parser.add_argument("--queue", default=DEFAULT_QUEUE, help="Queue JSON mirror (default: examples/auto-dj-week-1/queue.json). Pass queue.json to audit a live queue.")
    parser.add_argument("--brand-anchor", default="", help="Expected brand anchor for spawned sites. Default: read from JSON-LD creator.")
    parser.add_argument("--sites-dir", default="", help="Folder of spawned micro-tool sites to audit.")
    parser.add_argument("--skip-campaign", action="store_true", help="Skip the campaign artifact audit.")
    parser.add_argument("--skip-sites", action="store_true", help="Skip the spawned site audit.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result: dict[str, Any] = {"ok": True, "issues": []}

    if not args.skip_campaign:
        campaign_dir = Path(args.dir).expanduser()
        if not campaign_dir.is_absolute():
            campaign_dir = ROOT / campaign_dir
        queue_path = Path(args.queue).expanduser()
        if not queue_path.is_absolute():
            queue_path = ROOT / queue_path
        if not campaign_dir.is_dir():
            print(json.dumps({"ok": False, "error": {"code": "invalid_input", "message": f"Campaign folder not found: {campaign_dir}"}}, indent=2))
            return 2
        campaign_result = audit_campaign(campaign_dir, queue_path)
        result["campaign"] = campaign_result
        result["issues"].extend(campaign_result["issues"])

    sites_dir_value = args.sites_dir
    if not args.skip_sites and not sites_dir_value:
        default_sites = ROOT / "spawned_sites"
        if default_sites.is_dir():
            sites_dir_value = str(default_sites)
    if sites_dir_value and not args.skip_sites:
        sites_path = Path(sites_dir_value).expanduser()
        if not sites_path.is_absolute():
            sites_path = ROOT / sites_path
        if not sites_path.is_dir():
            print(json.dumps({"ok": False, "error": {"code": "invalid_input", "message": f"Sites folder not found: {sites_path}"}}, indent=2))
            return 2
        sites_result = audit_sites_dir(sites_path, expected_brand=args.brand_anchor)
        result["sites"] = sites_result
        result["sites_issues"] = sites_result["issues"]

    if "campaign" not in result and "sites" not in result:
        print(json.dumps({"ok": False, "error": {"code": "invalid_input", "message": "Nothing to audit. Pass --dir or --sites-dir."}}, indent=2))
        return 2

    campaign_ok = result.get("campaign", {}).get("ok", True)
    sites_ok = result.get("sites", {}).get("ok", True)
    result["ok"] = bool(campaign_ok and sites_ok and not result["issues"])
    if "sites" in result and not sites_ok:
        # Site issues are already mirrored into the top-level issues list for a single verdict.
        for item in result["sites"]["issues"]:
            if item not in result["issues"]:
                result["issues"].append(item)
    result["issue_count"] = len(result["issues"])
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
