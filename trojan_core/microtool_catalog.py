"""Catalog of zero-backend micro-tool templates and tool-spec normalization.

Every template is a client-side utility (calculator, converter, generator, or
checker) that can ship as static HTML/CSS/JS on Cloudflare Pages or a subdomain.
Nothing here is tied to one brand or vertical: ``brand_anchor``, ``social_hub``,
and target verticals are always passed in by the caller.

Discovery scores are deterministic template heuristics for prioritization. They
are not search-volume, traffic, or revenue data.
"""

from __future__ import annotations

import copy
import re
import unicodedata
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from .strategy import StrategyError, _trim_chars

KINDS = ("calculator", "converter", "generator", "checker")
SCORING_WEIGHTS = {
    "zero_backend_fit": 0.30,
    "search_intent": 0.25,
    "utility_clarity": 0.20,
    "build_speed": 0.15,
    "shareability": 0.10,
}
DEFAULT_CREATOR_TYPE = "Person"

SLUG_STOPWORDS = frozenset(
    {
        "a", "an", "the", "for", "of", "to", "in", "on", "with", "and", "or", "your", "my",
        "how", "much", "does", "do", "i", "is", "are", "what", "why", "when", "vs", "versus",
        "that", "this", "it", "be", "can", "you", "we", "our", "at", "by", "from",
    }
)

WEBSITE_KEYS = frozenset({"website", "site", "web", "url", "link", "blog", "hub", "home", "store", "shop"})
PLATFORM_PROFILES: dict[str, tuple[str, str]] = {
    "instagram": ("Instagram", "https://www.instagram.com/{handle}/"),
    "ig": ("Instagram", "https://www.instagram.com/{handle}/"),
    "tiktok": ("TikTok", "https://www.tiktok.com/@{handle}"),
    "youtube": ("YouTube", "https://www.youtube.com/@{handle}"),
    "youtube_shorts": ("YouTube", "https://www.youtube.com/@{handle}"),
    "x": ("X", "https://x.com/{handle}"),
    "twitter": ("X", "https://x.com/{handle}"),
    "github": ("GitHub", "https://github.com/{handle}"),
    "facebook": ("Facebook", "https://www.facebook.com/{handle}"),
    "linkedin": ("LinkedIn", "https://www.linkedin.com/in/{handle}"),
    "threads": ("Threads", "https://www.threads.net/@{handle}"),
    "twitch": ("Twitch", "https://www.twitch.tv/{handle}"),
}


def title_case(text: str) -> str:
    """Title-case a phrase while keeping existing acronyms like EDM or AI."""
    small = {"a", "an", "and", "as", "at", "by", "for", "in", "of", "on", "or", "the", "to", "with", "vs"}
    words = re.split(r"\s+", (text or "").strip())
    result: list[str] = []
    for index, word in enumerate(words):
        if not word:
            continue
        if len(word) > 1 and word.isupper():
            result.append(word)
        elif index > 0 and word.lower() in small:
            result.append(word.lower())
        elif word[:1].isupper():
            result.append(word)
        else:
            result.append(word[:1].upper() + word[1:])
    return " ".join(result)


def slugify(text: str, *, max_words: int = 6, max_chars: int = 60, drop_stopwords: bool = True) -> str:
    """Clean lowercase slug. Short, readable, no keyword stuffing."""
    normalized = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode("ascii")
    words = re.findall(r"[a-z0-9]+", normalized.lower())
    if drop_stopwords:
        kept = [word for word in words if word not in SLUG_STOPWORDS]
        if kept:
            words = kept
    words = words[:max_words]
    slug = ""
    for word in words:
        candidate = f"{slug}-{word}" if slug else word
        if len(candidate) > max_chars:
            break
        slug = candidate
    if not slug:
        slug = "microtool"
    return slug[:max_chars].strip("-") or "microtool"


def brand_utm_prefix(brand_anchor: str) -> str:
    """Brand-derived UTM prefix, for example 'Rich Rico' -> 'rich_rico'."""
    slug = slugify(brand_anchor, max_words=4, max_chars=32, drop_stopwords=False)
    prefix = slug.replace("-", "_").strip("_")
    return prefix or "brand"


