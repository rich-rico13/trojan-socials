"""Growth strategy engine: idea gate, three-angle plans, and platform rules.

This module is deterministic and needs no API keys. The agent sharpens these
scaffolds with the real product brief. The guardrails (idea rejection, hook
rotation, hashtag limits, cooldowns) are enforced here and in the queue store.
"""

from __future__ import annotations

import copy
import hashlib
import re
from typing import Any

from .config import ig_min_followers


class StrategyError(ValueError):
    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "details": self.details}


PLATFORM_ALIASES = {
    "instagram": "instagram",
    "ig": "instagram",
    "insta": "instagram",
    "reel": "instagram",
    "reels": "instagram",
    "trial_reel": "instagram",
    "trial_reels": "instagram",
    "tiktok": "tiktok",
    "tik_tok": "tiktok",
    "tt": "tiktok",
    "youtube_shorts": "youtube_shorts",
    "youtube": "youtube_shorts",
    "yt": "youtube_shorts",
    "yt_shorts": "youtube_shorts",
    "shorts": "youtube_shorts",
    "youtube short": "youtube_shorts",
    "x": "x",
    "twitter": "x",
    "x_thread": "x",
    "thread": "x",
    "blog": "blog",
    "article": "blog",
    "seo_blog": "blog",
    "landing_page": "landing_page",
    "landing": "landing_page",
    "landing page": "landing_page",
    "website": "landing_page",
    "web": "landing_page",
}

PLATFORMS = ("tiktok", "instagram", "youtube_shorts", "x", "blog", "landing_page")
VIDEO_PLATFORMS = ("tiktok", "instagram", "youtube_shorts")

GOAL_ALIASES = {
    "reach": "reach",
    "awareness": "reach",
    "views": "reach",
    "viral": "reach",
    "virality": "reach",
    "followers": "reach",
    "retention": "retention",
    "watch_time": "retention",
    "watch time": "retention",
    "shares": "shares",
    "sends": "shares",
    "engagement": "shares",
    "clicks": "clicks",
    "traffic": "clicks",
    "conversions": "conversions",
    "conversion": "conversions",
    "leads": "conversions",
    "sales": "conversions",
    "signups": "conversions",
}

ANGLE_LABELS = {
    "before_after": "Before/After Proof",
    "contrarian": "Contrarian Teardown",
    "pov": "POV Relatable Pain",
    "demo": "One-Job Demo",
    "receipt": "Raw Result Receipt",
    "confession": "Founder Confession",
    "search_answer": "Search-Intent Walkthrough",
    "cost_of_inaction": "Cost of Inaction",
    "how_to": "How-To Walkthrough",
    "mistake": "Mistake Autopsy",
}

VIDEO_POOL = ["before_after", "contrarian", "pov", "demo", "receipt", "confession"]
TEXT_POOL = ["search_answer", "contrarian", "before_after", "cost_of_inaction", "how_to", "mistake"]

VIDEO_FORMAT_LABELS = {
    "tiktok": "TikTok video (9:16)",
    "instagram": "Instagram Reel / Trial Reel (9:16)",
    "youtube_shorts": "YouTube Short (9:16)",
}
TEXT_FORMAT_LABELS = {
    "x": "X thread",
    "blog": "SEO blog post",
    "landing_page": "Landing page",
}


def normalize_platform(value: str) -> str:
    raw = (value or "").strip().lower().replace("-", "_")
    raw = re.sub(r"\s+", " ", raw)
    if raw in PLATFORM_ALIASES:
        return PLATFORM_ALIASES[raw]
    raise StrategyError(
        "invalid_platform",
        f"Unknown platform {value!r}. Use one of: {', '.join(PLATFORMS)}.",
        {"platform": value, "allowed": list(PLATFORMS)},
    )


def normalize_goal(value: str) -> str:
    raw = (value or "").strip().lower().replace("-", "_")
    raw = re.sub(r"\s+", " ", raw)
    if raw in GOAL_ALIASES:
        return GOAL_ALIASES[raw]
    raise StrategyError(
        "invalid_goal",
        f"Unknown goal {value!r}. Use reach, retention, shares, clicks, or conversions.",
        {"goal": value},
    )


def platform_rules(platform: str) -> dict[str, Any]:
    """Current guardrails enforced by the draft and publishing tools."""
    platform = normalize_platform(platform)
    rules: dict[str, dict[str, Any]] = {
        "instagram": {
            "format": "Instagram Reel / Trial Reel",
            "aspect_ratio": "9:16 (1080x1920)",
            "caption_max_chars": 2200,
            "max_hashtags": 5,
            "hashtag_strategy": (
                "Use at most 5 laser-targeted hashtags. Put the searchable keyword naturally in the caption "
                "and on-screen text. Hashtags are topic labels, not a reach lever."
            ),
            "trial_reels": {
                "media_type": "REELS",
                "trial_params_field": "trial_params",
                "graduation_strategies": ["MANUAL", "SS_PERFORMANCE"],
                "default_graduation": "MANUAL",
                "min_followers": ig_min_followers(),
                "fallback": "Publish as a regular Reel when followers are below the floor.",
                "note": (
                    "The publisher reads followers_count first. Below IG_TRIAL_MIN_FOLLOWERS (default 1000) it "
                    "drops trial_params and publishes a regular Reel. If Meta refuses a trial container, the "
                    "publisher retries once as a regular Reel when IG_TRIAL_FALLBACK_ON_ERROR=true."
                ),
            },
            "enforcement": [
                "Max 5 hashtags; extra tags are dropped.",
                "Natural keywords in the first caption line.",
                "Trial Reels need media_type=REELS and a valid trial_params.graduation_strategy.",
                "Below 1,000 followers (configurable floor) = regular Reel, never trial_params.",
            ],
        },
        "tiktok": {
            "format": "TikTok video",
            "aspect_ratio": "9:16 (1080x1920), native vertical, no letterboxing",
            "caption_max_chars": 2200,
            "max_hashtags": 5,
            "hashtag_strategy": "Use 3-5 specific tags. One broad niche tag, the rest tightly matched to the video.",
            "enforcement": [
                "Hook text on screen from frame one.",
                "Punchy on-screen hook text that works with sound off.",
                "Comment-bait or loop ending; no 'like and subscribe' intro.",
                "Aim for 9-21 seconds unless the payoff needs longer.",
            ],
        },
        "youtube_shorts": {
            "format": "YouTube Short",
            "aspect_ratio": "9:16 (1080x1920), native vertical",
            "title_max_chars": 100,
            "description_max_chars": 5000,
            "max_hashtags": 3,
            "hashtag_strategy": "Use at most 3 hashtags. Only the first 3 show above the title.",
            "enforcement": [
                "Title carries the hook and primary keyword, max 100 characters.",
                "On-screen hook from frame one.",
                "Loop or comment-bait ending; keep the CTA low-friction.",
            ],
        },
        "x": {
            "format": "X thread",
            "post_max_chars": 280,
            "max_hashtags": 2,
            "hashtag_strategy": "Avoid hashtags in body copy. Use 0-2 only if they add real context.",
            "enforcement": [
                "Every post is at most 280 characters.",
                "Post 1 must stand alone as a hook. Keep links out of post 1.",
                "No hashtag stuffing. Thread length target: 4-8 posts.",
            ],
        },
        "blog": {
            "format": "SEO blog post",
            "title_max_chars": 60,
            "meta_description_max_chars": 155,
            "max_hashtags": 0,
            "enforcement": [
                "One search intent per article; primary keyword in title, H1, meta description, and first 100 words.",
                "Skimmable H2/H3 structure, FAQ section, and one low-friction CTA.",
                "Convert the traffic short-form video sends: answer the exact question, then offer the next step.",
                "Scaffold drafts need real proof and examples; expand to a substantive article before publishing.",
            ],
        },
        "landing_page": {
            "format": "Landing page",
            "title_max_chars": 60,
            "meta_description_max_chars": 155,
            "max_hashtags": 0,
            "enforcement": [
                "One page, one conversion goal.",
                "Hook-led hero, proof above the fold, one primary CTA repeated once.",
                "Handle the three biggest objections in an FAQ.",
            ],
        },
    }
    return copy.deepcopy(rules[platform])


