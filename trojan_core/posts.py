"""Platform-native post drafting with hard enforcement of 2026 platform rules."""

from __future__ import annotations

import re
from typing import Any

from .config import ig_min_followers
from .strategy import (
    ANGLE_LABELS,
    StrategyError,
    _brand_name,
    _clean_audience,
    _clean_offer,
    _trim_chars,
    cta_for,
    normalize_goal,
    normalize_platform,
    platform_rules,
)

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "in", "into", "is", "it", "its",
    "of", "on", "or", "that", "the", "their", "this", "to", "with", "your", "you", "our", "we", "us",
    "app", "tool", "platform", "software", "service", "that", "which", "who", "what", "when", "how",
    "new", "best", "more", "most", "can", "will", "get", "gets", "help", "helps", "make", "makes",
    "without", "than", "then", "also", "just", "one", "all", "about", "via", "using", "use",
}

ANGLE_EMOTIONS = {
    "before_after": "Proof + disbelief",
    "contrarian": "Controversy + curiosity",
    "pov": "Relatability + relief",
    "demo": "Curiosity + payoff",
    "receipt": "Proof + social validation",
    "confession": "Relatability + curiosity",
    "search_answer": "Curiosity + relief",
    "cost_of_inaction": "Loss aversion + curiosity",
    "how_to": "Relief + competence",
    "mistake": "Relatability + curiosity",
}


# ---------------------------------------------------------------------------
# Keyword and hashtag normalization


def extract_keywords(text: str, limit: int = 6) -> list[str]:
    words = re.findall(r"[A-Za-z][A-Za-z0-9'-]+", text or "")
    result: list[str] = []
    seen: set[str] = set()
    for word in words:
        cleaned = word.strip("'-").lower()
        if len(cleaned) < 3 or cleaned in STOPWORDS or cleaned.isdigit():
            continue
        if cleaned in seen:
            continue
        seen.add(cleaned)
        result.append(cleaned)
        if len(result) >= limit:
            break
    return result


def _hashtag_token(value: str) -> str | None:
    parts = re.findall(r"[A-Za-z0-9]+", str(value))
    if not parts:
        return None
    token = "".join(part if part.isupper() else part[:1].upper() + part[1:] for part in parts)
    if not token or token.isdigit():
        return None
    return "#" + token


def normalize_hashtags(values: list[str] | None, limit: int) -> tuple[list[str], list[str]]:
    """Return (used, dropped). Enforces the platform maximum and removes duplicates."""
    tags: list[str] = []
    dropped: list[str] = []
    seen: set[str] = set()
    for value in values or []:
        token = _hashtag_token(value)
        if not token:
            continue
        key = token.lower()
        if key in seen:
            continue
        seen.add(key)
        if len(tags) < limit:
            tags.append(token)
        else:
            dropped.append(token)
    # If every value was dropped because the limit is zero, report normalized forms when possible.
    if limit == 0 and not dropped:
        dropped = [token for token in (_hashtag_token(v) for v in (values or [])) if token]
    return tags, dropped


# ---------------------------------------------------------------------------
# Instagram Trial Reel resolution