def clean_utm_source(value: Any = "", brand_anchor: str = "", tool_number: int = 1) -> str:
    """Return a safe UTM source. Defaults to <brand>_tool_XX."""
    raw = str(value or "").strip().lower()
    if raw:
        cleaned = re.sub(r"[^a-z0-9_-]+", "_", raw).strip("_-")
        cleaned = re.sub(r"_+", "_", cleaned)
        if cleaned:
            if len(cleaned) < 2:
                cleaned = f"{cleaned}_tool"
            return cleaned[:60]
    prefix = brand_utm_prefix(brand_anchor) if brand_anchor else "brand"
    number = tool_number if isinstance(tool_number, int) and tool_number > 0 else 1
    return f"{prefix}_tool_{number:02d}"[:60]


def utm_url(url: str, **params: str) -> str:
    """Add or replace UTM query parameters on a URL."""
    parsed = urlparse(url)
    query = dict(parse_qsl(parsed.query, keep_blank_values=True))
    for key, value in params.items():
        if value:
            query[key] = str(value)
    return urlunparse(parsed._replace(query=urlencode(query)))


def clean_brand_anchor(value: Any) -> str:
    anchor = re.sub(r"\s+", " ", str(value or "").strip())
    if not anchor or not re.search(r"[A-Za-z0-9]", anchor):
        raise StrategyError(
            "invalid_input",
            "brand_anchor is required. Pass the brand or creator name every asset should point back to.",
        )
    return _trim_chars(anchor, 80)


def _clean_url(value: Any) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    if not re.match(r"^https?://", raw, re.I):
        raw = "https://" + raw.lstrip("/")
    parsed = urlparse(raw)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        return ""
    return raw.rstrip("/")


def _resolve_hub_entry(key: str, value: Any) -> dict[str, str] | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    key_norm = re.sub(r"[\s-]+", "_", str(key or "").strip().lower())
    looks_like_url = bool(re.match(r"^https?://", raw, re.I)) or (
        "/" in raw and "." in raw and not re.search(r"\s", raw)
    )
    url = _clean_url(raw) if looks_like_url else ""
    handle = raw if not url else ""
    if not url:
        handle = raw.lstrip("@").strip("/")
        if not handle:
            return None
        if key_norm in WEBSITE_KEYS:
            candidate = raw if re.match(r"^https?://", raw, re.I) else "https://" + handle
            url = _clean_url(candidate)
            if url:
                handle = ""
        elif key_norm in PLATFORM_PROFILES:
            label, template = PLATFORM_PROFILES[key_norm]
            url = template.format(handle=handle)
            handle = "@" + handle
        elif re.search(r"[.\/]", raw):
            url = _clean_url(raw)
            if url:
                handle = ""
    if not url:
        return None
    if key_norm in WEBSITE_KEYS:
        platform = "website"
        label = "Website"
    elif key_norm in PLATFORM_PROFILES:
        platform = "x" if key_norm == "twitter" else key_norm
        label = PLATFORM_PROFILES[key_norm][0]
    else:
        platform = key_norm or "hub"
        label = title_case(key_norm.replace("_", " ")) if key_norm else "Hub"
    return {"platform": platform, "label": label, "handle": handle, "url": url}


def normalize_social_hub(social_hub: Any, brand_anchor: str = "") -> list[dict[str, str]]:
    """Normalize a social hub (URL string, dict of platform -> handle/URL, or list).

    Returns ordered entries with platform, label, handle, and full URL. Website
    entries come first, then the remaining entries in the order supplied.
    """
    entries: list[dict[str, str]] = []
    if social_hub is None:
        return entries
    if isinstance(social_hub, str):
        raw = social_hub.strip()
        if not raw:
            return entries
        if re.match(r"^https?://", raw, re.I):
            entry = _resolve_hub_entry("hub", raw)
        elif re.search(r"[.\/]", raw) and " " not in raw:
            entry = _resolve_hub_entry("website", raw)
        else:
            raise StrategyError(
                "invalid_input",
                "social_hub string must be a URL. For handles, pass an object like {\"instagram\": \"@yourbrand\"}.",
            )
        if entry:
            entry["label"] = title_case(brand_anchor) if brand_anchor and entry["platform"] == "hub" else entry["label"]
            entries.append(entry)
    elif isinstance(social_hub, dict):
        for key, value in social_hub.items():
            if key == "primary" or key == "same_as":
                continue
            if isinstance(value, (list, tuple)):
                for item in value:
                    entry = _resolve_hub_entry(str(key), item)
                    if entry:
                        entries.append(entry)
            else:
                entry = _resolve_hub_entry(str(key), value)
                if entry:
                    entries.append(entry)
    elif isinstance(social_hub, (list, tuple)):
        for item in social_hub:
            if isinstance(item, dict):
                for key, value in item.items():
                    entry = _resolve_hub_entry(str(key), value)
                    if entry:
                        entries.append(entry)
            elif isinstance(item, str):
                entries.extend(normalize_social_hub(item, brand_anchor))
    else:
        raise StrategyError("invalid_input", "social_hub must be a URL string, an object, or a list.")

    seen: set[str] = set()
    unique: list[dict[str, str]] = []
    for entry in entries:
        key = entry["url"].lower()
        if key in seen:
            continue
        seen.add(key)
        unique.append(entry)
    websites = [entry for entry in unique if entry["platform"] == "website"]
    others = [entry for entry in unique if entry["platform"] != "website"]
    return websites + others


