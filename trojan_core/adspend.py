"""Paid-test launchers (stubbed) and a DOOH billboard queue gated by ROI.

Nothing in this module calls Meta, Google, or a billboard provider, and nothing
spends money. Every spend above $0 requires an explicit human approval token or
flag (see ``approval.require_human_approval``). Payloads are dry-run previews.
"""

from __future__ import annotations

import math
import re
import uuid
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from .approval import require_human_approval
from .microtool_catalog import slugify, title_case
from .strategy import StrategyError, _trim_chars

AD_PLATFORM_ALIASES = {
    "meta": "meta",
    "meta_ads": "meta",
    "facebook": "meta",
    "fb": "meta",
    "instagram": "meta",
    "google": "google",
    "google_ads": "google",
    "googleads": "google",
    "adwords": "google",
}
AD_PLATFORM_LABELS = {"meta": "Meta Ads", "google": "Google Ads"}
MAX_DAILY_BUDGET_USD = 10000.0

DOOH_PROVIDER_ALIASES = {
    "blip": "blip",
    "blip_billboards": "blip",
    "blipbillboards": "blip",
    "adquick": "adquick",
    "ad_quick": "adquick",
    "vistar": "vistar",
    "vistar_media": "vistar",
    "programmatic": "programmatic",
    "dooh": "programmatic",
}
DOOH_PROVIDER_LABELS = {
    "blip": "Blip Billboards",
    "adquick": "AdQuick",
    "vistar": "Vistar Media",
    "programmatic": "Programmatic DOOH exchange",
}
MAX_DOOH_BUDGET_USD = 50000.0


def _number(value: Any, field: str, *, minimum: float | None = None, maximum: float | None = None, exclusive_minimum: bool = False) -> float:
    if isinstance(value, bool):
        raise StrategyError("invalid_input", f"{field} must be a number.")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise StrategyError("invalid_input", f"{field} must be a number.") from exc
    if not math.isfinite(number):
        raise StrategyError("invalid_input", f"{field} must be a finite number.")
    if minimum is not None:
        if exclusive_minimum and number <= minimum:
            raise StrategyError("invalid_input", f"{field} must be greater than {minimum}.")
        if not exclusive_minimum and number < minimum:
            raise StrategyError("invalid_input", f"{field} must be at least {minimum}.")
    if maximum is not None and number > maximum:
        raise StrategyError("invalid_input", f"{field} must be at most {maximum}.")
    return number


def _whole_number(value: Any, field: str) -> int:
    number = _number(value, field, minimum=0)
    if number != int(number):
        raise StrategyError("invalid_input", f"{field} must be a whole number.")
    return int(number)


def _clean_site_url(value: Any) -> str:
    raw = str(value or "").strip()
    if not raw:
        raise StrategyError("invalid_input", "site_url is required, for example https://my-tool.pages.dev.")
    if re.search(r"\s", raw):
        raise StrategyError("invalid_input", "site_url must be a valid http(s) URL without spaces.")
    if not re.match(r"^https?://", raw, re.I):
        raw = "https://" + raw.lstrip("/")
    parsed = urlparse(raw)
    host = (parsed.hostname or "").lower()
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc or ("." not in host and host != "localhost"):
        raise StrategyError("invalid_input", "site_url must be a valid http(s) URL with a host name.")
    return raw.rstrip("/")


def _with_utm(url: str, **params: str) -> str:
    parsed = urlparse(url)
    query = dict(parse_qsl(parsed.query, keep_blank_values=True))
    for key, value in params.items():
        if value:
            query[key] = value
    return urlunparse(parsed._replace(query=urlencode(query)))


def normalize_ad_platform(platform: Any) -> str:
    raw = re.sub(r"[\s-]+", "_", str(platform or "").strip().lower())
    key = AD_PLATFORM_ALIASES.get(raw)
    if not key:
        raise StrategyError(
            "invalid_platform",
            f"Unknown ad platform {platform!r}. Use 'meta' or 'google'.",
            {"platform": platform, "allowed": ["meta", "google"]},
        )
    return key


def normalize_dooh_provider(provider: Any) -> str:
    raw = re.sub(r"[\s-]+", "_", str(provider or "").strip().lower())
    key = DOOH_PROVIDER_ALIASES.get(raw)
    if not key:
        raise StrategyError(
            "invalid_provider",
            f"Unknown billboard provider {provider!r}. Use blip, adquick, vistar, or programmatic.",
            {"provider": provider, "allowed": sorted(set(DOOH_PROVIDER_LABELS))},
        )
    return key