def resolve_trial_mode(
    trial_graduation: str | None,
    followers_count: int | None = None,
    min_followers: int | None = None,
) -> dict[str, Any]:
    """Decide between a Trial Reel and a regular Reel.

    Below the follower floor the draft is a regular Reel and trial_params must
    not be sent. The threshold defaults to IG_TRIAL_MIN_FOLLOWERS (1000).
    """
    floor = ig_min_followers() if min_followers is None else int(min_followers)
    raw = re.sub(r"\s+", "_", (trial_graduation or "").strip().replace("-", "_")).upper()
    if raw in {"", "NONE", "OFF", "FALSE", "NO"}:
        return {
            "trial_requested": False,
            "requested_graduation": "",
            "use_trial": False,
            "trial_params": None,
            "fallback_to_regular_reel": False,
            "reason": "Trial mode was not requested. Use a regular Reel.",
            "followers_count": followers_count,
            "min_followers_required": floor,
            "unknown_followers": False,
        }
    if raw not in {"MANUAL", "SS_PERFORMANCE"}:
        raise StrategyError(
            "invalid_trial_graduation",
            "trial_graduation must be MANUAL, SS_PERFORMANCE, or blank.",
            {"trial_graduation": trial_graduation},
        )
    if followers_count is not None:
        if isinstance(followers_count, bool):
            raise StrategyError("invalid_followers", "followers_count must be a whole number.")
        try:
            followers = int(followers_count)
        except (TypeError, ValueError) as exc:
            raise StrategyError("invalid_followers", "followers_count must be a whole number.") from exc
        if followers < 0:
            raise StrategyError("invalid_followers", "followers_count cannot be negative.")
        if followers < floor:
            return {
                "trial_requested": True,
                "requested_graduation": raw,
                "use_trial": False,
                "trial_params": None,
                "fallback_to_regular_reel": True,
                "reason": (
                    f"Account has {followers} followers, below the {floor}-follower trial floor. "
                    "Fallback: publish a regular Reel and do not send trial_params."
                ),
                "followers_count": followers,
                "min_followers_required": floor,
                "unknown_followers": False,
            }
        return {
            "trial_requested": True,
            "requested_graduation": raw,
            "use_trial": True,
            "trial_params": {"graduation_strategy": raw},
            "fallback_to_regular_reel": False,
            "reason": f"Account has {followers} followers (floor {floor}). Use trial_params.graduation_strategy={raw}.",
            "followers_count": followers,
            "min_followers_required": floor,
            "unknown_followers": False,
        }

    return {
        "trial_requested": True,
        "requested_graduation": raw,
        "use_trial": True,
        "trial_params": {"graduation_strategy": raw},
        "fallback_to_regular_reel": False,
        "reason": (
            f"Followers count was not supplied. The publisher checks it before creating the container and "
            f"falls back to a regular Reel below {floor} followers."
        ),
        "followers_count": None,
        "min_followers_required": floor,
        "unknown_followers": True,
    }


# ---------------------------------------------------------------------------
# Shared pieces


def _first_2s_hook(platform: str, hook: str) -> dict[str, str]:
    visuals = {
        "instagram": "First frame is motion, not a logo. The payoff visual lands at 0.0s and the bold overlay text matches the spoken line word for word.",
        "tiktok": "Native 9:16. Hard cut at 0.0s with large on-screen hook text in the upper-middle safe zone; the voice starts on the same beat.",
        "youtube_shorts": "Native 9:16. Start on the payoff visual with the hook text on screen. No channel intro, no title card.",
        "x": "Post 1 only. It must make sense alone and earn the tap into post 2. No link in post 1.",
        "blog": "Title plus the first ten words. The primary keyword and the promise both appear above the fold.",
        "landing_page": "Hero headline plus subheadline above the fold. One promise, one audience, one obvious next step.",
    }
    return {"visual": visuals[platform], "overlay": hook, "spoken": hook}


def _retention_loop(platform: str) -> list[dict[str, str]]:
    if platform == "instagram":
        return [
            {"t": "0-2s", "beat": "Payoff frame, hook overlay, spoken hook. No logo intro."},
            {"t": "2-5s", "beat": "Proof or the 'old way' in fast cuts. Every cut adds new information."},
            {"t": "5-9s", "beat": "Product in action with keyword captions. Keep the payoff visible."},
            {"t": "9-12s", "beat": "Result, short CTA overlay, then loop back to the first payoff frame."},
        ]
    if platform == "tiktok":
        return [
            {"t": "0-2s", "beat": "Native vertical hook text plus spoken hook. Motion starts at frame zero."},
            {"t": "2-5s", "beat": "Escalate: show the problem or the proof, then hard cut."},
            {"t": "5-9s", "beat": "Show the product doing the job. Punch-in zooms, captions on every beat."},
            {"t": "9-12s", "beat": "Payoff, loop frame that matches frame one, one specific comment question."},
        ]
    if platform == "youtube_shorts":
        return [
            {"t": "0-2s", "beat": "Payoff visual plus on-screen hook text. No intro."},
            {"t": "2-5s", "beat": "Name the problem and who it is for in one sentence."},
            {"t": "5-9s", "beat": "Product proof with keyword captions; keep the pacing faster than a normal tutorial."},
            {"t": "9-12s", "beat": "Result, one CTA, loop or specific comment question."},
        ]
    if platform == "x":
        return [
            {"t": "Post 1", "beat": "Standalone hook, no link, no hashtag stuffing. Earn the tap into post 2."},
            {"t": "Posts 2-3", "beat": "Name the old way and the cost. Keep one idea per post."},
            {"t": "Posts 4-5", "beat": "Show the mechanism or the steps. Use a list only when it adds clarity."},
            {"t": "Last post", "beat": "Recap in one line. One low-friction CTA. Link goes last, never in post 1."},
        ]
    if platform == "blog":
        return [
            {"t": "First 10 words", "beat": "Hook plus primary keyword in the title or first line."},
            {"t": "First 120 words", "beat": "Answer the search question before the first subheading. No throat-clearing."},
            {"t": "Middle", "beat": "H2 sections with examples, a comparison, and visual proof. Scannable subheads."},
            {"t": "Close", "beat": "Checklist, FAQ, and one low-friction CTA that matches the search intent."},
        ]
    return [
        {"t": "Above the fold", "beat": "Hook headline, specific subheadline, primary CTA, one proof cue."},
        {"t": "Problem section", "beat": "Name the pain in the visitor's words, then show the before/after."},
        {"t": "How it works", "beat": "Three steps. Each step says what the visitor does, not what the software has."},
        {"t": "Close", "beat": "Handle objections, repeat the primary CTA once, and remove competing actions."},
    ]