# ---------------------------------------------------------------------------
# Client-side app configs (consumed by app.js)


def _calculator_app() -> dict[str, Any]:
    return {
        "kind": "calculator",
        "fields": [
            {"id": "current", "label": "What you pay today (per month)", "prefix": "$", "default": 0},
            {"id": "new", "label": "What it costs after the change (per month)", "prefix": "$", "default": 0},
            {"id": "onetime", "label": "One-time cost to switch", "prefix": "$", "default": 0},
        ],
        "formula": "savings",
    }


def _converter_app(units: tuple[tuple[str, float], ...]) -> dict[str, Any]:
    return {
        "kind": "converter",
        "units": [{"label": label, "factor": factor} for label, factor in units],
        "default_from": 0,
        "default_to": 1,
    }


def _generator_app(template: str) -> dict[str, Any]:
    return {
        "kind": "generator",
        "fields": [
            {"id": "name", "label": "Project or item name", "placeholder": "Kitchen remodel"},
            {"id": "goal", "label": "Main outcome you want", "placeholder": "A finished job with no surprise fees"},
            {"id": "budget", "label": "Budget cap", "placeholder": "$5,000"},
            {"id": "deadline", "label": "Target date", "placeholder": "March 15"},
        ],
        "template": template,
    }


def _checker_app(checks: list[str]) -> dict[str, Any]:
    return {
        "kind": "checker",
        "checks": [{"id": f"c{index}", "label": label} for index, label in enumerate(checks, start=1)],
    }


TIME_UNITS = (("Minutes", 1.0), ("Hours", 60.0), ("Days", 1440.0), ("Weeks", 10080.0))
LENGTH_UNITS = (("Inches", 0.0254), ("Feet", 0.3048), ("Centimeters", 0.01), ("Meters", 1.0))
RATE_UNITS = (
    ("Per hour", 1.0),
    ("Per day (8 hours)", 0.125),
    ("Per week (40 hours)", 0.025),
    ("Per month (173 work hours)", 0.00578035),
)
VOLUME_UNITS = (("Cups", 0.236588), ("Liters", 1.0), ("US gallons", 3.785412))
WEIGHT_UNITS = (("Grams", 0.001), ("Ounces", 0.0283495), ("Pounds", 0.453592), ("Kilograms", 1.0))
AREA_UNITS = (("Square feet", 1.0), ("Square meters", 10.76391), ("Acres", 43560.0))

_GENERIC_GENERATOR_TEMPLATE = (
    "{name}\n\n"
    "1. Goal: {goal}\n"
    "2. Budget cap: {budget}\n"
    "3. Target date: {deadline}\n"
    "4. Scope: write down what is included and what is not.\n"
    "5. Options: collect two comparable choices before you commit.\n"
    "6. Review: check the total, the dates, and the exclusions.\n"
    "7. Next step: confirm the option that fits the goal, budget, and deadline."
)

_GENERIC_CHECKS = [
    "The goal is written in one clear sentence.",
    "The budget cap and deadline are set.",
    "The scope lists what is included and excluded.",
    "You have at least two comparable options or quotes.",
    "Every fee and extra charge is written down.",
    "You know how you will verify the final result.",
]


def _template(
    template_id: str,
    kind: str,
    pattern: str,
    pain: str,
    outcome: str,
    search: str,
    audience: str,
    scores: tuple[int, int, int, int],
    app: dict[str, Any],
) -> dict[str, Any]:
    return {
        "id": template_id,
        "kind": kind,
        "pattern": pattern,
        "pain": pain,
        "outcome": outcome,
        "search": search,
        "audience": audience,
        "scores": {
            "search_intent": scores[0],
            "utility_clarity": scores[1],
            "build_speed": scores[2],
            "shareability": scores[3],
        },
        "app": app,
    }


