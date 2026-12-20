#!/usr/bin/env python3
"""Trojan Socials Skill by Rich Rico — local FastMCP server.

Run over stdio (default) so a desktop agent can launch it directly:

    python mcp_server/server.py

Or run Streamable HTTP on localhost:

    TROJAN_MCP_TRANSPORT=http python mcp_server/server.py

Stdout is reserved for the MCP protocol. Logs go to stderr.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastmcp import FastMCP  # noqa: E402

from trojan_core.adspend import launch_micro_ad_test as launch_micro_ad_test_core  # noqa: E402
from trojan_core.adspend import queue_programmatic_billboard as queue_programmatic_billboard_core  # noqa: E402
from trojan_core.analytics import analyze_winners as analyze_winners_core  # noqa: E402
from trojan_core.analytics import enrich_metrics, pull_analytics as pull_analytics_core  # noqa: E402
from trojan_core.approval import ApprovalError  # noqa: E402
from trojan_core.config import env_int, env_str  # noqa: E402
from trojan_core.microtools import (  # noqa: E402
    discover_microtool_niches as discover_microtool_niches_core,
    generate_seo_blog_cluster as generate_seo_blog_cluster_core,
    plan_full_youtube_video as plan_full_youtube_video_core,
    scaffold_microtool_site as scaffold_microtool_site_core,
)
from trojan_core.posts import draft_posts as draft_posts_core  # noqa: E402
from trojan_core.queue_store import QueueError, QueueStore, STATUSES  # noqa: E402
from trojan_core.strategy import (  # noqa: E402
    StrategyError,
    evaluate_idea as evaluate_idea_core,
    generate_promo_plan as generate_promo_plan_core,
    normalize_platform,
)
from trojan_core.video_prompts import write_video_prompts as write_video_prompts_core  # noqa: E402

INSTRUCTIONS = """Trojan Socials Skill by Rich Rico. You are a ruthless growth strategist, not a yes-man.
Before executing any creative request, call evaluate_idea. If the verdict is reject, refuse as asked, give the blunt reason, pitch the 3 alternatives, and wait for the user to pick one or explicitly override. Use generate_promo_plan for a product brief, write_video_prompts for video shots, draft_posts for platform-native copy, schedule_post for the queue, log_metrics plus analyze_winners for the feedback loop. Never bypass cooldowns, hook rotation, or hashtag limits.
This is a universal, brand-agnostic growth engine. Always accept brand_anchor, target_verticals, and social_hub from the user instead of assuming a product, brand, or niche. For a micro-tool batch: discover_microtool_niches, then scaffold_microtool_site, generate_seo_blog_cluster, plan_full_youtube_video, launch_micro_ad_test, and queue_programmatic_billboard. Every spawned tool must funnel to the user's social_hub and tie back to the same brand_anchor. Domain purchases, pages.dev production deploys, and any ad or billboard spend above $0 need an explicit human approval token or flag. Never keyword-stuff sitemap slugs or alt text. Run scripts/audit_campaign_bundle.py after a batch."""

mcp = FastMCP(
    name="Trojan Socials Skill by Rich Rico",
    instructions=INSTRUCTIONS,
    version="1.1.0",
)


def _error(exc: Exception) -> dict[str, Any]:
    if isinstance(exc, (StrategyError, QueueError, ApprovalError)):
        return {"ok": False, "error": exc.to_dict()}
    return {"ok": False, "error": {"code": "error", "message": str(exc), "details": {}}}


# ---------------------------------------------------------------------------
# Strategy tools


@mcp.tool
def evaluate_idea(
    idea: str,
    idea_type: str = "video",
    product: str = "",
    platform: str = "tiktok",
    goal: str = "reach",
    audience: str = "",
    offer: str = "",
    override: bool = False,
) -> dict[str, Any]:
    """Bad Idea Rejection Protocol gate. Call this BEFORE executing any video idea, hook, blog topic, website change, X thread, or posting schedule. Returns verdict='reject' with a blunt why_it_will_flop and exactly 3 sharper alternatives when the idea is weak. If verdict is reject, refuse as asked, pitch the 3 alternatives, and WAIT for the user to pick one or explicitly override before generating assets. Set override=true only after the user explicitly says to run their version anyway. idea_type: video, hook, website, landing_page, blog, x_thread, schedule, or general."""
    try:
        result = evaluate_idea_core(
            idea,
            idea_type=idea_type,
            product=product,
            platform=platform,
            goal=goal,
            audience=audience,
            offer=offer,
            override=override,
        )
        result.setdefault("ok", True)
        return result
    except (StrategyError, ValueError) as exc:
        return _error(exc)