def _overlay_cta(goal: str, platform: str) -> str:
    mapping = {
        "reach": "Follow for part 2",
        "retention": "Watch to the end",
        "shares": "Send this to one person",
        "clicks": "Full breakdown — link in bio",
        "conversions": "Start free today",
    }
    text = mapping[goal]
    if platform == "youtube_shorts" and goal == "clicks":
        text = "Full breakdown — link in description"
    return text


def _slugify(text: str, max_chars: int = 72) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    if len(slug) > max_chars:
        slug = slug[:max_chars].rsplit("-", 1)[0].strip("-")
    return slug or "article"


def _title_case(text: str) -> str:
    return " ".join(word[:1].upper() + word[1:] for word in (text or "").split())


def _seo_line(brand: str, keywords: list[str], audience_clean: str, audience_given: bool) -> str:
    if keywords:
        phrase = " and ".join(keywords[:2])
        audience_part = f" for {audience_clean}" if audience_given else ""
        return f"A practical breakdown of {phrase}{audience_part}, using {brand} as the example."
    return f"A practical breakdown of how {brand} works in practice."


X_ANGLE_PHRASES = {
    "before_after": "before/after proof",
    "contrarian": "contrarian take",
    "pov": "POV",
    "demo": "one-job demo",
    "receipt": "raw receipt",
    "confession": "founder story",
}


def _x_thread(
    *,
    hook: str,
    brand: str,
    keywords: list[str],
    audience_clean: str,
    audience_given: bool,
    video_angle: str,
    cta: str,
) -> list[str]:
    kw = keywords[0] if keywords else "the busywork"
    angle_phrase = X_ANGLE_PHRASES.get(video_angle, ANGLE_LABELS.get(video_angle, "breakdown").lower())
    audience = audience_clean if audience_given else "most people"

    posts = [
        hook,
        f"The old way: more manual work around {kw}. It feels productive, but it hides the real cost: slower results and no proof that any of it works.",
        f"The shift: {brand} turns {kw} into one repeatable process. Same input, same flow, inspectable output.",
        f"The {angle_phrase} in three checks:\n1. The raw input\n2. The product doing the work\n3. An output you can verify yourself",
        f"Proof check: skip any highlight reel that hides the before state. Ask for the raw run and the after result. That is the standard {audience} should accept.",
        cta,
    ]
    return [_trim_chars(post, 280) for post in posts]


# ---------------------------------------------------------------------------
# Platform drafts