TEMPLATES: list[dict[str, Any]] = [
    # ------------------------------------------------------------- calculators
    _template(
        "cost_calculator", "calculator", "{Topic} Cost Calculator",
        "Quotes for {topic_lower} arrive in different formats, so it is hard to tell which option is cheaper.",
        "One clean monthly and yearly comparison you can share before you commit.",
        "how much does {topic_lower} cost", "anyone comparing {topic_lower} quotes",
        (96, 95, 94, 78), _calculator_app(),
    ),
    _template(
        "savings_calculator", "calculator", "{Topic} Savings Calculator",
        "It is hard to see whether a change in {topic_lower} actually saves money after the one-time cost.",
        "A simple payback view that shows the monthly difference and when the switch pays for itself.",
        "{topic_lower} savings calculator", "people deciding whether a switch is worth it",
        (92, 93, 94, 84), _calculator_app(),
    ),
    _template(
        "roi_calculator", "calculator", "{Topic} ROI Calculator",
        "Return claims for {topic_lower} are vague until you put your own costs and monthly numbers side by side.",
        "A plain monthly and annual return view with no signup and no spreadsheet.",
        "{topic_lower} roi calculator", "small teams checking whether {topic_lower} pays off",
        (90, 90, 88, 76), _calculator_app(),
    ),
    _template(
        "budget_planner", "calculator", "{Topic} Budget Planner",
        "A rough budget for {topic_lower} is easy to set and hard to hold once real quotes arrive.",
        "A fast comparison of current cost, new cost, and one-time cost so the budget stays honest.",
        "{topic_lower} budget calculator", "people planning a {topic_lower} budget",
        (88, 92, 92, 82), _calculator_app(),
    ),
    _template(
        "break_even_calculator", "calculator", "{Topic} Break-Even Calculator",
        "Switching how you handle {topic_lower} only makes sense once you know the break-even point.",
        "A clear payback estimate that shows when the change stops costing and starts helping.",
        "{topic_lower} break even calculator", "buyers and operators checking a {topic_lower} switch",
        (89, 88, 86, 74), _calculator_app(),
    ),
    _template(
        "quote_comparison_calculator", "calculator", "{Topic} Quote Comparison Calculator",
        "Two quotes for {topic_lower} look different because they were never put on the same monthly footing.",
        "A side-by-side monthly and yearly difference so you can compare like with like.",
        "{topic_lower} quote comparison", "people holding more than one {topic_lower} quote",
        (91, 94, 90, 80), _calculator_app(),
    ),
    # -------------------------------------------------------------- converters
    _template(
        "time_converter", "converter", "{Topic} Time Converter",
        "Time estimates for {topic_lower} get mixed between minutes, hours, days, and weeks.",
        "Instant conversion between minutes, hours, days, and weeks in your browser.",
        "{topic_lower} time converter", "people planning {topic_lower} schedules",
        (90, 95, 96, 88), _converter_app(TIME_UNITS),
    ),
    _template(
        "size_converter", "converter", "{Topic} Size Converter",
        "Measurements for {topic_lower} arrive in inches, feet, centimeters, and meters with no common format.",
        "A quick length conversion you can use without opening a spreadsheet or an app store.",
        "{topic_lower} size converter", "people checking measurements for {topic_lower}",
        (92, 94, 94, 86), _converter_app(LENGTH_UNITS),
    ),
    _template(
        "rate_converter", "converter", "{Topic} Rate Converter",
        "Rates for {topic_lower} are quoted per hour, per day, or per month and are hard to compare.",
        "One view that converts an hourly, daily, weekly, or monthly rate into the unit you need.",
        "{topic_lower} rate converter", "people comparing {topic_lower} rates",
        (88, 92, 94, 84), _converter_app(RATE_UNITS),
    ),
    _template(
        "volume_converter", "converter", "{Topic} Volume Converter",
        "Volume for {topic_lower} gets quoted in cups, liters, and gallons with no quick way to compare.",
        "Instant conversion between cups, liters, and US gallons with no signup.",
        "{topic_lower} volume converter", "people measuring volume for {topic_lower}",
        (86, 91, 94, 82), _converter_app(VOLUME_UNITS),
    ),
    _template(
        "weight_converter", "converter", "{Topic} Weight Converter",
        "Weight for {topic_lower} is quoted in grams, ounces, pounds, and kilograms across different suppliers.",
        "A fast, private conversion between common weight units that works offline.",
        "{topic_lower} weight converter", "people comparing weights for {topic_lower}",
        (85, 92, 94, 82), _converter_app(WEIGHT_UNITS),
    ),
    _template(
        "area_converter", "converter", "{Topic} Area Converter",
        "Area for {topic_lower} is quoted in square feet, square meters, and acres, which hides the real size.",
        "A clean area conversion so every quote uses the same unit.",
        "{topic_lower} area converter", "people comparing area for {topic_lower}",
        (87, 91, 92, 82), _converter_app(AREA_UNITS),
    ),
    # -------------------------------------------------------------- generators
    _template(
        "checklist_generator", "generator", "{Topic} Checklist Generator",
        "Checklists for {topic_lower} get rebuilt from scratch every time and still miss a step.",
        "A tailored {topic_lower} checklist you can copy or download in seconds.",
        "{topic_lower} checklist", "people who want a repeatable {topic_lower} process",
        (93, 94, 92, 90),
        _generator_app(
            "CHECKLIST: {name}\n\n"
            "[ ] Write the scope of {name} in one sentence.\n"
            "[ ] Name the main outcome: {goal}\n"
            "[ ] Set the budget cap at {budget} and list the top three line items.\n"
            "[ ] Mark the hard deadline: {deadline}\n"
            "[ ] Collect two comparable quotes or options.\n"
            "[ ] Check what is excluded before you approve anything.\n"
            "[ ] Save the scope, quote, and dates in one folder.\n"
            "[ ] Book a 10-minute review after delivery."
        ),
    ),
    _template(
        "plan_generator", "generator", "{Topic} Plan Generator",
        "A {topic_lower} plan starts as a vague idea and never turns into dated, owned steps.",
        "A one-page plan with a goal, budget, deadline, and next actions you can copy or download.",
        "{topic_lower} plan generator", "people who need a simple plan for {topic_lower}",
        (88, 91, 90, 86),
        _generator_app(
            "{name} PLAN\n\n"
            "Goal: {goal}\n"
            "Budget cap: {budget}\n"
            "Deadline: {deadline}\n\n"
            "1. Define what done looks like in one sentence.\n"
            "2. List the three must-have items and the three nice-to-haves.\n"
            "3. Get two comparable options before you commit.\n"
            "4. Check what each option leaves out.\n"
            "5. Put the start date, review date, and owner on the calendar.\n"
            "6. Review the result against the goal on the deadline."
        ),
    ),
    _template(
        "quote_generator", "generator", "{Topic} Quote Generator",
        "Small {topic_lower} quotes get sent as messy messages with missing scope and missing dates.",
        "A clean, copy-ready quote outline with scope, budget, and deadline filled in.",
        "{topic_lower} quote template", "freelancers and small teams quoting {topic_lower} work",
        (90, 92, 90, 84),
        _generator_app(
            "QUOTE OUTLINE: {name}\n\n"
            "Prepared for: {name}\n"
            "Outcome: {goal}\n"
            "Total cap: {budget}\n"
            "Valid until: {deadline}\n\n"
            "Included:\n- \n- \n- \n\n"
            "Not included:\n- \n- \n\n"
            "Payment terms: \n"
            "Start window: \n"
            "Change rule: any scope change needs written approval before work continues."
        ),
    ),
    _template(
        "template_generator", "generator", "{Topic} Template Generator",
        "Every {topic_lower} project starts with a blank page and the same basic questions.",
        "A filled-in {topic_lower} template you can edit, copy, or download.",
        "{topic_lower} template", "people who want a head start on {topic_lower}",
        (89, 93, 92, 88),
        _generator_app(
            "{name} TEMPLATE\n\n"
            "Project: {name}\n"
            "Desired outcome: {goal}\n"
            "Budget cap: {budget}\n"
            "Target date: {deadline}\n\n"
            "Scope summary: \n"
            "Must-have outcomes:\n- \n- \n"
            "Open questions:\n- \n- \n"
            "Decision rule: choose the option that fits the goal, budget, and deadline without hidden extras."
        ),
    ),
    _template(
        "estimate_generator", "generator", "{Topic} Estimate Generator",
        "A rough estimate for {topic_lower} is easy to give and hard to explain later.",
        "A simple estimate sheet with assumptions, cap, and deadline written down.",
        "{topic_lower} estimate template", "people who need a written {topic_lower} estimate",
        (91, 91, 90, 84),
        _generator_app(
            "ESTIMATE SHEET: {name}\n\n"
            "Item: {name}\n"
            "Expected result: {goal}\n"
            "Budget cap: {budget}\n"
            "Estimate valid until: {deadline}\n\n"
            "Assumptions:\n- \n- \n"
            "Line items:\n- Item 1: \n- Item 2: \n- Item 3: \n"
            "Excluded: \n"
            "Note: replace every placeholder with your own real numbers before sharing."
        ),
    ),
    _template(
        "schedule_generator", "generator", "{Topic} Schedule Generator",
        "A {topic_lower} schedule lives in someone's head until dates start slipping.",
        "A dated outline with milestones you can copy into any calendar.",
        "{topic_lower} schedule template", "people planning {topic_lower} milestones",
        (87, 89, 88, 82),
        _generator_app(
            "SCHEDULE: {name}\n\n"
            "Outcome: {goal}\n"
            "Budget cap: {budget}\n"
            "Final deadline: {deadline}\n\n"
            "Milestone 1: confirm scope and budget.\n"
            "Milestone 2: collect two comparable options.\n"
            "Milestone 3: pick the option and confirm dates in writing.\n"
            "Milestone 4: mid-point check against the outcome.\n"
            "Milestone 5: final review and sign-off by the deadline.\n"
            "Buffer: keep one open block before the deadline for fixes."
        ),
    ),
    # ---------------------------------------------------------------- checkers
    _template(
        "readiness_checker", "checker", "{Topic} Readiness Checker",
        "People start {topic_lower} projects before they have a goal, budget, and deadline agreed.",
        "A six-question check that shows what is still missing before you commit.",
        "am i ready for {topic_lower}", "people about to start a {topic_lower} project",
        (92, 95, 94, 92),
        _checker_app(
            [
                "You can describe the outcome in one sentence.",
                "You have a budget range or a hard cap.",
                "You know the deadline and who owns the work.",
                "You have at least two comparable options or quotes.",
                "You checked what is excluded from the price.",
                "You know how you will verify the result.",
            ]
        ),
    ),
    _template(
        "quote_checker", "checker", "{Topic} Quote Checker",
        "A {topic_lower} quote can look complete until the extras show up later.",
        "A fast checklist of the items a complete quote should cover.",
        "{topic_lower} quote checklist", "people reviewing a {topic_lower} quote",
        (93, 94, 92, 88),
        _checker_app(
            [
                "The quote names the exact scope and quantities.",
                "Taxes, fees, and permits are listed separately.",
                "The payment schedule is written down.",
                "The start date and completion window are clear.",
                "Change-order rules and extra rates are included.",
                "Cleanup, warranty, and exclusions are stated.",
            ]
        ),
    ),
    _template(
        "estimate_checker", "checker", "{Topic} Estimate Checker",
        "Estimates for {topic_lower} are hard to sanity-check when the line items are vague.",
        "A quick pass that catches missing scope, missing fees, and totals that do not add up.",
        "{topic_lower} estimate checklist", "people checking a {topic_lower} estimate",
        (90, 92, 92, 86),
        _checker_app(
            [
                "The estimate lists what is included and excluded.",
                "The quantities match your own measurements or list.",
                "Labor and materials are separate lines.",
                "The estimate has an expiration date.",
                "You have a second estimate for the same scope.",
                "The total matches the sum of the line items.",
            ]
        ),
    ),
    _template(
        "document_checker", "checker", "{Topic} Document Checker",
        "A {topic_lower} document can be signed with a missing date, scope line, or payment term.",
        "A pre-send check that catches the common gaps before you sign or share.",
        "{topic_lower} document checklist", "people about to sign or send {topic_lower} paperwork",
        (86, 91, 90, 82),
        _checker_app(
            [
                "Names, dates, and addresses are correct.",
                "The scope matches what you agreed to.",
                "Payment amounts and due dates match the quote.",
                "Cancellation and change rules are attached.",
                "Signatures and initials are in every required field.",
                "You saved a signed copy before sending any money.",
            ]
        ),
    ),
    _template(
        "fit_checker", "checker", "{Topic} Fit Checker",
        "An option for {topic_lower} can look good on paper and still fail your budget, deadline, or scope.",
        "A quick fit check across budget, deadline, scope, and terms.",
        "{topic_lower} fit checker", "people choosing between {topic_lower} options",
        (87, 90, 92, 84),
        _checker_app(
            [
                "The scope fits your real deadline.",
                "The cost fits your hard budget cap.",
                "You have the time or people to manage the work.",
                "The provider has done this exact type of job before.",
                "The terms match how you normally approve changes.",
                "You would still choose this option in one week.",
            ]
        ),
    ),
    _template(
        "fee_checker", "checker", "{Topic} Fee Checker",
        "Hidden fees for {topic_lower} show up after the headline price has already won the job.",
        "A short list of fee questions to ask before you approve a {topic_lower} quote.",
        "{topic_lower} hidden fees checklist", "people comparing {topic_lower} prices",
        (89, 93, 94, 86),
        _checker_app(
            [
                "Ask whether the quote includes taxes and permits.",
                "Look for delivery, setup, or disposal fees.",
                "Check for rush charges and after-hours rates.",
                "Ask what a change order costs.",
                "Confirm whether a deposit is refundable.",
                "Get every extra fee added to the written total.",
            ]
        ),
    ),
]