# ---------------------------------------------------------------------------
# Text helpers


def _words(text: str) -> list[str]:
    return re.findall(r"[A-Za-z0-9$%'’-]+", text or "")


def _trim_chars(text: str, limit: int) -> str:
    text = re.sub(r"\s+", " ", (text or "").strip())
    if len(text) <= limit:
        return text
    cut = text[: max(0, limit - 1)]
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip(" .,;:-") + "…"


def _brand_name(product: str) -> str:
    text = (product or "").strip()
    for sep in (":", " — ", " – ", " - "):
        if sep in text:
            head = text.split(sep, 1)[0].strip()
            if head:
                return _trim_chars(head, 32)
    words = _words(text)
    if len(words) > 5:
        return " ".join(words[:5])
    return text or "the product"


def _audience_phrase(audience: str) -> str:
    cleaned = re.sub(r"^(?:for|to)\s+", "", (audience or "").strip(), flags=re.I)
    cleaned = cleaned.rstrip(" .")
    return cleaned


def _clean_audience(audience: str) -> str:
    """Audience phrase that can follow 'you're' or 'for'."""
    cleaned = _audience_phrase(audience)
    return cleaned or "you"


def _clean_offer(offer: str) -> str:
    return (offer or "").strip().rstrip(" .")


def cta_for(goal: str, platform: str, offer: str = "") -> str:
    """One low-friction CTA matched to the goal and platform."""
    kind = "video" if platform in VIDEO_PLATFORMS else "x" if platform == "x" else "blog" if platform == "blog" else "landing_page"
    table = {
        "reach": {
            "video": "Follow for part 2 of this test.",
            "x": "Follow for the next teardown.",
            "blog": "Try the three-step check once, then see what changes.",
            "landing_page": "See how it works.",
        },
        "retention": {
            "video": "Watch to the last frame — the result lands at the end.",
            "x": "Read to the last post; the checklist is there.",
            "blog": "Use the checklist before you publish your next page.",
            "landing_page": "See the full workflow.",
        },
        "shares": {
            "video": "Send this to the one person who needs it.",
            "x": "Bookmark this and send it to one teammate.",
            "blog": "Share this with one person who still does it the hard way.",
            "landing_page": "Share this page with your team.",
        },
        "clicks": {
            "video": "Full breakdown is linked in the bio.",
            "x": "Full breakdown is in the link at the end of the thread.",
            "blog": "Get the full workflow and put it to work today.",
            "landing_page": "Get the full breakdown.",
        },
        "conversions": {
            "video": "Start free today — link in bio.",
            "x": "Start free today — link in the last post.",
            "blog": "Start free today and test it on one project.",
            "landing_page": "Start free today.",
        },
    }
    cta = table[goal][kind]
    if platform == "youtube_shorts" and goal in {"clicks", "conversions"}:
        cta = cta.replace("link in bio", "link in the description")
    cleaned_offer = _clean_offer(offer)
    if cleaned_offer and goal in {"clicks", "conversions"}:
        cta = cta.rstrip(".") + f" — {cleaned_offer}."
    return cta


# ---------------------------------------------------------------------------
# Angle builders (video)