def _draft_instagram(
    *,
    hook: str,
    brand: str,
    product: str,
    goal: str,
    audience_clean: str,
    audience_given: bool,
    offer: str,
    cta: str,
    overlay_cta: str,
    keywords: list[str],
    seo_line: str,
    tags: list[str],
    trial_graduation: str,
    followers_count: int | None,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], list[str]]:
    rules = platform_rules("instagram")
    limit = int(rules["max_hashtags"])
    trial = resolve_trial_mode(trial_graduation, followers_count)
    caption = f"{hook}\n\n{seo_line}\n\n{cta}"
    if tags:
        caption += "\n\n" + " ".join(tags)
    if len(caption) > int(rules["caption_max_chars"]):
        raise StrategyError(
            "caption_too_long",
            f"Instagram caption is {len(caption)} characters; the limit is {rules['caption_max_chars']}. Shorten the hook or CTA.",
        )
    notes = [
        f"Hashtag guard: {len(tags)} of max {limit} used.",
        "Keywords appear naturally in the caption body; hashtags are only topic labels.",
    ]
    if trial["trial_requested"]:
        notes.append(trial["reason"])
    if trial["use_trial"]:
        notes.append(f"Send trial_params={trial['trial_params']} on the REELS container.")
    else:
        notes.append("Do not send trial_params. Create a normal REELS container.")
    format_label = "Trial Reel" if trial["use_trial"] else ("Reel (fallback from Trial)" if trial["fallback_to_regular_reel"] else "Reel")

    draft = {
        "format": format_label,
        "caption": caption,
        "caption_length": len(caption),
        "hashtags": tags,
        "hashtag_count": len(tags),
        "keywords_in_caption": [kw for kw in keywords if kw.lower() in caption.lower()],
        "on_screen_text": [hook, overlay_cta],
        "trial": trial,
        "publishing": {
            "media_type": "REELS",
            "video_url_required": True,
            "trial_params": trial["trial_params"],
            "trial_params_field": "trial_params",
            "endpoint_flow": "POST /{IG_USER_ID}/media -> poll status -> POST /{IG_USER_ID}/media_publish",
        },
    }
    queue_fields = {
        "title": "",
        "caption": caption,
        "hashtags": tags,
        "cta": cta,
        "keywords": keywords,
        "trial_graduation": trial["requested_graduation"] if trial["trial_requested"] else "",
        "trial_fallback": bool(trial["trial_requested"]),
        "thread": [],
        "metadata": {
            "first_2s_hook": _first_2s_hook("instagram", hook),
            "trial_mode_at_draft": "trial" if trial["use_trial"] else ("fallback" if trial["fallback_to_regular_reel"] else "regular"),
            "followers_count_at_draft": followers_count,
        },
    }
    return draft, queue_fields, trial, notes


def _draft_tiktok(
    *,
    hook: str,
    goal: str,
    cta: str,
    overlay_cta: str,
    keywords: list[str],
    seo_line: str,
    tags: list[str],
) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    caption = f"{seo_line} {cta}"
    if tags:
        caption += "\n\n" + " ".join(tags)
    if len(caption) > 2200:
        raise StrategyError("caption_too_long", f"TikTok caption is {len(caption)} characters; keep it under 2200.")
    draft = {
        "format": "TikTok video",
        "caption": caption,
        "caption_length": len(caption),
        "hashtags": tags,
        "hashtag_count": len(tags),
        "on_screen_text": [hook, overlay_cta],
        "ending": {
            "type": "loop + comment prompt",
            "loop": "Make the last frame match the first frame so the replay feels intentional.",
            "comment_prompt": "Which part would save you the most time first: the setup, the run, or the result?",
        },
        "aspect_ratio": "9:16",
    }
    queue_fields = {
        "title": hook,
        "caption": caption,
        "hashtags": tags,
        "cta": cta,
        "keywords": keywords,
        "thread": [],
        "metadata": {
            "first_2s_hook": _first_2s_hook("tiktok", hook),
            "on_screen_text": [hook, overlay_cta],
            "comment_prompt": draft["ending"]["comment_prompt"],
        },
    }
    notes = [f"Hashtag guard: {len(tags)} of max 5 used.", "Hook text must be visible from frame one; captions on every spoken beat."]
    return draft, queue_fields, notes