# ---------------------------------------------------------------------------
# Micro ad test launcher (stub)


def launch_micro_ad_test(
    site_url: str,
    daily_budget: float = 5.0,
    platform: str = "meta",
    approval_token: str = "",
    *,
    cpc_kill_usd: float = 1.0,
    ctr_kill_percent: float = 1.0,
    approved: bool = False,
    headline: str = "",
    primary_text: str = "",
) -> dict[str, Any]:
    """Build a dry-run Meta or Google ad test. Spend above $0 needs approval."""
    url = _clean_site_url(site_url)
    platform_key = normalize_ad_platform(platform)
    budget = _number(daily_budget, "daily_budget", minimum=0.0, maximum=MAX_DAILY_BUDGET_USD)
    cpc = _number(cpc_kill_usd, "cpc_kill_usd", minimum=0.0, exclusive_minimum=True)
    ctr = _number(ctr_kill_percent, "ctr_kill_percent", minimum=0.0, exclusive_minimum=True, maximum=100.0)

    host = (urlparse(url).hostname or "microtool").lower()
    slug = slugify(host.split(".")[0], max_words=5, max_chars=40, drop_stopwords=False)
    page_title = title_case(slug.replace("-", " "))

    if budget > 0:
        approval = require_human_approval(
            "micro ad test spend",
            spend_usd=budget,
            approval_token=approval_token,
            approved=approved,
            details={"platform": platform_key, "site_url": url, "daily_budget_usd": round(budget, 2)},
        )
    else:
        approval = {
            "required": False,
            "approved": False,
            "action": "micro ad test spend",
            "method": "not_required_zero_spend",
            "spend_usd": 0.0,
        }

    tracked_url = _with_utm(
        url,
        utm_source=f"{platform_key}_ads",
        utm_medium="paid",
        utm_campaign=f"{slug}_validation",
    )
    ad_headline = _trim_chars(headline or page_title, 40)
    ad_body = _trim_chars(
        primary_text
        or f"A fast, no-signup tool for {page_title.lower()}. Get a clear answer in your browser, then check the source.",
        125,
    )

    kill_switches = {
        "cpc": {
            "rule": "pause_campaign",
            "condition": f"cpc > {cpc:g}",
            "cpc_max_usd": round(cpc, 2),
            "why": "Traffic costs more than this validation test is worth.",
        },
        "ctr": {
            "rule": "pause_campaign",
            "condition": f"ctr_percent < {ctr:g}",
            "ctr_min_percent": round(ctr, 2),
            "why": "The hook or creative is not earning clicks.",
        },
        "spend_cap": {
            "rule": "do_not_exceed",
            "condition": f"spend_today > {budget:g}",
            "daily_budget_usd": round(budget, 2),
            "why": "Hard cap: a validation test never spends more than its daily budget.",
        },
        "rules": [
            f"Pause the campaign if CPC is above ${cpc:g}.",
            f"Pause the campaign if CTR is below {ctr:g}%.",
            "Check once per day. These are manual rules; this stub does not monitor or pause anything.",
        ],
    }

    if platform_key == "meta":
        campaign_plan: dict[str, Any] = {
            "platform": "meta",
            "api": "Meta Marketing API (stub preview, not sent)",
            "campaign": {
                "name": f"{slug}-validation",
                "objective": "OUTCOME_TRAFFIC",
                "status": "PAUSED",
                "special_ad_categories": [],
            },
            "ad_set": {
                "name": f"{slug}-broad",
                "daily_budget_cents": int(round(budget * 100)),
                "billing_event": "IMPRESSIONS",
                "optimization_goal": "LINK_CLICKS",
                "bid_strategy": "LOWEST_COST_WITHOUT_CAP",
                "targeting": {"geo_locations": {"countries": ["US"]}, "age_min": 18, "age_max": 65},
                "note": "Adjust geo and age targeting to your real audience before launch.",
            },
            "ad_creative": {
                "name": f"{slug}-creative",
                "title": ad_headline,
                "body": ad_body,
                "call_to_action_type": "LEARN_MORE",
                "link_url": tracked_url,
                "image_hash": "<upload your creative asset first>",
            },
        }
    else:
        words = [word for word in slug.replace("-", " ").split() if word]
        base_phrase = " ".join(words) or page_title.lower()
        keywords = list(dict.fromkeys([base_phrase, f"{base_phrase} tool", f"{base_phrase} calculator"]))[:3]
        campaign_plan = {
            "platform": "google",
            "api": "Google Ads API (stub preview, not sent)",
            "campaign": {
                "name": f"{slug}-validation",
                "advertising_channel_type": "SEARCH",
                "status": "PAUSED",
                "daily_budget_usd": round(budget, 2),
            },
            "ad_group": {
                "name": f"{slug}-core",
                "cpc_bid_ceiling_usd": round(cpc, 2),
                "keywords": [{"text": keyword, "match_type": "phrase"} for keyword in keywords],
                "note": "Keyword ideas come from the page slug. Validate demand before adding budget.",
            },
            "responsive_search_ad": {
                "headlines": [
                    _trim_chars(ad_headline, 30),
                    _trim_chars(f"Try {page_title}", 30),
                    _trim_chars("Free Browser Tool", 30),
                ],
                "descriptions": [
                    _trim_chars(ad_body, 90),
                    _trim_chars("No signup. No data leaves your browser. Open it now.", 90),
                ],
                "final_url": tracked_url,
            },
        }

    spend_status = "approved_stub_ready" if budget > 0 else "draft_no_spend"
    return {
        "ok": True,
        "mode": "stub_dry_run",
        "status": spend_status,
        "platform": platform_key,
        "platform_label": AD_PLATFORM_LABELS[platform_key],
        "site_url": url,
        "tracked_url": tracked_url,
        "slug": slug,
        "daily_budget_usd": round(budget, 2),
        "approval": approval,
        "kill_switches": kill_switches,
        "campaign_plan": campaign_plan,
        "simulated": True,
        "live_calls_made": 0,
        "launched": False,
        "next_steps": [
            "Review the payload preview and replace placeholder copy with real offer text.",
            "If a human approves the spend, pass its approval_token (or approved=true when no token env is set).",
            "Create the campaign in Meta Ads Manager or Google Ads, or wire your own official API client to this payload.",
            "Apply the CPC and CTR kill switches manually during the test. No performance numbers are predicted here.",
        ],
        "note": "Stubbed launcher: no Meta or Google API call was made and no money was spent.",
    }