def _video_angle(angle_id: str, hook_variant: int, ctx: dict[str, str]) -> dict[str, Any]:
    brand = ctx["brand"]
    audience = ctx["audience_clean"]
    cta = ctx["cta"]
    platform = ctx["platform"]
    variant = hook_variant % 2

    if angle_id == "before_after":
        hook = (
            f"Before {brand} vs. after {brand}. The difference is obvious."
            if variant == 0
            else f"This was {audience} before {brand}. This is after."
        )
        return {
            "angle_id": angle_id,
            "video_angle": angle_id,
            "name": ANGLE_LABELS[angle_id],
            "target_emotion": "Proof + disbelief",
            "hook_used": hook,
            "first_2s_hook": {
                "visual": "Open on the clean 'after' frame. Snap to a split-screen: left is the slow, messy old way; right is the finished result. No logo intro.",
                "overlay": "BEFORE → AFTER",
                "spoken": hook,
            },
            "retention_loop": [
                {"t": "0-2s", "beat": f"Pattern interrupt. Flash the 'after' frame at 0.0s, then snap to the split. Overlay BEFORE → AFTER. Say: '{hook}'"},
                {"t": "2-5s", "beat": f"Prove it is real. One unedited close-up or screen capture of {brand} doing the work. Hard cut on every click."},
                {"t": "5-9s", "beat": f"Show the exact job {audience} cares about. Caption the outcome, not a feature list."},
                {"t": "9-12s", "beat": "Payoff shot. Hold one beat, drop the CTA overlay, and loop back to the 'after' frame."},
            ],
            "visual_setting": "Clean split-screen set: left side cool gray and cluttered, right side warm sunlight and minimal.",
            "why_it_works": "Before/after proof gives the brain a concrete change to compare in under two seconds.",
            "cta": cta,
            "format": VIDEO_FORMAT_LABELS[platform],
            "format_family": "video",
        }

    if angle_id == "contrarian":
        hook = (
            f"Everyone says do more. Watch {brand} do it with less."
            if variant == 0
            else f"Stop doing the busywork. Watch {brand} do it in one step."
        )
        return {
            "angle_id": angle_id,
            "video_angle": angle_id,
            "name": ANGLE_LABELS[angle_id],
            "target_emotion": "Controversy + curiosity",
            "hook_used": hook,
            "first_2s_hook": {
                "visual": "Open on a black frame with the bold overlay for one beat. Hard cut to a fast screen capture of the product replacing three manual steps.",
                "overlay": "DO LESS. GET MORE." if variant == 0 else "STOP DOING THE BUSYWORK",
                "spoken": hook,
            },
            "retention_loop": [
                {"t": "0-2s", "beat": f"Open on the claim. Bold text, no talking head. Flat, confident delivery: '{hook}'"},
                {"t": "2-5s", "beat": "Show the 'old way' in three fast cuts. Put a red X on each manual step."},
                {"t": "5-9s", "beat": f"Show {brand} doing the same job in one clean flow. Zoom in on the moment that matters."},
                {"t": "9-12s", "beat": "Cut to the result. CTA overlay. End on the same bold frame as frame one for a seamless loop."},
            ],
            "visual_setting": "Matte black studio wall, one hard side light, bold monitor typography, high contrast.",
            "why_it_works": "A contrarian first line creates tension, and the proof resolves it before the viewer can scroll.",
            "cta": cta,
            "format": VIDEO_FORMAT_LABELS[platform],
            "format_family": "video",
        }

    if angle_id == "pov":
        if variant == 0:
            hook = (
                f"POV: you're {audience} and the busywork just stopped."
                if ctx["audience_given"]
                else "POV: you're done with the busywork for good."
            )
        else:
            hook = (
                f"POV: {audience} watch the busywork disappear in one take."
                if ctx["audience_given"]
                else "POV: you watch the busywork disappear in one take."
            )
        return {
            "angle_id": angle_id,
            "video_angle": angle_id,
            "name": ANGLE_LABELS[angle_id],
            "target_emotion": "Relatability + relief",
            "hook_used": hook,
            "first_2s_hook": {
                "visual": "Handheld POV of someone mid-task, visibly buried in tabs or paperwork. Hard cut at two seconds to the same desk, calm and finished.",
                "overlay": "POV: THE BUSYWORK STOPS TODAY",
                "spoken": hook,
            },
            "retention_loop": [
                {"t": "0-2s", "beat": f"Start in the middle of the pain. No setup. Shaky handheld energy. Say: '{hook}'"},
                {"t": "2-5s", "beat": f"Hard cut to calm. {brand} is already open and working. Let the silence sell the relief."},
                {"t": "5-9s", "beat": "Three quick proof cuts: input, one click, finished result. Keep each cut under two seconds."},
                {"t": "9-12s", "beat": "Return to the calm desk for the CTA. End on the same frame as the cut for a loop."},
            ],
            "visual_setting": "Real home-office POV, handheld phone camera, soft morning window light, messy desk that becomes clean.",
            "why_it_works": "POV puts the viewer inside the pain and gives instant relief. It is built for saves and sends.",
            "cta": cta,
            "format": VIDEO_FORMAT_LABELS[platform],
            "format_family": "video",
        }

    if angle_id == "demo":
        hook = (
            f"I gave {brand} one job. Watch how fast it finishes."
            if variant == 0
            else f"One job. One take. Watch {brand} work."
        )
        return {
            "angle_id": angle_id,
            "video_angle": angle_id,
            "name": ANGLE_LABELS[angle_id],
            "target_emotion": "Curiosity + payoff",
            "hook_used": hook,
            "first_2s_hook": {
                "visual": "Top-down desk shot: coffee mug, a visible timer, and the product. A hand starts one task. No face, no intro.",
                "overlay": "ONE JOB. ONE TAKE.",
                "spoken": hook,
            },
            "retention_loop": [
                {"t": "0-2s", "beat": f"Show the one-job setup and start the timer. Say: '{hook}'"},
                {"t": "2-5s", "beat": f"Raw screen capture of {brand} in action. No cuts longer than two seconds. Zoom on the cursor."},
                {"t": "5-9s", "beat": "Show the finished output. Add one caption naming the specific job, not a vague benefit."},
                {"t": "9-12s", "beat": "Stop the timer, hold the result, CTA overlay. Loop to frame one by matching the timer position."},
            ],
            "visual_setting": "Top-down overhead desk set, warm daylight from the left, coffee mug and visible timer in frame.",
            "why_it_works": "A simple one-job challenge with a visible timer creates curiosity and a clear reason to watch to the payoff.",
            "cta": cta,
            "format": VIDEO_FORMAT_LABELS[platform],
            "format_family": "video",
        }

    if angle_id == "receipt":
        if variant == 0:
            hook = (
                f"Here is the result {brand} promises {audience}. Judge it yourself."
                if ctx["audience_given"]
                else f"Here is the result {brand} promises. Judge it yourself."
            )
        else:
            hook = f"No highlight reel. Just the raw result from {brand}."
        return {
            "angle_id": angle_id,
            "video_angle": angle_id,
            "name": ANGLE_LABELS[angle_id],
            "target_emotion": "Proof + social validation",
            "hook_used": hook,
            "first_2s_hook": {
                "visual": "Open on the finished result, recorded on a phone with no polish: visible timestamp, cursor, real output. No stock footage.",
                "overlay": "THE RESULT" if variant == 0 else "RAW RESULT",
                "spoken": hook,
            },
            "retention_loop": [
                {"t": "0-2s", "beat": f"Result first. Let the output sit on screen for one beat. Say: '{hook}'"},
                {"t": "2-5s", "beat": "Rewind. Show the raw input or the messy starting point. Make the gap obvious."},
                {"t": "5-9s", "beat": f"One-take run of {brand}. Cut only to zoom. No styling tricks."},
                {"t": "9-12s", "beat": "Return to the result. CTA overlay. End on a freeze frame for the loop."},
            ],
            "visual_setting": "Unpolished phone-camera capture of a real screen, neutral daylight, subtle timestamp overlay.",
            "why_it_works": "Leading with the receipt answers 'what do I get?' before the viewer can ask it.",
            "cta": cta,
            "format": VIDEO_FORMAT_LABELS[platform],
            "format_family": "video",
        }

    # confession
    hook = (
        f"I built {brand} because I was tired of the busywork that never ends."
        if variant == 0
        else f"I got tired of the busywork, so I built {brand}."
    )
    return {
        "angle_id": "confession",
        "video_angle": "confession",
        "name": ANGLE_LABELS["confession"],
        "target_emotion": "Relatability + curiosity",
        "hook_used": hook,
        "first_2s_hook": {
            "visual": "Medium close-up of a founder at a wooden table, speaking straight to camera. Hard cut at two seconds to screen proof.",
            "overlay": "WHY I BUILT THIS",
            "spoken": hook,
        },
        "retention_loop": [
            {"t": "0-2s", "beat": f"Face and hook. No title card. Say: '{hook}'"},
            {"t": "2-5s", "beat": "One sentence on the cost of the problem. Hard cut to the product on screen."},
            {"t": "5-9s", "beat": f"Show {brand} doing the exact job that used to cause the pain. Use raw capture, not motion graphics."},
            {"t": "9-12s", "beat": "Cut back to the founder for a quiet payoff line and the CTA. Hold eye contact."},
        ],
        "visual_setting": "Founder at a wooden table, warm window light on camera left, shallow depth of field.",
        "why_it_works": "A confession feels like a story, not an ad, and the hard cut to proof protects retention.",
        "cta": cta,
        "format": VIDEO_FORMAT_LABELS[platform],
        "format_family": "video",
    }