def _draft_youtube(
    *,
    hook: str,
    goal: str,
    cta: str,
    overlay_cta: str,
    keywords: list[str],
    seo_line: str,
    tags: list[str],
    link: str,
) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    title = _trim_chars(hook, 100)
    description_parts = [seo_line, "", cta]
    if link:
        description_parts.append(link)
    if tags:
        description_parts.extend(["", " ".join(tags)])
    description = "\n".join(description_parts)
    if len(description) > 5000:
        raise StrategyError("description_too_long", "YouTube Shorts description is over 5000 characters.")
    draft = {
        "format": "YouTube Short",
        "title": title,
        "title_length": len(title),
        "description": description,
        "description_length": len(description),
        "hashtags": tags,
        "hashtag_count": len(tags),
        "on_screen_text": [hook, overlay_cta],
        "ending": {
            "type": "loop + comment prompt",
            "loop": "End on the same visual as frame one so the Short loops cleanly.",
            "comment_prompt": "Which step should get a full breakdown next?",
        },
        "aspect_ratio": "9:16",
    }
    queue_fields = {
        "title": title,
        "caption": description,
        "hashtags": tags,
        "cta": cta,
        "keywords": keywords,
        "thread": [],
        "metadata": {
            "first_2s_hook": _first_2s_hook("youtube_shorts", hook),
            "on_screen_text": [hook, overlay_cta],
            "link": link,
        },
    }
    notes = [f"Hashtag guard: {len(tags)} of max 3 used.", "Title carries the hook and fits within 100 characters."]
    return draft, queue_fields, notes


def _draft_x(
    *,
    hook: str,
    brand: str,
    goal: str,
    audience_clean: str,
    audience_given: bool,
    cta: str,
    keywords: list[str],
    tags: list[str],
    link: str,
    video_angle: str,
) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    posts = _x_thread(
        hook=hook,
        brand=brand,
        keywords=keywords,
        audience_clean=audience_clean,
        audience_given=audience_given,
        video_angle=video_angle,
        cta=cta,
    )
    dropped: list[str] = []
    if tags:
        suffix = " " + " ".join(tags)
        if len(posts[-1]) + len(suffix) <= 280:
            posts[-1] = posts[-1] + suffix
        else:
            dropped.extend(tags)
            tags = []
    if link:
        link_post = _trim_chars(link, 280)
        if link_post not in posts:
            posts.append(link_post)
    notes = [
        "Every post is capped at 280 characters.",
        "Post 1 has no link and no hashtag stuffing.",
    ]
    if dropped:
        notes.append(f"Hashtags did not fit in the 280-character limit and were dropped: {' '.join(dropped)}.")
    draft = {
        "format": "X thread",
        "thread": posts,
        "thread_length": len(posts),
        "character_counts": [len(post) for post in posts],
        "hashtags": tags,
        "hashtag_count": len(tags),
        "first_post": posts[0],
        "media_note": "Attach the 9:16 clip to post 1 if you have video. Keep the link out of post 1.",
    }
    queue_fields = {
        "title": "",
        "caption": _trim_chars(hook, 280),
        "hashtags": tags,
        "cta": cta,
        "keywords": keywords,
        "thread": posts,
        "metadata": {
            "first_2s_hook": _first_2s_hook("x", hook),
            "hashtags_dropped": dropped,
            "link": link,
        },
    }
    return draft, queue_fields, notes