# ---------------------------------------------------------------------------
# Programmatic billboard queue (stub, ROI-gated)


def queue_programmatic_billboard(
    zip_code: str,
    creative_asset: str,
    max_budget: float,
    provider: str = "blip",
    approval_token: str = "",
    *,
    approved: bool = False,
    expected_impressions: int = 0,
    expected_clicks: int = 0,
    expected_conversions: float = 0.0,
    average_order_value: float = 0.0,
    target_roas: float = 2.0,
    max_cpm: float = 25.0,
    min_ctr_percent: float = 0.15,
) -> dict[str, Any]:
    """Stub a DOOH billboard bid. Needs approval for spend, then must pass the ROI gate."""
    raw_zip = re.sub(r"\s+", "", str(zip_code or ""))
    zip_match = re.fullmatch(r"(\d{5})(?:-\d{4})?", raw_zip)
    if not zip_match:
        raise StrategyError("invalid_input", "zip_code must be a 5-digit US ZIP code, for example 90210.")
    zip5 = zip_match.group(1)

    asset = str(creative_asset or "").strip()
    if not asset:
        raise StrategyError("invalid_input", "creative_asset is required (a public URL or file path for the ad creative).")
    if len(asset) > 500:
        raise StrategyError("invalid_input", "creative_asset must be 500 characters or fewer.")
    if not re.search(r"[A-Za-z0-9]", asset):
        raise StrategyError("invalid_input", "creative_asset must point to a real file or URL.")

    budget = _number(max_budget, "max_budget", minimum=0.0, maximum=MAX_DOOH_BUDGET_USD, exclusive_minimum=True)
    provider_key = normalize_dooh_provider(provider)

    impressions = _whole_number(expected_impressions, "expected_impressions")
    clicks = _whole_number(expected_clicks, "expected_clicks")
    conversions = _number(expected_conversions, "expected_conversions", minimum=0.0)
    aov = _number(average_order_value, "average_order_value", minimum=0.0)
    roas_target = _number(target_roas, "target_roas", minimum=0.0, exclusive_minimum=True)
    cpm_ceiling = _number(max_cpm, "max_cpm", minimum=0.0, exclusive_minimum=True)
    ctr_floor = _number(min_ctr_percent, "min_ctr_percent", minimum=0.0, maximum=100.0)

    approval = require_human_approval(
        "programmatic billboard booking",
        spend_usd=budget,
        approval_token=approval_token,
        approved=approved,
        details={
            "provider": provider_key,
            "zip_code": zip5,
            "creative_asset": asset,
            "max_budget_usd": round(budget, 2),
        },
    )

    estimated_cpm = (budget / impressions * 1000.0) if impressions > 0 else None
    estimated_ctr = (clicks / impressions * 100.0) if impressions > 0 else None
    projected_revenue = conversions * aov
    projected_roas = (projected_revenue / budget) if projected_revenue > 0 else None

    checks = [
        {
            "name": "cpm_within_ceiling",
            "rule": f"estimated_cpm <= {cpm_ceiling:g}",
            "value": round(estimated_cpm, 4) if estimated_cpm is not None else None,
            "threshold": cpm_ceiling,
            "passed": estimated_cpm is not None and estimated_cpm <= cpm_ceiling,
        },
        {
            "name": "ctr_above_floor",
            "rule": f"estimated_ctr_percent >= {ctr_floor:g}",
            "value": round(estimated_ctr, 4) if estimated_ctr is not None else None,
            "threshold": ctr_floor,
            "passed": estimated_ctr is not None and estimated_ctr >= ctr_floor,
        },
        {
            "name": "roas_at_or_above_target",
            "rule": f"projected_roas >= {roas_target:g}",
            "value": round(projected_roas, 4) if projected_roas is not None else None,
            "threshold": roas_target,
            "passed": projected_roas is not None and projected_roas >= roas_target,
        },
    ]
    missing: list[str] = []
    if impressions <= 0:
        missing.append("expected_impressions")
    if clicks <= 0:
        missing.append("expected_clicks")
    if conversions <= 0:
        missing.append("expected_conversions")
    if aov <= 0:
        missing.append("average_order_value")
    roi_gate = {
        "passed": all(check["passed"] for check in checks),
        "checks": checks,
        "missing_estimates": missing,
        "inputs": {
            "max_budget_usd": round(budget, 2),
            "expected_impressions": impressions,
            "expected_clicks": clicks,
            "expected_conversions": conversions,
            "average_order_value": aov,
        },
        "computed": {
            "estimated_cpm": round(estimated_cpm, 4) if estimated_cpm is not None else None,
            "estimated_ctr_percent": round(estimated_ctr, 4) if estimated_ctr is not None else None,
            "projected_revenue": round(projected_revenue, 2),
            "projected_roas": round(projected_roas, 4) if projected_roas is not None else None,
        },
        "note": "The ROI gate uses projections you supply. This tool does not forecast performance or invent numbers.",
    }
    thresholds = {
        "target_roas": roas_target,
        "max_cpm_usd": cpm_ceiling,
        "min_ctr_percent": ctr_floor,
        "hard_budget_cap_usd": MAX_DOOH_BUDGET_USD,
    }

    if not roi_gate["passed"]:
        failed = [check["name"] for check in checks if not check["passed"]]
        message = "ROI gate blocked the billboard bid: " + ", ".join(failed) + "."
        if missing:
            message += " Supply realistic projections for: " + ", ".join(missing) + "."
        raise StrategyError(
            "roi_threshold_not_met",
            message,
            {
                "roi_gate": roi_gate,
                "thresholds": thresholds,
                "provider": provider_key,
                "zip_code": zip5,
                "approval": approval,
            },
        )

    queue_id = f"dooh-{zip5}-{uuid.uuid4().hex[:8]}"
    queue_entry = {
        "queue_id": queue_id,
        "status": "queued_stub",
        "provider": provider_key,
        "provider_name": DOOH_PROVIDER_LABELS[provider_key],
        "zip_code": zip5,
        "creative_asset": asset,
        "max_budget_usd": round(budget, 2),
        "bid_strategy": {
            "model": "cpm_capped",
            "max_cpm_usd": cpm_ceiling,
            "max_bid_usd": round(budget, 2),
        },
        "roi_gate": roi_gate,
        "kill_switches": {
            "pause_if_cpm_exceeds_usd": cpm_ceiling,
            "pause_if_ctr_below_percent": ctr_floor,
            "pause_if_roas_below": roas_target,
        },
        "approval": approval,
        "simulated": True,
        "live_calls_made": 0,
        "note": "Stubbed DOOH bid. No provider API call was made and no spend occurred.",
    }
    return {
        "ok": True,
        "queued": True,
        "status": "queued_stub",
        "queue_entry": queue_entry,
        "roi_gate": roi_gate,
        "thresholds": thresholds,
        "approval": approval,
        "provider": {"key": provider_key, "name": DOOH_PROVIDER_LABELS[provider_key]},
        "simulated": True,
        "live_calls_made": 0,
        "note": "Stubbed DOOH queue. Wire your own approved provider integration to place the real bid.",
    }