# ---------------------------------------------------------------------------
# Angle builders (text: X, blog, landing page)


def _text_angle(angle_id: str, hook_variant: int, ctx: dict[str, str]) -> dict[str, Any]:
    brand = ctx["brand"]
    audience = ctx["audience_clean"]
    cta = ctx["cta"]
    platform = ctx["platform"]
    variant = hook_variant % 2

    if angle_id == "search_answer":
        hook = (
            f"What {brand} actually does, who it is for, and when it is worth it."
            if variant == 0
            else f"{brand} explained without the hype: the problem, the fix, and the catch."
        )
        name = ANGLE_LABELS[angle_id]
        emotion = "Curiosity + relief"
        visual = "Text-first: open with the exact question people search. One supporting visual of the product in use, plenty of white space."
        beats = [
            {"t": "Line 1", "beat": "State the exact search problem in plain words. No slogan, no brand history."},
            {"t": "First block", "beat": f"Answer the question in two sentences before the first subheading. Put the primary keyword in the first 100 words. Example opening: '{hook}'"},
            {"t": "Middle", "beat": f"Show the old way, then the {brand} way. Use one concrete example, one short list, and zero hype adjectives."},
            {"t": "Close", "beat": f"One low-friction CTA: {cta}"},
        ]
        why = "It matches the question people already type into search, so every view arrives with intent."
    elif angle_id == "contrarian":
        hook = (
            f"Everyone says do more. {brand} gets the result with less."
            if variant == 0
            else f"Stop doing the busywork. {brand} does it in one step."
        )
        name = ANGLE_LABELS[angle_id]
        emotion = "Controversy + curiosity"
        visual = "Text-first: bold claim as the opening line, then a three-point teardown with one visual per point."
        beats = [
            {"t": "Line 1", "beat": f"Open with the contrarian claim, not a definition: '{hook}'"},
            {"t": "First block", "beat": "Name the popular advice, then show why it stalls. Be specific about the failure mode."},
            {"t": "Middle", "beat": f"Show the alternative with {brand}: three short points, one concrete example, one proof check the reader can run."},
            {"t": "Close", "beat": f"Close the loop and use one low-friction CTA: {cta}"},
        ]
        why = "A contrarian opening creates tension, and the teardown gives the reader a reason to finish."
    elif angle_id == "before_after":
        hook = (
            f"Before {brand} vs. after {brand}. The difference is obvious."
            if variant == 0
            else f"This was {audience} before {brand}. This is after."
        )
        name = "Before/After Case Study"
        emotion = "Proof + disbelief"
        visual = "Text-first: a clear before/after block near the top, then the steps that caused the change."
        beats = [
            {"t": "Line 1", "beat": f"Open with the contrast: '{hook}'"},
            {"t": "First block", "beat": "Describe the 'before' in specific, sensory detail. No fake numbers; if you have no data, say what the workflow looked like."},
            {"t": "Middle", "beat": f"Show the three changes that produced the 'after', with {brand} as the mechanism. Separate correlation from proof."},
            {"t": "Close", "beat": f"Restate the result in one line, then one low-friction CTA: {cta}"},
        ]
        why = "Proof beats promises. A clear before and after gives the reader something to compare and share."
    elif angle_id == "cost_of_inaction":
        hook = (
            "The real cost of the busywork is not the time. It is the momentum."
            if variant == 0
            else "Every week of busywork feels normal. That is the trap."
        )
        name = ANGLE_LABELS[angle_id]
        emotion = "Loss aversion + curiosity"
        visual = "Text-first: a single cost line at the top, followed by a short breakdown of what the delay actually costs."
        beats = [
            {"t": "Line 1", "beat": f"Name the hidden cost in one line: '{hook}'"},
            {"t": "First block", "beat": "Show the cost in three places: time, missed opportunities, and attention. Use no invented numbers."},
            {"t": "Middle", "beat": f"Contrast that with the smallest possible fix using {brand}. One example, one screenshot or table."},
            {"t": "Close", "beat": f"Make the next step small and easy: {cta}"},
        ]
        why = "Loss aversion is stronger than a feature list, as long as the cost is honest and specific."
    elif angle_id == "how_to":
        hook = (
            f"How to get the result {brand} promises in 3 steps."
            if variant == 0
            else f"The 3-step way to make {brand} work on day one."
        )
        name = ANGLE_LABELS[angle_id]
        emotion = "Relief + competence"
        visual = "Text-first: numbered steps with one screenshot per step. Each step title is a scannable H2 or thread post."
        beats = [
            {"t": "Line 1", "beat": f"Promise a concrete, bounded outcome: '{hook}'"},
            {"t": "First block", "beat": "Say who this is for and what they need before step one. Keep it under three sentences."},
            {"t": "Middle", "beat": f"Steps 1-3: do this, then this, then this. Put {brand} inside the step where it removes the most friction."},
            {"t": "Close", "beat": f"Recap in one line and add the CTA: {cta}"},
        ]
        why = "Bounded how-to content gets saved and returned to, which extends its reach long after posting."
    else:  # mistake
        hook = (
            "The biggest mistake people make when they try to fix the busywork."
            if variant == 0
            else "You do not need more discipline. You need a system."
        )
        name = ANGLE_LABELS["mistake"]
        emotion = "Relatability + curiosity"
        visual = "Text-first: name the mistake in the first line. Show the corrected workflow in a simple table or screenshot."
        beats = [
            {"t": "Line 1", "beat": f"Call out the mistake without insulting the reader: '{hook}'"},
            {"t": "First block", "beat": "Describe why the mistake feels logical. Use a concrete scene the reader recognizes."},
            {"t": "Middle", "beat": f"Show the fix with {brand} in three moves: remove, automate, verify. Keep each move short."},
            {"t": "Close", "beat": f"End with the new default and one CTA: {cta}"},
        ]
        why = "Mistake-driven posts feel like insider advice, and the fix gives the reader a reason to save it."

    format_label = {
        "x": "X thread",
        "blog": "SEO blog post",
        "landing_page": "Landing page",
    }[platform]
    visual_prefix = {
        "x": "Thread: ",
        "blog": "Article: ",
        "landing_page": "Page: ",
    }[platform]
    return {
        "angle_id": angle_id,
        "video_angle": angle_id,
        "name": name,
        "target_emotion": emotion,
        "hook_used": hook,
        "first_2s_hook": {
            "visual": visual_prefix + visual.split(": ", 1)[-1],
            "overlay": hook,
            "spoken": hook,
        },
        "retention_loop": beats,
        "visual_setting": visual,
        "why_it_works": why,
        "cta": cta,
        "format": format_label,
        "format_family": "text",
    }