def _draft_blog(
    *,
    hook: str,
    brand: str,
    product: str,
    audience_clean: str,
    audience_given: bool,
    offer: str,
    cta: str,
    keywords: list[str],
    link: str,
    video_angle: str,
) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    primary = keywords[0] if keywords else brand.lower()
    secondary = keywords[1:4]
    angle_label = ANGLE_LABELS.get(video_angle, "Breakdown")
    audience_text = audience_clean if audience_given else "teams that want less busywork"
    primary_title = _title_case(primary)
    title_seed = hook if primary.lower() in hook.lower() else f"{primary_title}: {hook}"
    title = _trim_chars(title_seed, 60)
    h1 = hook
    meta_description = _trim_chars(
        f"{hook} A practical, hype-free breakdown for {audience_text} using {brand}.",
        155,
    )
    slug = _slugify(f"{primary}-{video_angle.replace('_', '-')}-{brand}")

    kw_phrase = " and ".join(keywords[:2]) if len(keywords) >= 2 else primary
    offer_line = f" Offer to highlight: {_clean_offer(offer)}." if _clean_offer(offer) else ""
    cta_link = f"\n\n[{cta}]({link})" if link else f"\n\n{cta}"
    how_to_title = f"The {angle_label.lower()} fix: how {brand} works"

    body = f"""# {h1}

{audience_text.capitalize() if audience_text else 'Teams'} do not need another list of tips about {kw_phrase}. They need a repeatable way to get the result without adding more busywork. This guide shows where {brand} fits, what changes, and how to start.

## Why {primary} feels harder than it should

The old way is seductive because it looks like effort: more tabs, more manual steps, more checking. Effort is not the same as progress. When {primary} depends on memory and willpower, every busy week knocks it off course.

The cost is not only time. It is the second attempt, the lost context, and the nagging feeling that the result is not reliable yet.

## {how_to_title}

{brand} replaces the manual loop with one clear flow: start with the real input, let the product do the repetitive work, and check the output before it goes out.{offer_line}

That is the difference between working harder on {primary} and building a system that holds when the week gets loud.

> **Proof to add before publishing:** replace this note with a real customer example, a raw screen capture, or a measured before/after. Never invent a number.

## Before and after: what actually changes

| Stage | Old way | With {brand} |
| --- | --- | --- |
| Before | The work lives in someone's head and a pile of tabs. | One clear starting point. |
| During | Manual steps, copied links, repeated checks. | One flow that does the repetitive part. |
| After | The result is hard to inspect or repeat. | An output you can check and repeat. |

## Who this is for

- {audience_text}
- People who already know {primary} matters and are tired of doing it manually
- Teams that want proof before they add another tool

## FAQ

### What is {primary}?

It is the job behind the search you just typed. The useful answer is the smallest repeatable process that produces a result you can inspect.

### How is {brand} different?

{brand} focuses on removing the manual loop around {primary}, not on adding another dashboard. Start with one workflow, check the result, then expand.

### How do I start?

{cta}{f' Use this link: {link}' if link else ''} Start with one real example, then compare the output with your current process.
"""
    body = body.strip() + cta_link + "\n"
    word_count = len(re.findall(r"\b\w+\b", body))
    outline = [line[3:].strip() for line in body.splitlines() if line.startswith("## ")]

    draft = {
        "format": "SEO blog post",
        "title": title,
        "title_length": len(title),
        "h1": h1,
        "slug": slug,
        "meta_description": meta_description,
        "meta_description_length": len(meta_description),
        "primary_keyword": primary,
        "secondary_keywords": secondary,
        "search_intent": "commercial_investigation" if video_angle in {"before_after", "contrarian", "receipt"} else "informational",
        "outline": outline,
        "body_markdown": body,
        "word_count": word_count,
        "reading_time_minutes": max(1, round(word_count / 220)),
        "seo": {
            "title": title,
            "title_length": len(title),
            "meta_description": meta_description,
            "meta_description_length": len(meta_description),
            "slug": slug,
            "primary_keyword": primary,
            "secondary_keywords": secondary,
            "schema_types": ["Article", "FAQPage"],
            "internal_link_ideas": [
                f"Link to the {brand} signup or pricing page with anchor text about {primary}.",
                "Link to one related how-to article from the FAQ.",
            ],
            "keyword_placement": ["title", "H1", "meta description", "first 100 words", "one H2", "FAQ"],
        },
    }
    queue_fields = {
        "title": title,
        "caption": meta_description,
        "hashtags": [],
        "cta": cta,
        "keywords": keywords,
        "thread": [],
        "metadata": {
            "blog": draft,
            "first_2s_hook": _first_2s_hook("blog", hook),
            "link": link,
        },
    }
    notes = [
        "SEO scaffold: title <= 60 chars, meta description <= 155 chars, keyword in title, H1, meta, and first 100 words.",
        "Replace the proof note with a real example or measurement before publishing. Expand to a substantive article for competitive queries.",
        "Hashtags are not used on the blog; tags belong in the article metadata, not the body.",
    ]
    return draft, queue_fields, notes