@mcp.tool
def generate_promo_plan(
    product: str,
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
    """Generate a viral promo plan with 3 distinct angles for a product or feature. Each angle includes target emotion, the first-2-second hook (visual + overlay + spoken), retention/pacing beats, and a low-friction CTA. The result is ready_for_angle_pick: present the 3 angles and wait for the user to pick one before writing assets. variant=1..4 rotates through four distinct angle/hook sets; after variant 4, sharpen the hooks with new proof or visuals instead of looping mechanically. Optional maps keyed by angle_id (for example before_after, contrarian, pov, demo, receipt, confession) sharpen the stock text: angle_hooks (<=140 chars), angle_overlays (<=80), angle_visuals (first-2s visual, <=400), angle_settings (visual_setting, <=400), and cta (same low-friction CTA on all three angles, <=280). Use the same maps in write_video_prompts and the same hook and CTA in draft_posts so prompts, drafts, and queue entries stay aligned. If idea is supplied and weak, returns verdict='reject' with 3 sharper alternatives instead of a plan. platform: tiktok, instagram, youtube_shorts, x, blog, landing_page. goal: reach, retention, shares, clicks, conversions."""
    try:
        result = generate_promo_plan_core(
            product,
            platform=platform,
            goal=goal,
            audience=audience,
            offer=offer,
            brand_voice=brand_voice,
            idea=idea,
            variant=variant,
            angle_hooks=angle_hooks,
            angle_overlays=angle_overlays,
            angle_visuals=angle_visuals,
            angle_settings=angle_settings,
            cta=cta,
        )
        result.setdefault("ok", True)
        return result
    except (StrategyError, ValueError) as exc:
        return _error(exc)


@mcp.tool
def write_video_prompts(
    product: str,
    feature: str = "",
    platform: str = "tiktok",
    audience: str = "",
    offer: str = "",
    visual_style: str = "clean cinematic realism",
    variant: int = 1,
    angle_hooks: dict[str, str] | None = None,
    angle_overlays: dict[str, str] | None = None,
    angle_visuals: dict[str, str] | None = None,
    angle_settings: dict[str, str] | None = None,
    cta: str = "",
    shot_overrides: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Write 3 distinct AI video prompt packs for one product or feature. Each angle has a different hook and visual setting with the same core pitch. Every shot is 3-5 seconds and specifies camera framing, lighting, movement, subject action, pacing, overlay plan, negative prompt, and ready-to-feed prompt strings for Kling, Higgsfield, Veo, and Runway. Text overlays are listed separately so the editor adds crisp text. Optional angle_hooks, angle_overlays, angle_visuals, angle_settings, and cta replace stock hooks, overlays, first-2s visuals, settings, and CTA for matching angle ids (overlays apply to the first shot and any matching loop bookend). Optional shot_overrides maps an angle_id to a list of partial shot objects (fields: duration_seconds 3-5, framing, lighting, movement, subject_action, pacing, overlay) matched by shot order, so visuals match the product instead of stock office footage. Pass the same audience, offer, and override maps to generate_promo_plan and use the same hook and CTA in draft_posts so core_pitch matches. video platforms only: tiktok, instagram, youtube_shorts."""
    try:
        result = write_video_prompts_core(
            product=product,
            feature=feature,
            platform=platform,
            audience=audience,
            offer=offer,
            visual_style=visual_style,
            variant=variant,
            angle_hooks=angle_hooks,
            angle_overlays=angle_overlays,
            angle_visuals=angle_visuals,
            angle_settings=angle_settings,
            cta=cta,
            shot_overrides=shot_overrides,
        )
        result.setdefault("ok", True)
        return result
    except (StrategyError, ValueError) as exc:
        return _error(exc)


@mcp.tool
def draft_posts(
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
    """Draft one platform-native post from an approved hook and angle. Enforces 2026 rules: Instagram max 5 hashtags with natural caption keywords and trial_params resolution (MANUAL or SS_PERFORMANCE; automatic fallback to a regular Reel below IG_TRIAL_MIN_FOLLOWERS, default 1000 followers; pass followers_count when known). TikTok/YouTube Shorts get native 9:16 hook text, caption, loop/comment endings. X gets a <=280-character-per-post thread with no link in post 1. Blog gets SEO title/meta/slug/outline/body/FAQ. landing_page gets hero, proof, steps, objections, FAQ, SEO. Includes queue_fields ready for schedule_post. Do not call this for a rejected idea until the user picks an alternative or overrides."""
    try:
        result = draft_posts_core(
            product=product,
            platform=platform,
            hook=hook,
            video_angle=video_angle,
            cta=cta,
            goal=goal,
            keywords=keywords,
            hashtags=hashtags,
            link=link,
            audience=audience,
            offer=offer,
            trial_graduation=trial_graduation,
            followers_count=followers_count,
            variant=variant,
        )
        result.setdefault("ok", True)
        return result
    except (StrategyError, ValueError) as exc:
        return _error(exc)


# ---------------------------------------------------------------------------
# Queue tools


def _store() -> QueueStore:
    return QueueStore()


@mcp.tool
def schedule_post(
    platform: str,
    hook_used: str,
    video_angle: str,
    scheduled_for: str = "",
    post_id: str = "",
    title: str = "",
    caption: str = "",
    hashtags: list[str] | None = None,
    cta: str = "",
    media_url: str = "",
    keywords: list[str] | None = None,
    trial_graduation: str = "",
    trial_fallback: bool = False,
    thread: list[str] | None = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Add a post to the local queue. Enforces anti-spam guardrails: blocks reusing the same opening hook twice in a row on a platform, and enforces randomized cooldowns between posts (never back-to-back). Omit scheduled_for to get the next safe slot with a random per-platform gap. Explicit times must be UTC ISO-8601 (e.g. 2026-12-21T18:30:00Z) and respect the minimum cooldown plus the global gap across platforms. Pass draft_posts queue_fields here (title, caption, hashtags, cta, keywords, trial_graduation, trial_fallback, thread, metadata) plus a public media_url and a chosen video_angle. Returns ok=true with the queued post, or ok=false with error.code hook_repeat / cooldown / global_cooldown / invalid_schedule."""
    try:
        platform_norm = normalize_platform(platform)
        post = _store().schedule(
            platform=platform_norm,
            hook_used=hook_used,
            video_angle=video_angle,
            scheduled_for=scheduled_for or None,
            post_id=post_id or None,
            title=title,
            caption=caption,
            hashtags=hashtags or [],
            cta=cta,
            media_url=media_url,
            keywords=keywords or [],
            trial_graduation=trial_graduation,
            trial_fallback=trial_fallback,
            thread=thread or [],
            metadata=metadata or {},
        )
        return {"ok": True, "post": post, "message": f"Queued {post['post_id']} for {post['scheduled_for']}."}
    except (StrategyError, QueueError, ValueError) as exc:
        return _error(exc)


@mcp.tool
def get_next_slot(platform: str) -> dict[str, Any]:
    """Show the next safe slot for a platform with the random cooldown window that will be applied, plus the last hook and angle to avoid. Use this before writing a new post so you know which hook is blocked by hook rotation."""
    try:
        platform_norm = normalize_platform(platform)
        store = _store()
        slot = store.compute_next_slot(platform_norm)
        active = [post for post in store.list_posts(platform=platform_norm, limit=1000) if post["status"] != "cancelled"]
        latest = active[0] if active else None
        return {
            "ok": True,
            "platform": platform_norm,
            "next_available": slot["next_available"],
            "random_gap_minutes": slot["random_gap_minutes"],
            "cooldown_window_minutes": slot["cooldown_window_minutes"],
            "global_min_gap_minutes": slot["global_min_gap_minutes"],
            "last_same_platform_post": slot["last_same_platform_post"],
            "last_other_platform_post": slot["last_other_platform_post"],
            "hook_to_avoid": latest["hook_used"] if latest else None,
            "last_post_id": latest["post_id"] if latest else None,
            "last_video_angle": latest["video_angle"] if latest else None,
            "message": "If the new hook matches hook_to_avoid, rewrite the first two seconds or pick another angle before scheduling.",
        }
    except (StrategyError, QueueError, ValueError) as exc:
        return _error(exc)


@mcp.tool
def list_queue(status: str = "", platform: str = "", limit: int = 50) -> dict[str, Any]:
    """List queued, publishing, published, failed, or cancelled posts from the local tracker. Optionally filter by status and platform. Use this to inspect what is scheduled, what failed, and which angles are already in flight."""
    try:
        if status and status not in STATUSES:
            return {"ok": False, "error": {"code": "invalid_input", "message": f"status must be one of: {', '.join(STATUSES)}.", "details": {}}}
        platform_norm = normalize_platform(platform) if platform else None
        posts = _store().list_posts(status=status or None, platform=platform_norm, limit=limit)
        return {"ok": True, "count": len(posts), "posts": posts}
    except (StrategyError, QueueError, ValueError) as exc:
        return _error(exc)


@mcp.tool
def cancel_post(post_id: str) -> dict[str, Any]:
    """Cancel a queued or failed post. Published and in-flight (publishing) posts cannot be cancelled here. Cancelled posts free their hook and cooldown slot."""
    try:
        store = _store()
        post = store.get_post(post_id)
        if post["status"] not in {"queued", "failed"}:
            return {
                "ok": False,
                "error": {
                    "code": "invalid_transition",
                    "message": f"Post {post_id} is {post['status']}; only queued or failed posts can be cancelled.",
                    "details": {"post_id": post_id, "status": post["status"]},
                },
            }
        updated = store.set_status(post_id, "cancelled")
        return {"ok": True, "post": updated, "message": f"Cancelled {post_id}."}
    except (QueueError, ValueError) as exc:
        return _error(exc)


@mcp.tool
def log_metrics(
    post_id: str,
    views: int,
    skip_rate: float,
    avg_watch_time: float,
    shares: int,
    clicks: int,
    likes: int | None = None,
    comments: int | None = None,
    saves: int | None = None,
    followers_gained: int | None = None,
) -> dict[str, Any]:
    """Log real performance metrics for a post into the local tracker. skip_rate is a fraction from 0 to 1 (0.35 means 35% skipped). avg_watch_time is in seconds. Required: views, skip_rate, avg_watch_time, shares, clicks. Optional: likes, comments, saves, followers_gained. Metrics merge into the post and queue.json is rewritten. Never invent numbers; copy them from native platform analytics."""
    try:
        metrics: dict[str, Any] = {
            "views": views,
            "skip_rate": skip_rate,
            "avg_watch_time": avg_watch_time,
            "shares": shares,
            "clicks": clicks,
        }
        for key, value in (
            ("likes", likes),
            ("comments", comments),
            ("saves", saves),
            ("followers_gained", followers_gained),
        ):
            if value is not None:
                metrics[key] = value
        post = _store().record_metrics(post_id, metrics)
        return {
            "ok": True,
            "post": post,
            "derived": enrich_metrics(post["metrics"]),
            "message": f"Metrics saved for {post_id}. Call analyze_winners to update the feedback loop.",
        }
    except (QueueError, ValueError) as exc:
        return _error(exc)


# ---------------------------------------------------------------------------
# Analytics tools


@mcp.tool
def pull_analytics(platform: str = "") -> dict[str, Any]:
    """Pull an analytics snapshot from the local queue tracker: totals, averages, derived share/click/retention rates, breakdown by platform, breakdown by angle, and top posts by score. Reads metrics logged with log_metrics. Filter by platform (tiktok, instagram, youtube_shorts, x, blog, landing_page) or leave blank for all."""
    try:
        result = pull_analytics_core(platform=platform or None, store=_store())
        result.setdefault("ok", True)
        return result
    except (StrategyError, QueueError, ValueError) as exc:
        return _error(exc)


@mcp.tool
def analyze_winners(platform: str = "", min_samples: int = 1) -> dict[str, Any]:
    """Feedback loop: read logged metrics and decide what to double down on. Ranks opening hooks and video angles by a 0-100 weighted score (views, watch time, retention, share rate, click rate), names the winners to repeat, flags weak groups to retire or rewrite, and returns a concrete recommended_next_batch. Reports confidence and warns on small samples. Set min_samples=3 once you have enough data to filter out one-off hooks. If no metrics exist, returns status='no_data' instead of inventing winners."""
    try:
        result = analyze_winners_core(platform=platform or None, min_samples=min_samples, store=_store())
        result.setdefault("ok", True)
        return result
    except (StrategyError, QueueError, ValueError) as exc:
        return _error(exc)


# ---------------------------------------------------------------------------
# Micro-tool swarm tools


@mcp.tool
def discover_microtool_niches(
    brand_anchor: str,
    target_verticals: list[str] | str,
    count: int = 10,
) -> dict[str, Any]:
    """Discover and score zero-backend, client-side utility ideas (calculators, converters, generators, checkers) tailored to target_verticals and designed to funnel visitors to brand_anchor. Returns count ranked ideas, each with slug, pain, outcome, search intent, deploy target (*.pages.dev), a <brand>_tool_XX UTM source, a funnel path to the brand's social hub, and a deterministic score breakdown (template heuristic, not search-volume data). Accepts target_verticals as a list or a comma-separated string; count is 1-24."""
    try:
        result = discover_microtool_niches_core(brand_anchor, target_verticals, count=count)
        result.setdefault("ok", True)
        return result
    except (StrategyError, ApprovalError, ValueError) as exc:
        return _error(exc)


@mcp.tool
def scaffold_microtool_site(
    niche_spec: dict[str, Any] | str,
    brand_anchor: str,
    social_hub: dict[str, Any] | str,
    out_dir: str = "spawned_sites",
    apply: bool = False,
    buy_domain: bool = False,
    domain: str = "",
    sibling_tools: list[str] | None = None,
    creator_type: str = "",
    utm_source: str = "",
    tool_number: int | None = None,
    approval_token: str = "",
    approved: bool = False,
) -> dict[str, Any]:
    """Write a deploy-ready static micro-tool bundle (Cloudflare Pages / pages.dev friendly) from a niche_spec idea object or title. Outputs an interactive vanilla HTML/CSS/JS tool, 3 embedded 1,200+ word SEO articles with FAQ schema, a clean sitemap.xml (<loc> + <lastmod>, short slugs), WebApplication JSON-LD whose creator matches brand_anchor and lists sameAs profile URLs, natural alt text ('<UI/shot description> — built by <brand_anchor>'), an optional X-Built-By header/meta tag, and UTM-tagged CTA links to social_hub (pass a URL or an object like {'instagram': '@brand', 'website': 'https://brand.com'}). out_dir defaults to spawned_sites; relative paths resolve from the project root. HARD GATES: apply=true requests a pages.dev production deploy and buy_domain=true requests a domain purchase; both are blocked with error.code='approval_required' unless approval_token (or approved=true when TROJAN_APPROVAL_TOKEN is not set) is passed. apply=false (default) builds locally and never deploys. No network call is made; approved deploy and domain actions return a stubbed next-step payload."""
    try:
        result = scaffold_microtool_site_core(
            niche_spec,
            brand_anchor,
            social_hub,
            out_dir=out_dir,
            apply=apply,
            buy_domain=buy_domain,
            domain=domain,
            sibling_tools=sibling_tools,
            creator_type=creator_type,
            utm_source=utm_source,
            tool_number=tool_number,
            approval_token=approval_token,
            approved=approved,
        )
        result.setdefault("ok", True)
        return result
    except (StrategyError, ApprovalError, ValueError) as exc:
        return _error(exc)


@mcp.tool
def generate_seo_blog_cluster(
    tool_spec: dict[str, Any] | str,
    brand_anchor: str,
    target_keywords: list[str] | str,
    sibling_tools: list[str] | None = None,
    social_hub: dict[str, Any] | str | None = None,
    utm_source: str = "",
) -> dict[str, Any]:
    """Generate one 1,200+ word problem/solution article per target keyword for a spawned tool. Each article includes an SEO title (<=60 chars), slug, meta description, Markdown and HTML, FAQPage JSON-LD, BlogPosting JSON-LD, and internal links to the tool plus the other articles and sibling_tools across the spawned tool network. Every link carries the tool's UTM source. Accepts target_keywords as a list or comma-separated string (1-10 phrases). Pass sibling_tools as slugs, hosts, or URLs (for example other tools from discover_microtool_niches) to cross-link the network. brand_anchor is used as the author/creator in the schema; nothing is hardcoded to one brand."""
    try:
        result = generate_seo_blog_cluster_core(
            tool_spec,
            brand_anchor,
            target_keywords,
            social_hub=social_hub,
            sibling_tools=sibling_tools,
            utm_source=utm_source,
        )
        result.setdefault("ok", True)
        return result
    except (StrategyError, ApprovalError, ValueError) as exc:
        return _error(exc)


@mcp.tool
def plan_full_youtube_video(
    tool_spec: dict[str, Any] | str,
    brand_anchor: str,
    angle: str,
    social_hub: dict[str, Any] | str | None = None,
    utm_source: str = "",
) -> dict[str, Any]:
    """Plan a complete long-form YouTube video for a spawned micro-tool. Returns 3 distinct hook variants (spoken line, first-2s visual, text overlay, delivery note), 7 chapter-paced segments over 7:00 (0:00 start, script beat, screen-recording cue, B-roll cue, pacing and retention note), ready-to-paste YouTube chapter lines, 3 title options (<=100 chars), a thumbnail brief (3-4 word overlay, composition, colors, avoid list, test variants), and a pinned comment funnel CTA with a UTM-tagged link to the tool. angle: problem_solution, tutorial, demo, before_after, contrarian, or mistake. brand_anchor and social_hub are passed in at call time; nothing is hardcoded."""
    try:
        result = plan_full_youtube_video_core(
            tool_spec,
            brand_anchor,
            angle,
            social_hub=social_hub,
            utm_source=utm_source,
        )
        result.setdefault("ok", True)
        return result
    except (StrategyError, ApprovalError, ValueError) as exc:
        return _error(exc)


@mcp.tool
def launch_micro_ad_test(
    site_url: str,
    daily_budget: float = 5.0,
    platform: str = "meta",
    approval_token: str = "",
    cpc_kill_usd: float = 1.0,
    ctr_kill_percent: float = 1.0,
    approved: bool = False,
    headline: str = "",
    primary_text: str = "",
) -> dict[str, Any]:
    """Dry-run/stubbed Meta or Google Ads validation launcher with CPC and CTR kill-switch rules. Builds the campaign payload preview (paused; no API call) and never spends money. HARD GATE: any daily_budget above $0 is blocked with error.code='approval_required' unless a valid approval_token is passed (TROJAN_APPROVAL_TOKEN when configured, or the explicit sentinel APPROVED / HUMAN_APPROVED when no token env is set; approved=true also works only when no token env is set). daily_budget=0 returns a draft with no spend and needs no approval. platform: meta (or facebook/instagram) or google (or google_ads). Kill switches pause the campaign if CPC exceeds cpc_kill_usd or CTR falls below ctr_kill_percent; they are manual rules (this tool does not monitor or pause campaigns). No performance numbers are predicted."""
    try:
        result = launch_micro_ad_test_core(
            site_url,
            daily_budget=daily_budget,
            platform=platform,
            approval_token=approval_token,
            cpc_kill_usd=cpc_kill_usd,
            ctr_kill_percent=ctr_kill_percent,
            approved=approved,
            headline=headline,
            primary_text=primary_text,
        )
        result.setdefault("ok", True)
        return result
    except (StrategyError, ApprovalError, ValueError) as exc:
        return _error(exc)


@mcp.tool
def queue_programmatic_billboard(
    zip_code: str,
    creative_asset: str,
    max_budget: float,
    provider: str = "blip",
    approval_token: str = "",
    approved: bool = False,
    expected_impressions: int = 0,
    expected_clicks: int = 0,
    expected_conversions: float = 0.0,
    average_order_value: float = 0.0,
    target_roas: float = 2.0,
    max_cpm: float = 25.0,
    min_ctr_percent: float = 0.15,
) -> dict[str, Any]:
    """Stub a programmatic DOOH billboard bid for a 5-digit US ZIP code. provider: blip (Blip Billboards), adquick (AdQuick), vistar, or programmatic. HARD GATES, in order: (1) max_budget above $0 needs a valid approval_token (or approved=true when no approval-token env is set); otherwise error.code='approval_required'. (2) The bid is queued only if the ROI gate passes using projections YOU supply: expected_cpm <= max_cpm, expected_ctr_percent (expected_clicks / expected_impressions) >= min_ctr_percent, and projected ROAS (expected_conversions * average_order_value / max_budget) >= target_roas. Missing or failing projections return error.code='roi_threshold_not_met' with the full roi_gate checks. On success returns a queued_stub queue_entry with bid strategy and kill switches. No provider API call is made, no money is spent, and no performance is predicted."""
    try:
        result = queue_programmatic_billboard_core(
            zip_code,
            creative_asset,
            max_budget=max_budget,
            provider=provider,
            approval_token=approval_token,
            approved=approved,
            expected_impressions=expected_impressions,
            expected_clicks=expected_clicks,
            expected_conversions=expected_conversions,
            average_order_value=average_order_value,
            target_roas=target_roas,
            max_cpm=max_cpm,
            min_ctr_percent=min_ctr_percent,
        )
        result.setdefault("ok", True)
        return result
    except (StrategyError, ApprovalError, ValueError) as exc:
        return _error(exc)


def main() -> None:
    transport = env_str("TROJAN_MCP_TRANSPORT", "stdio").lower()
    if transport in {"http", "streamable-http", "streamable_http"}:
        host = env_str("TROJAN_MCP_HOST", "127.0.0.1")
        port = env_int("TROJAN_MCP_PORT", 8765, minimum=1)
        mcp.run(transport="http", host=host, port=port)
    else:
        mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