def clean_angle_overrides(
    mapping: dict[str, str] | None,
    field_name: str = "angle_overrides",
    max_chars: int = 280,
) -> dict[str, str]:
    """Validate and normalize an angle_id -> text map used to sharpen tool output."""
    if not mapping:
        return {}
    if not isinstance(mapping, dict):
        raise StrategyError("invalid_angle_overrides", f"{field_name} must be an object mapping angle_id to text.")
    cleaned: dict[str, str] = {}
    for raw_key, raw_value in mapping.items():
        key = str(raw_key).strip().lower().replace("-", "_").replace(" ", "_")
        if key not in ANGLE_LABELS:
            raise StrategyError(
                "invalid_angle_overrides",
                f"Unknown angle id {raw_key!r} in {field_name}. Allowed: {', '.join(sorted(ANGLE_LABELS))}.",
                {"angle_id": raw_key, "allowed": sorted(ANGLE_LABELS)},
            )
        value = re.sub(r"\s+", " ", str(raw_value or "")).strip()
        if len(value) > max_chars:
            raise StrategyError(
                "invalid_angle_overrides",
                f"{field_name}.{key} is {len(value)} characters; keep it under {max_chars}.",
            )
        if value:
            cleaned[key] = value
    return cleaned


def _replace_in_beats(angle: dict[str, Any], old: str, new: str) -> None:
    if not old or old == new:
        return
    for beat in angle.get("retention_loop", []):
        if isinstance(beat, dict) and isinstance(beat.get("beat"), str):
            beat["beat"] = beat["beat"].replace(old, new)


def apply_angle_overrides(
    angles: list[dict[str, Any]],
    angle_hooks: dict[str, str] | None = None,
    angle_overlays: dict[str, str] | None = None,
    angle_visuals: dict[str, str] | None = None,
    angle_settings: dict[str, str] | None = None,
    cta: str = "",
) -> list[dict[str, Any]]:
    """Replace stock hooks, overlays, visuals, settings, or CTA and keep pacing notes in sync."""
    hooks = clean_angle_overrides(angle_hooks, "angle_hooks", 140)
    overlays = clean_angle_overrides(angle_overlays, "angle_overlays", 80)
    visuals = clean_angle_overrides(angle_visuals, "angle_visuals", 400)
    settings = clean_angle_overrides(angle_settings, "angle_settings", 400)
    cta_clean = re.sub(r"\s+", " ", (cta or "").strip())
    if len(cta_clean) > 280:
        raise StrategyError("invalid_input", f"cta is {len(cta_clean)} characters; keep it under 280.")
    if not hooks and not overlays and not visuals and not settings and not cta_clean:
        return angles
    for angle in angles:
        angle_id = angle["angle_id"]
        first = angle.setdefault("first_2s_hook", {})
        if angle_id in hooks:
            old_hook = angle.get("hook_used", "")
            new_hook = hooks[angle_id]
            angle["hook_used"] = new_hook
            first["spoken"] = new_hook
            _replace_in_beats(angle, old_hook, new_hook)
        if angle_id in overlays:
            old_overlay = first.get("overlay", "")
            new_overlay = overlays[angle_id]
            first["overlay"] = new_overlay
            _replace_in_beats(angle, old_overlay, new_overlay)
        if angle_id in visuals:
            old_visual = first.get("visual", "")
            new_visual = visuals[angle_id]
            first["visual"] = new_visual
            _replace_in_beats(angle, old_visual, new_visual)
        if angle_id in settings and "visual_setting" in angle:
            old_setting = angle.get("visual_setting", "")
            angle["visual_setting"] = settings[angle_id]
            _replace_in_beats(angle, old_setting, settings[angle_id])
        if cta_clean:
            angle["cta"] = cta_clean
    return angles


def _angle_context(product: str, platform: str, goal: str, audience: str, offer: str, feature: str = "") -> dict[str, str]:
    brand = _brand_name(product)
    audience_clean = _clean_audience(audience)
    return {
        "brand": brand,
        "product": (product or "").strip(),
        "feature": (feature or "").strip(),
        "audience_clean": audience_clean,
        "audience_given": bool(_audience_phrase(audience)),
        "offer": _clean_offer(offer),
        "cta": cta_for(goal, platform, offer),
        "platform": platform,
        "goal": goal,
    }