def _draft_landing_page(
    *,
    hook: str,
    brand: str,
    audience_clean: str,
    audience_given: bool,
    offer: str,
    cta: str,
    keywords: list[str],
    seo_line: str,
) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    primary = keywords[0] if keywords else brand.lower()
    audience_text = audience_clean if audience_given else "teams that want less busywork"
    cleaned_offer = _clean_offer(offer)
    seo_title = _trim_chars(f"{_title_case(primary)} with {brand}", 60)
    meta_description = _trim_chars(f"{hook} {seo_line}", 155)
    draft = {
        "format": "Landing page",
        "hero": {
            "eyebrow": f"For {audience_text}" if audience_given else "Less busywork. More finished work.",
            "headline": hook,
            "subheadline": f"{seo_line}" + (f" {cleaned_offer}." if cleaned_offer else ""),
            "primary_cta": cta,
            "secondary_cta": "See how it works",
        },
        "proof_points": [
            f"Built around {primary}, not around a feature checklist.",
            "One flow from raw input to an output you can inspect.",
            (f"Offer: {cleaned_offer}." if cleaned_offer else "Start with one real workflow before you expand."),
        ],
        "problem": {
            "title": "The old way works until it doesn't",
            "body": f"Manual work around {primary} looks productive, but it hides the real cost: slower results, lost context, and no proof that the process holds.",
        },
        "how_it_works": [
            {"step": 1, "title": "Bring the real input", "copy": "Start with the task or file you already have. No cleanup ritual."},
            {"step": 2, "title": f"Let {brand} do the repetitive part", "copy": "One flow handles the manual loop so you can stay on the work that needs judgment."},
            {"step": 3, "title": "Check the output", "copy": "Inspect the result before it goes out. Repeat the flow when it passes."},
        ],
        "objections": [
            {"objection": "Will this take weeks to set up?", "answer": "Start with one workflow and one real example. Expand only after the first result holds."},
            {"objection": "Is this another dashboard to check?", "answer": f"No. {brand} is meant to remove steps, not add a new place to babysit."},
            {"objection": "What if the output is wrong?", "answer": "You inspect the result before it goes out. The flow is built to be checked, not trusted blindly."},
        ],
        "final_cta": {"headline": "Ready to drop the busywork?", "cta": cta},
        "seo": {
            "title": seo_title,
            "title_length": len(seo_title),
            "meta_description": meta_description,
            "meta_description_length": len(meta_description),
            "primary_keyword": primary,
            "schema_types": ["WebPage", "FAQPage"],
        },
        "faq": [
            {"q": f"Who is {brand} for?", "a": f"{audience_text.capitalize()} who want the result around {primary} without the manual loop."},
            {"q": "How do I start?", "a": cta},
        ],
    }
    queue_fields = {
        "title": seo_title,
        "caption": hook,
        "hashtags": [],
        "cta": cta,
        "keywords": keywords,
        "thread": [],
        "metadata": {"landing_page": draft, "link": ""},
    }
    notes = [
        "One page, one conversion goal. Remove every competing CTA.",
        "Replace generic claims with real proof (numbers, screenshots, testimonials) before launch.",
    ]
    return draft, queue_fields, notes


# ---------------------------------------------------------------------------
# Public API