TEMPLATES_BY_ID = {template["id"]: template for template in TEMPLATES}


# ---------------------------------------------------------------------------
# Spec normalization


def _infer_kind(title: str) -> str:
    lower = (title or "").lower()
    if "convert" in lower:
        return "converter"
    if "generat" in lower:
        return "generator"
    if "check" in lower:
        return "checker"
    return "calculator"


def _default_app(kind: str, title: str) -> dict[str, Any]:
    if kind == "calculator":
        return _calculator_app()
    if kind == "converter":
        lower = (title or "").lower()
        if "time" in lower or "hour" in lower or "schedule" in lower:
            return _converter_app(TIME_UNITS)
        if "rate" in lower or "price per" in lower:
            return _converter_app(RATE_UNITS)
        if "volume" in lower:
            return _converter_app(VOLUME_UNITS)
        if "weight" in lower or "mass" in lower:
            return _converter_app(WEIGHT_UNITS)
        if "area" in lower:
            return _converter_app(AREA_UNITS)
        return _converter_app(LENGTH_UNITS)
    if kind == "generator":
        return _generator_app(_GENERIC_GENERATOR_TEMPLATE)
    return _checker_app(list(_GENERIC_CHECKS))


def _default_keywords(topic_lower: str, kind: str) -> list[str]:
    return [
        f"{topic_lower} {kind}",
        f"free {topic_lower} {kind}",
        f"online {topic_lower} {kind}",
    ]