def _select_angles(
    *,
    product: str,
    platform: str,
    goal: str,
    audience: str = "",
    offer: str = "",
    variant: int = 1,
    feature: str = "",
) -> list[dict[str, Any]]:
    variant = max(1, int(variant or 1))
    ctx = _angle_context(product, platform, goal, audience, offer, feature)
    if platform in VIDEO_PLATFORMS:
        pool = VIDEO_POOL
        start = ((variant - 1) * 3) % len(pool)
        hook_variant = ((variant - 1) // 2) % 2
        selected = [pool[(start + i) % len(pool)] for i in range(3)]
        return [_video_angle(angle_id, hook_variant, ctx) for angle_id in selected]

    pool = TEXT_POOL
    start = ((variant - 1) * 3) % len(pool)
    hook_variant = ((variant - 1) // 2) % 2
    selected = [pool[(start + i) % len(pool)] for i in range(3)]
    return [_text_angle(angle_id, hook_variant, ctx) for angle_id in selected]


# ---------------------------------------------------------------------------
# Idea gate


AD_SPEAK_PATTERNS: list[tuple[str, str]] = [
    (r"\bwe(?:'re| are) (?:so )?(?:excited|proud|happy) to (?:announce|share|introduce|launch)\b", "press-release language"),
    (r"\b(?:excited|proud) to (?:announce|share|introduce|launch)\b", "press-release language"),
    (r"\bintroducing our (?:new )?\b", "launch announcement instead of a viewer payoff"),
    (r"\bcheck out our\b", "generic ad CTA"),
    (r"\b(?:buy|shop|order|sign up|subscribe|download|book) now\b", "hard-sell CTA in the hook"),
    (r"\b(?:limited time|act now|don'?t miss out|hurry|last chance)\b", "pressure-sale language"),
    (r"\bclick here\b|\blink in bio\b", "generic click bait"),
    (r"\bfollow us\b|\blike and subscribe\b|\bsmash that\b", "generic follower begging"),
    (r"\bgame[- ]changer\b|\brevolutionary\b|\bbest[- ]in[- ]class\b|\bworld[- ]class\b", "empty hype adjectives"),
    (r"\bone[- ]stop(?: shop)?\b|\bcutting[- ]edge\b|\bstate[- ]of[- ]the[- ]art\b", "empty hype adjectives"),
    (r"\belevate your\b|\bunlock the power\b|\btake it to the next level\b", "generic marketing filler"),
    (r"\bwe offer\b|\bour product is\b|\bwe provide\b", "sounds like an ad read"),
    (r"\bhey guys\b|\bin today'?s video\b|\bhappy monday\b|\bnew blog post\b", "tired format opener"),
    (r"\bavailable now\b|\bnow available\b", "launch announcement instead of a viewer payoff"),
]
LISTICLE_RE = re.compile(r"\b(?:top\s+)?\d+\s+(?:tips|ways|reasons|things|steps|hacks|mistakes|secrets)\b|\btips and tricks\b|\bultimate guide\b|\beverything you need to know\b", re.I)
SCHEDULE_SPAM_RES = [
    r"\b(?:every\s+(?:hour|30\s*min(?:ute)?s?|15\s*min(?:ute)?s?|2\s*hours?|two\s*hours?)|hourly)\b",
    r"\b(?:[2-9]|\d{2,})\s*(?:x|times)\s*(?:a|per)\s*(?:day|hour)\b",
    r"\b(?:twice|three times|four times|five times|[2-9] times)\s+(?:a|per)\s+day\b",
    r"\b(?:back[-\s]?to[-\s]?back|flood the feed|mass post|spam the feed)\b",
    r"\bsame (?:hook|opening|edit|video|caption|post)\b",
    r"\b(?:reuse|repeat|repost)\b.{0,30}\b(?:every|same|again)\b",
]
WEBSITE_FLUFF_RE = re.compile(
    r"\b(?:make it pop|moderni[sz]e|new logo|change the colou?rs?|make the logo bigger|redesign the homepage|"
    r"more flashy|prettier|add more animations|make it look nicer)\b",
    re.I,
)
WEBSITE_INTENT_RE = re.compile(
    r"\b(?:conversion|convert|offer|headline|hero|cta|proof|pricing|checkout|case study|testimonial|sign[- ]?up|"
    r"book a call|demo|trial|lead|sales|objection|faq|above the fold|value prop)\b",
    re.I,
)
BLOG_INTENT_RE = re.compile(
    r"\b(?:how to|why|what is|when|versus|vs\.?|alternative|alternatives|cost|price|pricing|guide|checklist|"
    r"template|case study|teardown|review|comparison|fix|mistake|mistakes|examples?|for (?:beginners|founders|"
    r"marketers|teams|creators|small business|busy))\b",
    re.I,
)
BLOG_WEAK_RE = re.compile(r"\b(?:about our|about my|company update|announcement|new blog post|write about us|our product)\b", re.I)
SPECIFICITY_RE = re.compile(
    r"\d|\b(?:before|after|vs\.?|versus|without|stop|nobody|why|how|pov|tested|test|tried|failed|mistake|"
    r"customer|client|case study|teardown|proof|receipt|days?|weeks?|hours?|minutes?|revenue|leads?|sales|"
    r"signups?|conversion|pricing|cost)\b",
    re.I,
)


def _normalize_idea_type(idea_type: str) -> str:
    raw = (idea_type or "video").strip().lower().replace("-", "_").replace(" ", "_")
    aliases = {
        "video": "video",
        "reel": "video",
        "short": "video",
        "tiktok": "video",
        "youtube_short": "video",
        "hook": "hook",
        "opener": "hook",
        "website": "website",
        "web": "website",
        "landing": "landing_page",
        "landing_page": "landing_page",
        "homepage": "landing_page",
        "blog": "blog",
        "article": "blog",
        "seo": "blog",
        "schedule": "schedule",
        "posting_schedule": "schedule",
        "calendar": "schedule",
        "x": "x_thread",
        "x_thread": "x_thread",
        "thread": "x_thread",
        "tweet": "x_thread",
        "general": "general",
    }
    return aliases.get(raw, "general")


def _idea_platform(idea_type: str, platform: str) -> str:
    normalized = normalize_platform(platform or "tiktok")
    if idea_type in {"website", "landing_page"}:
        return "landing_page"
    if idea_type == "blog":
        return "blog"
    if idea_type == "x_thread":
        return "x"
    if idea_type == "video" and normalized not in VIDEO_PLATFORMS:
        return "tiktok"
    return normalized


def _slim_angles(angles: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result = []
    for index, angle in enumerate(angles, start=1):
        result.append(
            {
                "rank": index,
                "angle_id": angle["angle_id"],
                "name": angle["name"],
                "target_emotion": angle["target_emotion"],
                "hook_used": angle["hook_used"],
                "first_2s_hook": angle["first_2s_hook"],
                "why_it_is_sharper": angle["why_it_works"],
                "video_angle": angle["video_angle"],
            }
        )
    return result


def _website_alternatives(brand: str, cta: str) -> list[dict[str, Any]]:
    return [
        {
            "rank": 1,
            "name": "Outcome-led hero",
            "change": "Replace the feature headline with the painful outcome and the person it is for.",
            "copy": f"Still losing hours to the busywork? {brand} removes it in one step.",
            "why_it_is_sharper": "Visitors know in three seconds whether the page is for them and what changes.",
        },
        {
            "rank": 2,
            "name": "Proof strip above the fold",
            "change": "Replace the generic feature icons with a compact before/after receipt.",
            "copy": "Before: the busywork. After: the result. Time to first result: show a real number.",
            "why_it_is_sharper": "A visible receipt answers 'does this actually work?' before the visitor has to scroll.",
        },
        {
            "rank": 3,
            "name": "One risk-reversal CTA",
            "change": "Use one action verb, one offer, and one proof line under the button. Remove every competing button.",
            "copy": cta,
            "why_it_is_sharper": "One clear next step removes decision fatigue and makes the conversion measurable.",
        },
    ]


def _schedule_alternatives(angles: list[dict[str, Any]], platform: str) -> list[dict[str, Any]]:
    hooks = [angle["hook_used"] for angle in angles]
    return [
        {
            "rank": 1,
            "name": "Three days, one angle per day",
            "plan": f"Day 1: '{hooks[0]}' | Day 2 (+24h): '{hooks[1]}' | Day 3 (+24h): '{hooks[2]}'. One post per day on {platform}; keep the randomized cooldown.",
            "why_it_is_sharper": "One variable changes per day, so the metrics tell you which hook actually wins.",
        },
        {
            "rank": 2,
            "name": "Platform-native split",
            "plan": f"Post '{hooks[0]}' on {platform} first. Wait 24 hours, then rewrite the opening line and caption for one other platform. Never copy-paste the same file and caption.",
            "why_it_is_sharper": "Cross-posting works when each version fits the platform. Duplicate posts trigger suppression.",
        },
        {
            "rank": 3,
            "name": "Two-slot test, one cooldown apart",
            "plan": f"Slot 1: '{hooks[0]}'. Slot 2: '{hooks[1]}' at least one full cooldown window later. Hard stop at two posts per platform per day.",
            "why_it_is_sharper": "A hard cap protects reach and stops you from flooding the feed.",
        },
    ]


def evaluate_idea(
    idea: str,
    *,
    idea_type: str = "video",
    product: str = "",
    platform: str = "tiktok",
    goal: str = "reach",
    audience: str = "",
    offer: str = "",
    override: bool = False,
) -> dict[str, Any]:
    """Bad Idea Rejection Protocol gate. Call before executing any creative request."""
    idea_type_norm = _normalize_idea_type(idea_type)
    platform_norm = normalize_platform(platform or "tiktok")
    goal_norm = normalize_goal(goal or "reach")
    alt_platform = _idea_platform(idea_type_norm, platform_norm)
    text = re.sub(r"\s+", " ", (idea or "").strip())
    lower = text.lower()
    words = _words(text)

    flags: list[dict[str, Any]] = []
    if not text:
        flags.append({"code": "empty", "penalty": 80, "reason": "There is no idea here yet. Nothing I build from an empty prompt will earn a second of attention."})
    elif len(words) < 4:
        flags.append({"code": "vague", "penalty": 35, "reason": f"'{text}' is too vague to promise a payoff. Nobody can picture the first two seconds, so nobody stops."})

    ad_hits: list[str] = []
    for pattern, _label in AD_SPEAK_PATTERNS:
        if re.search(pattern, lower):
            ad_hits.append(_label)
    if ad_hits:
        labels = ", ".join(sorted(set(ad_hits))[:3])
        flags.append(
            {
                "code": "ad_speak",
                "penalty": min(40 + 10 * (len(ad_hits) - 1), 65),
                "reason": f"It sounds like an ad ({labels}). Viewers scroll past ad reads in the first second.",
            }
        )

    if LISTICLE_RE.search(lower):
        flags.append({"code": "generic_listicle", "penalty": 20, "reason": "It is a generic listicle. That format is crowded and interchangeable, so it gives no reason to pick you over the last ten versions."})

    if idea_type_norm == "hook" and len(words) > 12:
        flags.append({"code": "hook_too_long", "penalty": 30, "reason": f"A {len(words)}-word hook cannot be read or spoken in the first two seconds. The viewer leaves before the promise lands."})
    elif idea_type_norm == "video" and len(words) > 45:
        flags.append({"code": "no_single_hook", "penalty": 20, "reason": "The idea has no single sharp hook. If it takes a paragraph to explain, the first two seconds have no job."})

    if idea_type_norm == "schedule":
        if any(re.search(pattern, lower) for pattern in SCHEDULE_SPAM_RES):
            flags.append({"code": "schedule_spam", "penalty": 65, "reason": "That cadence posts faster than the feed can reward it. Repetitive bursts look like spam and train the algorithm to suppress you."})

    if idea_type_norm in {"website", "landing_page"}:
        if WEBSITE_FLUFF_RE.search(lower) and not WEBSITE_INTENT_RE.search(lower):
            flags.append({"code": "website_fluff", "penalty": 45, "reason": "It is cosmetic work with no conversion argument. A prettier page with the same vague offer still leaks the same visitors."})

    if idea_type_norm == "blog":
        if BLOG_WEAK_RE.search(lower) and not BLOG_INTENT_RE.search(lower):
            flags.append({"code": "blog_no_intent", "penalty": 35, "reason": "It is a company update, not a search answer. Nobody searches for it, so it will not convert the traffic your videos send."})
        elif not BLOG_INTENT_RE.search(lower) and not LISTICLE_RE.search(lower) and len(words) <= 8:
            flags.append({"code": "blog_no_intent", "penalty": 25, "reason": "There is no search intent or concrete reader question here. A blog post without a query behind it is a diary entry."})

    if idea_type_norm == "x_thread" and not ad_hits and LISTICLE_RE.search(lower):
        flags.append({"code": "thread_listicle", "penalty": 15, "reason": "Numbered listicle threads are low-retention unless the first post makes a sharp, specific claim."})

    specificity = len(SPECIFICITY_RE.findall(lower))
    bonus = min(15, specificity * 4)
    raw_penalty = sum(int(flag["penalty"]) for flag in flags)
    adjusted = max(0, raw_penalty - bonus)
    score = max(0, 100 - adjusted)
    weak = adjusted > 25

    if weak:
        top_flags = sorted(flags, key=lambda item: item["penalty"], reverse=True)[:2]
        why = " ".join(flag["reason"] for flag in top_flags)
        if len(top_flags) == 2 and len(why) > 330:
            why = top_flags[0]["reason"]
        why_it_will_flop = [why]
    else:
        why_it_will_flop = []

    ctx = _angle_context(product or "your product", alt_platform, goal_norm, audience, offer)
    angles = _select_angles(product=product or "your product", platform=alt_platform, goal=goal_norm, audience=audience, offer=offer, variant=1)
    if weak or override:
        if idea_type_norm == "schedule":
            alternatives = _schedule_alternatives(angles, alt_platform)
        elif idea_type_norm in {"website", "landing_page"}:
            alternatives = _website_alternatives(ctx["brand"], ctx["cta"])
        else:
            alternatives = _slim_angles(angles)
    else:
        alternatives = []

    if weak and override:
        verdict = "override"
        next_step = "Override recorded. Execute the user's version, but apply the Viral-First checklist and do not repeat the flagged flaw."
    elif weak:
        verdict = "reject"
        next_step = "REFUSE to execute as asked. Read why_it_will_flop, pitch all 3 alternatives, then WAIT for the user to pick one or explicitly override."
    elif override:
        verdict = "override"
        next_step = "Override recorded. Proceed with the user's version using the Viral-First checklist."
    else:
        verdict = "approve"
        next_step = "Idea passes the gate. Apply Viral-First Execution and build the asset."

    return {
        "idea": text,
        "idea_type": idea_type_norm,
        "platform": alt_platform,
        "goal": goal_norm,
        "verdict": verdict,
        "score": score,
        "why_it_will_flop": why_it_will_flop,
        "flags": flags,
        "alternatives": alternatives,
        "next_step": next_step,
        "override": bool(override),
    }


# ---------------------------------------------------------------------------
# Promo plan


GENERIC_BRIEFS = {
    "my product",
    "my app",
    "my brand",
    "my business",
    "my company",
    "my startup",
    "my service",
    "our product",
    "our app",
    "our brand",
    "our business",
    "our company",
    "a product",
    "a brand",
    "something",
    "stuff",
    "product",
    "app",
    "test",
}


def _brief_alternatives() -> list[dict[str, str]]:
    return [
        {
            "rank": 1,
            "name": "Outcome brief",
            "format": "[Product] helps [specific audience] get [concrete outcome] without [biggest pain].",
            "why_it_is_sharper": "It gives the hook a person and a payoff to point at.",
        },
        {
            "rank": 2,
            "name": "Proof brief",
            "format": "[Product] turns [ugly before state] into [specific after state] in [realistic time].",
            "why_it_is_sharper": "It gives the content a before/after receipt to show on screen.",
        },
        {
            "rank": 3,
            "name": "Enemy brief",
            "format": "[Product] replaces [expensive, slow, or embarrassing old way] for [specific audience].",
            "why_it_is_sharper": "It creates a clear enemy, which makes the first two seconds easy to write.",
        },
    ]


def generate_promo_plan(
    product: str,
    *,
    platform: str = "tiktok",
    goal: str = "reach",
    audience: str = "",
    offer: str = "",
    brand_voice: str = "",
    idea: str = "",
    variant: int = 1,
    angle_hooks: dict[str, str] | None = None,
    angle_overlays: dict[str, str] | None = None,
    angle_visuals: dict[str, str] | None = None,
    angle_settings: dict[str, str] | None = None,
    cta: str = "",
) -> dict[str, Any]:
    """Build a three-angle viral promo plan, or reject the idea and pitch three sharper angles."""
    platform_norm = normalize_platform(platform)
    goal_norm = normalize_goal(goal)
    product_text = re.sub(r"\s+", " ", (product or "").strip())
    cleaned = product_text.lower().strip(" .!?")
    if not product_text or cleaned in GENERIC_BRIEFS:
        return {
            "verdict": "reject",
            "status": "needs_brief",
            "platform": platform_norm,
            "goal": goal_norm,
            "why_it_will_flop": [
                f"'{product_text or 'nothing'}' is not a brief. It tells me nothing about who this is for or what changes for them, so any script built from it will sound like every other ad."
            ],
            "alternatives": _brief_alternatives(),
            "next_step": "REFUSE to generate assets. Ask for the product outcome, audience, and offer. Then build the plan from the sharper brief.",
        }

    if idea and idea.strip():
        idea_type = {"instagram": "video", "tiktok": "video", "youtube_shorts": "video", "x": "x_thread", "blog": "blog", "landing_page": "landing_page"}[platform_norm]
        evaluation = evaluate_idea(
            idea,
            idea_type=idea_type,
            product=product_text,
            platform=platform_norm,
            goal=goal_norm,
            audience=audience,
            offer=offer,
        )
        if evaluation["verdict"] == "reject":
            return {
                "verdict": "reject",
                "status": "idea_rejected",
                "product": product_text,
                "platform": platform_norm,
                "goal": goal_norm,
                "why_it_will_flop": evaluation["why_it_will_flop"],
                "alternatives": evaluation["alternatives"],
                "idea_evaluation": evaluation,
                "next_step": "REFUSE the original idea. Pitch the 3 alternatives, then WAIT for the user to pick one or explicitly override before generating prompts, drafts, or queue entries.",
            }

    variant = max(1, int(variant or 1))
    angles = _select_angles(product=product_text, platform=platform_norm, goal=goal_norm, audience=audience, offer=offer, variant=variant)
    apply_angle_overrides(
        angles,
        angle_hooks=angle_hooks,
        angle_overlays=angle_overlays,
        angle_visuals=angle_visuals,
        angle_settings=angle_settings,
        cta=cta,
    )
    ctx = _angle_context(product_text, platform_norm, goal_norm, audience, offer)
    brand = ctx["brand"]
    rules = platform_rules(platform_norm)

    if _audience_phrase(audience):
        core_pitch = f"{brand} helps {ctx['audience_clean']} get the result without the usual busywork."
    else:
        core_pitch = f"{brand} removes the busywork between intent and result."
    if _clean_offer(offer):
        core_pitch = f"{brand}: {_clean_offer(offer)}."

    assumptions: list[str] = []
    if not _audience_phrase(audience):
        assumptions.append("Audience was not supplied. Hooks avoid naming a group; pass audience for sharper targeting.")
    if not _clean_offer(offer):
        assumptions.append("No concrete offer was supplied. CTAs stay low-friction and do not invent a discount or guarantee.")
    assumptions.append("No performance numbers are invented. Add real proof only from the user's data.")

    idea_eval = None
    if idea and idea.strip():
        idea_eval = evaluation  # approved or override
        verdict = evaluation["verdict"]
    else:
        verdict = "approve"

    return {
        "verdict": verdict,
        "status": "ready_for_angle_pick",
        "product": product_text,
        "platform": platform_norm,
        "platform_format": rules["format"],
        "goal": goal_norm,
        "audience": _audience_phrase(audience) or None,
        "offer": _clean_offer(offer) or None,
        "brand_voice": (brand_voice or "").strip() or "direct, proof-led, zero hype",
        "core_pitch": core_pitch,
        "variant": variant,
        "angles": angles,
        "platform_rules": rules,
        "experiment_design": {
            "angles_per_batch": 3,
            "rule": "Same core pitch, three different hooks and visual settings. Never post the same edit three times.",
            "rollout": (
                f"Run one angle per slot on {platform_norm}, in order, with the queue's randomized cooldown. "
                "Do not schedule the three angles back-to-back."
            ),
            "decision_rule": (
                "After each post has metrics, call log_metrics, then analyze_winners. Double down on the winning "
                "hook pattern and angle. Retire the weakest."
            ),
        },
        "assumptions": assumptions,
        "idea_evaluation": idea_eval,
        "next_step": (
            "Present these 3 angles. WAIT for the user to pick one or explicitly override before calling "
            "write_video_prompts, draft_posts, or schedule_post."
        ),
    }


# ---------------------------------------------------------------------------
# Lightweight variant seed helper for callers that want a product-stable offset


def stable_seed(value: str) -> int:
    return int(hashlib.sha256((value or "").encode("utf-8")).hexdigest()[:8], 16)