def draft_posts(
    *,
    product: str,
    platform: str,
    hook: str,
    video_angle: str = "",
    cta: str = "",
    goal: str = "reach",
    keywords: list[str] | None = None,
    hashtags: list[str] | None = None,
    link: str = "",
    audience: str = "",
    offer: str = "",
    trial_graduation: str = "MANUAL",
    followers_count: int | None = None,
    variant: int = 1,
) -> dict[str, Any]:
    """Draft one native post for the chosen platform and hook."""
    platform_norm = normalize_platform(platform)
    goal_norm = normalize_goal(goal or "reach")
    product_text = re.sub(r"\s+", " ", (product or "").strip())
    hook_text = re.sub(r"\s+", " ", (hook or "").strip())
    if not product_text:
        raise StrategyError("invalid_input", "product is required.")
    if not hook_text:
        raise StrategyError("invalid_input", "hook is required. Use an approved angle hook or an override hook.")

    angle_id = (video_angle or "").strip().lower().replace("-", "_").replace(" ", "_") or "custom"
    angle_label = ANGLE_LABELS.get(angle_id, angle_id.replace("_", " ").title())
    rules = platform_rules(platform_norm)
    brand = _brand_name(product_text)
    audience_clean = _clean_audience(audience)
    audience_given = bool(re.sub(r"^(?:for|to)\s+", "", (audience or "").strip(), flags=re.I).strip())
    offer_clean = _clean_offer(offer)

    kw_clean = [re.sub(r"\s+", " ", str(k)).strip() for k in (keywords or []) if str(k).strip()]
    if not kw_clean:
        kw_clean = extract_keywords(product_text, 6)
        if len(kw_clean) < 2 and audience_given:
            for extra in extract_keywords(audience_clean, 4):
                if extra not in kw_clean:
                    kw_clean.append(extra)
        kw_clean = kw_clean[:6]

    limit = int(rules["max_hashtags"])
    if hashtags is not None:
        tags, dropped = normalize_hashtags(hashtags, limit)
    else:
        auto_limit = 0 if platform_norm in {"x", "blog", "landing_page"} else limit
        tags, dropped = ([], []) if auto_limit == 0 else normalize_hashtags(kw_clean, auto_limit)

    custom_cta = bool(re.sub(r"\s+", " ", (cta or "").strip()))
    cta_final = re.sub(r"\s+", " ", (cta or "").strip()) or cta_for(goal_norm, platform_norm, offer_clean)
    overlay_cta = cta_final if custom_cta else _overlay_cta(goal_norm, platform_norm)
    seo_line = _seo_line(brand, kw_clean, audience_clean, audience_given)
    first_2s = _first_2s_hook(platform_norm, hook_text)
    retention = _retention_loop(platform_norm)
    link_clean = (link or "").strip()

    trial: dict[str, Any] | None = None
    if platform_norm == "instagram":
        draft, queue_fields, trial, notes = _draft_instagram(
            hook=hook_text,
            brand=brand,
            product=product_text,
            goal=goal_norm,
            audience_clean=audience_clean,
            audience_given=audience_given,
            offer=offer_clean,
            cta=cta_final,
            overlay_cta=overlay_cta,
            keywords=kw_clean,
            seo_line=seo_line,
            tags=tags,
            trial_graduation=trial_graduation,
            followers_count=followers_count,
        )
    elif platform_norm == "tiktok":
        draft, queue_fields, notes = _draft_tiktok(
            hook=hook_text,
            goal=goal_norm,
            cta=cta_final,
            overlay_cta=overlay_cta,
            keywords=kw_clean,
            seo_line=seo_line,
            tags=tags,
        )
    elif platform_norm == "youtube_shorts":
        draft, queue_fields, notes = _draft_youtube(
            hook=hook_text,
            goal=goal_norm,
            cta=cta_final,
            overlay_cta=overlay_cta,
            keywords=kw_clean,
            seo_line=seo_line,
            tags=tags,
            link=link_clean,
        )
    elif platform_norm == "x":
        draft, queue_fields, notes = _draft_x(
            hook=hook_text,
            brand=brand,
            goal=goal_norm,
            audience_clean=audience_clean,
            audience_given=audience_given,
            cta=cta_final,
            keywords=kw_clean,
            tags=tags,
            link=link_clean,
            video_angle=angle_id,
        )
        tags = draft["hashtags"]
        dropped = list(dict.fromkeys(dropped + queue_fields["metadata"].get("hashtags_dropped", [])))
        queue_fields["metadata"]["hashtags_dropped"] = dropped
    elif platform_norm == "blog":
        draft, queue_fields, notes = _draft_blog(
            hook=hook_text,
            brand=brand,
            product=product_text,
            audience_clean=audience_clean,
            audience_given=audience_given,
            offer=offer_clean,
            cta=cta_final,
            keywords=kw_clean,
            link=link_clean,
            video_angle=angle_id,
        )
    else:  # landing_page
        draft, queue_fields, notes = _draft_landing_page(
            hook=hook_text,
            brand=brand,
            audience_clean=audience_clean,
            audience_given=audience_given,
            offer=offer_clean,
            cta=cta_final,
            keywords=kw_clean,
            seo_line=seo_line,
        )

    if dropped:
        notes.insert(0, f"Hashtag guard dropped {len(dropped)} extra tag(s) to stay within the max of {limit}: {' '.join(dropped)}")

    return {
        "ok": True,
        "platform": platform_norm,
        "format": draft["format"],
        "product": product_text,
        "goal": goal_norm,
        "hook_used": hook_text,
        "video_angle": angle_id,
        "angle_name": angle_label,
        "target_emotion": ANGLE_EMOTIONS.get(angle_id, "Curiosity + payoff"),
        "first_2s_hook": first_2s,
        "retention_loop": retention,
        "cta": cta_final,
        "keywords": kw_clean,
        "hashtags": tags,
        "hashtags_dropped": dropped,
        "trial": trial,
        "draft": draft,
        "queue_fields": queue_fields,
        "compliance": {
            "hashtag_limit": limit,
            "hashtags_used": len(tags),
            "hashtags_dropped": dropped,
            "notes": notes,
        },
        "platform_rules": rules,
    }