def _clean_keywords(values: Any, fallback: list[str]) -> list[str]:
    if isinstance(values, str):
        values = [part for part in values.split(",")]
    if not isinstance(values, list):
        return fallback
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        cleaned = re.sub(r"\s+", " ", str(value or "").strip()).strip(" .,;:-").lower()
        if not cleaned or len(cleaned) > 80 or cleaned in seen:
            continue
        seen.add(cleaned)
        result.append(cleaned)
        if len(result) >= 8:
            break
    return result or fallback


def normalize_tool_spec(
    tool_spec: Any,
    brand_anchor: str,
    *,
    social_hub: Any = None,
    utm_source: str = "",
    tool_number: int | None = None,
) -> dict[str, Any]:
    """Turn an idea dict or plain string into a complete, safe, brand-agnostic tool spec."""
    anchor = clean_brand_anchor(brand_anchor)

    if isinstance(tool_spec, str):
        raw = re.sub(r"\s+", " ", tool_spec).strip()
        spec: dict[str, Any] = {"title": raw} if raw else {}
    elif isinstance(tool_spec, dict):
        spec = copy.deepcopy(tool_spec)
    else:
        raise StrategyError("invalid_input", "tool_spec must be an object or a non-empty string.")

    raw_title = spec.get("title") or spec.get("name") or spec.get("tool_name") or ""
    if not isinstance(raw_title, str) or not raw_title.strip():
        slug_hint = spec.get("slug") or spec.get("idea_id") or ""
        raw_title = re.sub(r"[-_]+", " ", str(slug_hint)).strip() if slug_hint else ""
    if not raw_title or not re.search(r"[A-Za-z0-9]", raw_title):
        raise StrategyError("invalid_input", "tool_spec needs a title, name, slug, or non-empty topic string.")
    title = re.sub(r"\s+", " ", raw_title).strip()
    if title.islower():
        title = title_case(title)
    title = _trim_chars(title, 80)

    raw_slug = spec.get("slug")
    if (
        isinstance(raw_slug, str)
        and re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+){0,7}", raw_slug.strip())
        and len(raw_slug.strip()) <= 60
    ):
        slug = raw_slug.strip()
    else:
        slug = slugify(title, max_words=6, max_chars=60)

    template_id = spec.get("template_id") if spec.get("template_id") in TEMPLATES_BY_ID else ""
    raw_kind = str(spec.get("type") or spec.get("kind") or "").strip().lower()
    if raw_kind not in KINDS:
        raw_kind = TEMPLATES_BY_ID[template_id]["kind"] if template_id else _infer_kind(title)
    kind = raw_kind

    topic = spec.get("topic")
    if not isinstance(topic, str) or not topic.strip():
        topic = re.sub(r"\s+(?:calculator|converter|generator|checker)$", "", title, flags=re.I)
    topic = re.sub(r"\s+", " ", topic).strip()[:80] or title
    topic_lower = topic.lower()
    topic_title = title_case(topic)

    audience = re.sub(r"\s+", " ", str(spec.get("audience") or "").strip())
    if not audience:
        audience = f"people comparing options for {topic_lower}"
    audience = _trim_chars(audience, 200)

    pain = re.sub(r"\s+", " ", str(spec.get("pain") or "").strip())
    if not pain:
        pain = f"Getting a straight answer about {topic_lower} takes too many tabs, quotes, and spreadsheets."
    pain = _trim_chars(pain, 400)

    outcome = re.sub(r"\s+", " ", str(spec.get("outcome") or "").strip())
    if not outcome:
        outcome = "A clear answer in seconds, with no signup and no data leaving your browser."
    outcome = _trim_chars(outcome, 400)

    keywords = _clean_keywords(spec.get("keywords"), _default_keywords(topic_lower, kind))

    hub_source = social_hub if social_hub is not None else spec.get("social_hub")
    hub_entries = normalize_social_hub(hub_source, anchor) if hub_source else []
    if not hub_entries and spec.get("brand_url"):
        fallback = _resolve_hub_entry("website", spec.get("brand_url"))
        if fallback:
            hub_entries = [fallback]

    same_as: list[str] = [entry["url"] for entry in hub_entries]
    extra_same = spec.get("brand_same_as") or spec.get("same_as") or []
    if isinstance(extra_same, str):
        extra_same = [extra_same]
    if isinstance(extra_same, list):
        for value in extra_same:
            cleaned = _clean_url(value)
            if cleaned and cleaned not in same_as:
                same_as.append(cleaned)

    brand_url = next((entry["url"] for entry in hub_entries if entry["platform"] == "website"), "")
    if not brand_url:
        brand_url = _clean_url(spec.get("brand_url")) or (hub_entries[0]["url"] if hub_entries else "")

    number_value = tool_number if tool_number is not None else spec.get("tool_number")
    number = number_value if isinstance(number_value, int) and number_value > 0 else 1
    source = clean_utm_source(spec.get("utm_source") or utm_source, anchor, number)

    raw_app = spec.get("app")
    if isinstance(raw_app, dict) and raw_app.get("kind") in KINDS:
        app = copy.deepcopy(raw_app)
    elif template_id:
        app = copy.deepcopy(TEMPLATES_BY_ID[template_id]["app"])
    else:
        app = _default_app(kind, title)

    site_url = _clean_url(spec.get("site_url") or spec.get("deploy_target")) or f"https://{slug}.pages.dev"
    creator_type = str(spec.get("creator_type") or DEFAULT_CREATOR_TYPE).strip()
    if creator_type not in {"Person", "Organization"}:
        creator_type = DEFAULT_CREATOR_TYPE

    sibling_tools = spec.get("sibling_tools")
    if not isinstance(sibling_tools, list):
        sibling_tools = []

    return {
        "title": title,
        "slug": slug,
        "type": kind,
        "template_id": template_id,
        "topic": topic,
        "topic_lower": topic_lower,
        "topic_title": topic_title,
        "audience": audience,
        "pain": pain,
        "outcome": outcome,
        "keywords": keywords,
        "keywords_custom": bool(spec.get("keywords")),
        "primary_keyword": keywords[0],
        "utm_source": source,
        "tool_number": number,
        "site_url": site_url,
        "brand_anchor": anchor,
        "brand_url": brand_url,
        "social_hub": hub_entries,
        "brand_same_as": same_as,
        "creator_type": creator_type,
        "sibling_tools": sibling_tools,
        "app": app,
    }
