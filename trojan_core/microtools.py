"""Zero-backend micro-tool discovery and static site scaffolding.

Both tools are brand- and vertical-agnostic: ``brand_anchor``, ``social_hub``,
and target verticals are parameters on every call. No live deploy, domain
purchase, or spend happens here without an explicit human approval token/flag.
"""

from __future__ import annotations

import copy
import html as html_lib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as xml_escape

from .approval import require_human_approval
from .config import ROOT
from .microtool_catalog import (
    SCORING_WEIGHTS,
    TEMPLATES,
    TEMPLATES_BY_ID,
    clean_brand_anchor,
    clean_utm_source,
    normalize_tool_spec,
    slugify,
    title_case,
    utm_url,
)
from .microtool_content import (
    build_article_cluster,
    generate_seo_blog_cluster,
    plan_full_youtube_video,
)
from .strategy import StrategyError, _trim_chars

__all__ = [
    "discover_microtool_niches",
    "scaffold_microtool_site",
    "generate_seo_blog_cluster",
    "plan_full_youtube_video",
]

MAX_DISCOVER_COUNT = 24
MAX_VERTICALS = 12


# ---------------------------------------------------------------------------
# Discovery


def _normalize_verticals(target_verticals: Any) -> list[str]:
    if isinstance(target_verticals, str):
        raw_values = re.split(r"[,\n;]+", target_verticals)
    elif isinstance(target_verticals, (list, tuple)):
        raw_values = list(target_verticals)
    else:
        raise StrategyError(
            "invalid_input",
            "target_verticals must be a list of verticals or a comma-separated string.",
        )
    cleaned: list[str] = []
    seen: set[str] = set()
    for value in raw_values:
        text = re.sub(r"\s+", " ", str(value or "").strip()).strip(" .,;:-")
        if not text or not re.search(r"[A-Za-z0-9]", text):
            continue
        if len(text) > 60:
            raise StrategyError("invalid_input", f"Vertical {text[:40]!r}... is longer than 60 characters. Keep each vertical short.")
        key = text.lower()
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(text)
        if len(cleaned) >= MAX_VERTICALS:
            break
    if not cleaned:
        raise StrategyError(
            "invalid_input",
            "target_verticals needs at least one vertical, for example ['local services', 'software'].",
        )
    return cleaned


def _normalize_count(count: Any) -> int:
    if isinstance(count, bool):
        raise StrategyError("invalid_input", f"count must be a whole number from 1 to {MAX_DISCOVER_COUNT}.")
    try:
        number = float(count)
    except (TypeError, ValueError) as exc:
        raise StrategyError("invalid_input", f"count must be a whole number from 1 to {MAX_DISCOVER_COUNT}.") from exc
    if number != int(number) or int(number) < 1 or int(number) > MAX_DISCOVER_COUNT:
        raise StrategyError("invalid_input", f"count must be a whole number from 1 to {MAX_DISCOVER_COUNT}.")
    return int(number)


def _vertical_candidates(vertical: str) -> list[dict[str, Any]]:
    topic_title = title_case(vertical)
    topic_lower = vertical.lower()
    fields = {"Topic": topic_title, "topic_lower": topic_lower, "topic_title": topic_title}
    candidates: list[dict[str, Any]] = []
    for order, template in enumerate(TEMPLATES):
        scores = template["scores"]
        breakdown = {
            "zero_backend_fit": 100.0,
            "search_intent": float(scores["search_intent"]),
            "utility_clarity": float(scores["utility_clarity"]),
            "build_speed": float(scores["build_speed"]),
            "shareability": float(scores["shareability"]),
        }
        score = round(
            sum(breakdown[key] * weight for key, weight in SCORING_WEIGHTS.items()),
            1,
        )
        title = _trim_chars(re.sub(r"\s+", " ", template["pattern"].format(**fields)).strip(), 80)
        search = re.sub(r"\s+", " ", template["search"].format(**fields)).strip()
        candidates.append(
            {
                "template_id": template["id"],
                "type": template["kind"],
                "title": title,
                "slug": slugify(title, max_words=6, max_chars=60),
                "topic": topic_title,
                "topic_lower": topic_lower,
                "audience": re.sub(r"\s+", " ", template["audience"].format(**fields)).strip(),
                "pain": re.sub(r"\s+", " ", template["pain"].format(**fields)).strip(),
                "outcome": re.sub(r"\s+", " ", template["outcome"].format(**fields)).strip(),
                "search_intent": search,
                "target_keyword": search,
                "score": score,
                "score_breakdown": breakdown,
                "build_estimate_minutes": int(round(120 - scores["build_speed"] * 0.8)),
                "order": order,
            }
        )
    candidates.sort(key=lambda item: (-item["score"], item["order"]))
    return candidates


def discover_microtool_niches(brand_anchor: str, target_verticals: Any, count: int = 10) -> dict[str, Any]:
    """Score zero-backend, client-side utility ideas across the given verticals."""
    anchor = clean_brand_anchor(brand_anchor)
    verticals = _normalize_verticals(target_verticals)
    total = _normalize_count(count)

    per_vertical = [_vertical_candidates(vertical) for vertical in verticals]
    selected: list[tuple[int, dict[str, Any]]] = []
    pointers = [0] * len(per_vertical)
    while len(selected) < total:
        progressed = False
        for v_index, candidates in enumerate(per_vertical):
            if len(selected) >= total:
                break
            pointer = pointers[v_index]
            if pointer < len(candidates):
                selected.append((v_index, candidates[pointer]))
                pointers[v_index] += 1
                progressed = True
        if not progressed:
            break

    selected.sort(key=lambda item: (-item[1]["score"], item[0], item[1]["order"]))

    ideas: list[dict[str, Any]] = []
    for rank, (v_index, candidate) in enumerate(selected, start=1):
        vertical = verticals[v_index]
        slug = candidate["slug"]
        grid = [f"{candidate['topic_lower']} {candidate['type']}", candidate["search_intent"]]
        utm = clean_utm_source("", anchor, rank)
        ideas.append(
            {
                "rank": rank,
                "idea_id": f"micro-{slug}"[:64],
                "title": candidate["title"],
                "slug": slug,
                "type": candidate["type"],
                "template_id": candidate["template_id"],
                "topic": candidate["topic"],
                "vertical": vertical,
                "target_vertical": vertical,
                "brand_anchor": anchor,
                "audience": candidate["audience"],
                "pain": candidate["pain"],
                "outcome": candidate["outcome"],
                "search_intent": candidate["search_intent"],
                "target_keyword": candidate["target_keyword"],
                "funnel": {
                    "brand_anchor": anchor,
                    "entry": "search result, shared tool link, or short-form video CTA",
                    "tool_job": candidate["outcome"],
                    "cta_destination": "social_hub",
                    "path": f"{candidate['title']} result -> UTM-tagged CTA -> {anchor} social hub -> follow",
                    "why_it_funnels": (
                        f"The tool answers one real {vertical} question first, then earns the follow for {anchor} "
                        "with a single low-friction CTA."
                    ),
                },
                "zero_backend": True,
                "client_side_only": True,
                "deploy_target": f"https://{slug}.pages.dev",
                "suggested_subdomain": slug,
                "utm_source": utm,
                "tool_number": rank,
                "score": candidate["score"],
                "score_breakdown": candidate["score_breakdown"],
                "build_estimate_minutes": candidate["build_estimate_minutes"],
                "search_terms": list(dict.fromkeys(grid)),
            }
        )

    type_counts = {kind: sum(1 for idea in ideas if idea["type"] == kind) for kind in ("calculator", "converter", "generator", "checker")}
    return {
        "ok": True,
        "brand_anchor": anchor,
        "target_verticals": verticals,
        "count": len(ideas),
        "type_counts": type_counts,
        "scoring": {
            "model": "zero-backend client-side utility heuristic",
            "weights": dict(SCORING_WEIGHTS),
            "note": (
                "Scores rank template fit for prioritization. They are not search-volume, traffic, or revenue data."
            ),
        },
        "funnel_rule": (
            f"Each tool answers one audience question in the browser, then sends the result to {anchor}'s "
            "social hub with UTM-tagged CTA links. Never ship a detached tool with no funnel."
        ),
        "next_step": (
            "Pick the ideas that fit the brand. Gate the campaign idea with evaluate_idea, then pass each chosen "
            "idea to scaffold_microtool_site with brand_anchor and social_hub."
        ),
        "ideas": ideas,
    }


# ---------------------------------------------------------------------------
# Static assets (vanilla, no dependencies, no network)


SITE_CSS = """
:root { color-scheme: light; --bg:#f6f7f9; --ink:#111827; --muted:#4b5563; --card:#ffffff; --line:#e5e7eb; --accent:#0f766e; --accent-ink:#ffffff; --radius:14px; }
* { box-sizing: border-box; }
html { scroll-behavior: smooth; }
body { margin:0; font-family: system-ui, -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; color:var(--ink); background:var(--bg); line-height:1.55; }
.site-header, main, .site-footer { width:min(920px, 100% - 2rem); margin-inline:auto; }
.site-header { display:flex; justify-content:space-between; align-items:center; gap:1rem; padding:1rem 0; flex-wrap:wrap; }
.brand { font-weight:700; color:var(--ink); text-decoration:none; }
.brand-note { color:var(--muted); font-size:.9rem; }
.hero { padding:2rem 0 1rem; }
.eyebrow { text-transform:uppercase; letter-spacing:.08em; font-size:.78rem; font-weight:700; color:var(--accent); margin:0 0 .5rem; }
h1 { font-size:clamp(1.8rem, 4vw, 2.6rem); line-height:1.15; margin:0 0 .75rem; }
h2 { font-size:1.35rem; margin:2rem 0 .75rem; }
h3 { font-size:1.08rem; margin:1.4rem 0 .4rem; }
.lede { font-size:1.1rem; color:var(--ink); margin:0 0 .5rem; }
.pain { color:var(--muted); margin:0; }
.tool-card { background:var(--card); border:1px solid var(--line); border-radius:var(--radius); padding:1.25rem; margin:1.5rem 0; box-shadow:0 8px 24px rgb(15 23 42 / 6%); }
.form-grid { display:grid; gap:1rem; }
.field { display:grid; gap:.35rem; font-weight:600; font-size:.95rem; }
.field-label { color:var(--ink); }
.input-wrap { display:flex; align-items:center; border:1px solid var(--line); border-radius:10px; background:#fff; padding:0 .6rem; }
.input-wrap:focus-within { outline:2px solid var(--accent); outline-offset:1px; }
.input-wrap .prefix { color:var(--muted); }
input[type="number"], input[type="text"], select { width:100%; border:0; outline:0; padding:.65rem .2rem; font:inherit; color:var(--ink); background:transparent; }
select { border:1px solid var(--line); border-radius:10px; padding:.6rem; background:#fff; }
.button { appearance:none; border:0; border-radius:10px; background:var(--accent); color:var(--accent-ink); font:inherit; font-weight:700; padding:.7rem 1rem; cursor:pointer; text-decoration:none; display:inline-block; }
.button:hover { filter:brightness(1.08); }
.button:focus-visible { outline:3px solid #111827; outline-offset:2px; }
.button-secondary { background:#e5e7eb; color:#111827; }
.actions { display:flex; flex-wrap:wrap; gap:.6rem; margin-top:1rem; }
.actions .button { padding:.55rem .85rem; font-size:.92rem; }
.status { display:block; margin-top:.4rem; color:var(--muted); font-size:.85rem; min-height:1.2em; }
.result { margin-top:1rem; border:1px dashed var(--line); border-radius:10px; padding:1rem; background:#f9fafb; min-height:3.5rem; }
.result-placeholder, .result-note { color:var(--muted); margin:.25rem 0; }
.result-big { font-size:1.25rem; font-weight:700; margin:.2rem 0 .4rem; }
.result-list { display:grid; grid-template-columns:1fr auto; gap:.35rem 1rem; margin:0; }
.result-list dt { color:var(--muted); }
.result-list dd { margin:0; font-weight:700; }
.result-text { white-space:pre-wrap; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size:.9rem; margin:1rem 0 0; }
.check-list { display:grid; gap:.6rem; }
.check-item { display:flex; gap:.6rem; align-items:flex-start; padding:.55rem .65rem; border:1px solid var(--line); border-radius:10px; background:#fff; cursor:pointer; }
.check-item input { margin-top:.3rem; width:1.05rem; height:1.05rem; accent-color:var(--accent); }
.preview { margin:1.5rem 0; }
.preview img { width:100%; height:auto; border-radius:var(--radius); border:1px solid var(--line); display:block; }
figcaption { color:var(--muted); font-size:.88rem; margin-top:.5rem; }
.guides ul { padding-left:1.1rem; }
.guides li { margin:.4rem 0; }
.cta-card { background:var(--card); border:1px solid var(--line); border-radius:var(--radius); padding:1.25rem; margin:2rem 0; }
.cta-links { display:flex; flex-wrap:wrap; gap:.6rem; margin-top:.75rem; }
.site-footer { padding:1.5rem 0 2.5rem; color:var(--muted); font-size:.9rem; border-top:1px solid var(--line); margin-top:2rem; }
.site-footer a { color:var(--accent); }
.article { background:var(--card); border:1px solid var(--line); border-radius:var(--radius); padding:1.5rem; margin:1rem auto 2rem; }
.article h1 { font-size:clamp(1.6rem, 3.5vw, 2.2rem); }
.article p, .article li { color:#1f2937; }
.article a { color:var(--accent); }
@media (min-width: 720px) { .form-grid { grid-template-columns: 1fr 1fr; } .form-grid .button { align-self:end; justify-self:start; } }
""".strip() + "\n"


APP_JS = r"""
(function () {
  "use strict";
  var root = document.getElementById("tool");
  var dataEl = document.getElementById("tool-config");
  if (!root || !dataEl) { return; }
  var config = {};
  try { config = JSON.parse(dataEl.textContent || "{}"); } catch (err) { config = {}; }
  var app = config.app || {};
  var utm = config.utm || {};

  function node(tag, className, text) {
    var el = document.createElement(tag);
    if (className) { el.className = className; }
    if (text !== undefined && text !== null) { el.textContent = String(text); }
    return el;
  }
  function fmt(value) {
    var number = Number(value);
    if (!isFinite(number)) { number = 0; }
    return new Intl.NumberFormat("en-US", { maximumFractionDigits: 2, minimumFractionDigits: 0 }).format(number);
  }
  function money(value) {
    var number = Number(value);
    if (!isFinite(number)) { number = 0; }
    return (number < 0 ? "-$" : "$") + fmt(Math.abs(number));
  }
  function fieldWrap(labelText, control) {
    var label = node("label", "field");
    label.appendChild(node("span", "field-label", labelText));
    label.appendChild(control);
    return label;
  }
  function numberInput(field) {
    var wrap = node("div", "input-wrap");
    if (field.prefix) { wrap.appendChild(node("span", "prefix", field.prefix)); }
    var input = document.createElement("input");
    input.type = "number";
    input.id = "f-" + field.id;
    input.inputMode = "decimal";
    input.step = "any";
    input.min = "0";
    input.value = field.default !== undefined ? String(field.default) : "0";
    wrap.appendChild(input);
    return wrap;
  }
  function readNumber(id) {
    var input = document.getElementById(id);
    var value = input ? parseFloat(input.value) : 0;
    return isFinite(value) ? value : 0;
  }
  function fallbackCopy(text) {
    var area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    try { document.execCommand("copy"); } catch (err) {}
    document.body.removeChild(area);
  }
  function copyText(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(text).catch(function () { fallbackCopy(text); });
    }
    fallbackCopy(text);
    return Promise.resolve();
  }
  function shareLink() {
    var url = new URL(window.location.href);
    url.search = "";
    url.hash = "";
    if (utm.source) { url.searchParams.set("utm_source", utm.source); }
    if (utm.medium) { url.searchParams.set("utm_medium", utm.medium); }
    if (utm.campaign) { url.searchParams.set("utm_campaign", utm.campaign); }
    url.searchParams.set("utm_content", "shared_result");
    return url.toString();
  }
  function addActions(container, getText) {
    var actions = node("div", "actions");
    var status = node("span", "status", "");
    status.setAttribute("role", "status");
    var copyBtn = node("button", "button", "Copy result");
    copyBtn.type = "button";
    copyBtn.addEventListener("click", function () {
      copyText(getText()).then(function () { status.textContent = "Copied."; });
    });
    var shareBtn = node("button", "button button-secondary", "Copy share link");
    shareBtn.type = "button";
    shareBtn.addEventListener("click", function () {
      copyText(shareLink()).then(function () { status.textContent = "Share link copied with UTM tags."; });
    });
    actions.appendChild(copyBtn);
    actions.appendChild(shareBtn);
    container.appendChild(actions);
    container.appendChild(status);
  }

  function renderCalculator() {
    var form = node("div", "form-grid");
    (app.fields || []).forEach(function (field) {
      form.appendChild(fieldWrap(field.label, numberInput(field)));
    });
    var button = node("button", "button", "Calculate");
    button.type = "button";
    var result = node("div", "result");
    result.setAttribute("aria-live", "polite");
    function compute() {
      var current = readNumber("f-current");
      var replacement = readNumber("f-new");
      var oneTime = readNumber("f-onetime");
      result.textContent = "";
      if (current === 0 && replacement === 0 && oneTime === 0) {
        result.appendChild(node("p", "result-placeholder", "Enter your numbers, then press Calculate."));
        return;
      }
      var monthly = current - replacement;
      var yearly = monthly * 12;
      var list = node("dl", "result-list");
      function row(label, value) {
        list.appendChild(node("dt", "", label));
        list.appendChild(node("dd", "", value));
      }
      row("Monthly difference", money(monthly));
      row("Yearly difference", money(yearly));
      if (monthly > 0 && oneTime > 0) { row("Payback time", fmt(oneTime / monthly) + " months"); }
      else if (monthly > 0) { row("Payback time", "No payback wait"); }
      else { row("Payback time", "Not recovered at these numbers"); }
      result.appendChild(list);
    }
    button.addEventListener("click", compute);
    form.appendChild(button);
    root.appendChild(form);
    root.appendChild(result);
    compute();
    addActions(root, function () { return (result.innerText || result.textContent || "").trim(); });
  }

  function renderConverter() {
    var units = app.units || [];
    var form = node("div", "form-grid");
    form.appendChild(fieldWrap("Value", numberInput({ id: "value", default: 1 })));
    function makeSelect(id, defaultIndex) {
      var sel = document.createElement("select");
      sel.id = id;
      units.forEach(function (unit, index) {
        var opt = document.createElement("option");
        opt.value = String(index);
        opt.textContent = unit.label;
        sel.appendChild(opt);
      });
      sel.value = String(defaultIndex !== undefined ? defaultIndex : 0);
      return sel;
    }
    var fromSel = makeSelect("f-from", app.default_from || 0);
    var toSel = makeSelect("f-to", app.default_to !== undefined ? app.default_to : 1);
    form.appendChild(fieldWrap("From", fromSel));
    form.appendChild(fieldWrap("To", toSel));
    var swap = node("button", "button button-secondary", "Swap units");
    swap.type = "button";
    swap.addEventListener("click", function () {
      var tmp = fromSel.value;
      fromSel.value = toSel.value;
      toSel.value = tmp;
      compute();
    });
    var result = node("div", "result");
    result.setAttribute("aria-live", "polite");
    function compute() {
      var value = readNumber("f-value");
      var fromUnit = units[parseInt(fromSel.value, 10)] || units[0];
      var toUnit = units[parseInt(toSel.value, 10)] || units[0];
      if (!fromUnit || !toUnit) { return; }
      var converted = value * fromUnit.factor / toUnit.factor;
      result.textContent = "";
      result.appendChild(node("p", "result-big", fmt(value) + " " + fromUnit.label.toLowerCase() + " = " + fmt(converted) + " " + toUnit.label.toLowerCase()));
      result.appendChild(node("p", "result-note", "Conversion runs in your browser. Nothing is uploaded."));
    }
    [fromSel, toSel].forEach(function (sel) { sel.addEventListener("change", compute); });
    var valueInput = document.getElementById("f-value");
    if (valueInput) { valueInput.addEventListener("input", compute); }
    form.appendChild(swap);
    root.appendChild(form);
    root.appendChild(result);
    if (units.some(function (unit) { return /hour/i.test(unit.label); })) {
      root.appendChild(node("p", "result-note", "Rates use 8-hour days, 40-hour weeks, and 173 work hours per month."));
    }
    compute();
    addActions(root, function () { return (result.innerText || result.textContent || "").trim(); });
  }

  function renderGenerator() {
    var fields = app.fields || [];
    var form = node("div", "form-grid");
    var inputs = {};
    fields.forEach(function (field) {
      var input = document.createElement("input");
      input.type = "text";
      input.id = "f-" + field.id;
      if (field.placeholder) { input.placeholder = field.placeholder; }
      inputs[field.id] = input;
      form.appendChild(fieldWrap(field.label, input));
    });
    var fallbacks = { name: "your project", goal: "your main outcome", budget: "your budget cap", deadline: "your target date" };
    var output = document.createElement("pre");
    output.className = "result result-text";
    output.setAttribute("aria-live", "polite");
    function generate() {
      var values = {};
      Object.keys(inputs).forEach(function (key) { values[key] = inputs[key].value.trim(); });
      output.textContent = String(app.template || "").replace(/\{(\w+)\}/g, function (match, key) {
        if (values[key]) { return values[key]; }
        if (fallbacks[key]) { return fallbacks[key]; }
        return match;
      });
    }
    var button = node("button", "button", "Generate");
    button.type = "button";
    button.addEventListener("click", generate);
    form.appendChild(button);
    root.appendChild(form);
    root.appendChild(output);
    generate();
    addActions(root, function () { return output.textContent || ""; });
  }

  function renderChecker() {
    var checks = app.checks || [];
    var list = node("div", "check-list");
    var boxes = [];
    checks.forEach(function (check) {
      var label = node("label", "check-item");
      var input = document.createElement("input");
      input.type = "checkbox";
      input.id = "f-" + check.id;
      input.value = check.id;
      boxes.push({ input: input, label: check.label });
      label.appendChild(input);
      label.appendChild(node("span", "", check.label));
      list.appendChild(label);
    });
    var button = node("button", "button", "Check my answers");
    button.type = "button";
    var result = node("div", "result");
    result.setAttribute("aria-live", "polite");
    function check() {
      var done = boxes.filter(function (item) { return item.input.checked; });
      var missing = boxes.filter(function (item) { return !item.input.checked; });
      result.textContent = "";
      result.appendChild(node("p", "result-big", done.length + " of " + boxes.length + " checks passed"));
      if (missing.length === 0) {
        result.appendChild(node("p", "result-note", "Looks ready. Review once more before you send it."));
      } else {
        result.appendChild(node("p", "result-note", "Still open:"));
        var ul = document.createElement("ul");
        missing.forEach(function (item) { ul.appendChild(node("li", "", item.label)); });
        result.appendChild(ul);
      }
    }
    button.addEventListener("click", check);
    root.appendChild(list);
    root.appendChild(button);
    root.appendChild(result);
    check();
    addActions(root, function () { return (result.innerText || result.textContent || "").trim(); });
  }

  var kind = app.kind;
  if (kind === "calculator") { renderCalculator(); }
  else if (kind === "converter") { renderConverter(); }
  else if (kind === "generator") { renderGenerator(); }
  else if (kind === "checker") { renderChecker(); }
  else { root.appendChild(node("p", "result-note", "This tool configuration is not supported yet.")); }
})();
""".strip() + "\n"


# ---------------------------------------------------------------------------
# Scaffold helpers


def _json_script(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False).replace("</", "<\\/")


def _esc(value: Any) -> str:
    return html_lib.escape(str(value), quote=True)


def _indefinite_article(phrase: str) -> str:
    """Return 'an' before a vowel letter, else 'a'. Simple letter rule for generated copy."""
    word = re.sub(r"^[^A-Za-z0-9]+", "", str(phrase or "")).strip()
    return "an" if word[:1].lower() in "aeiou" else "a"


def _scaffold_keywords(tool: dict[str, Any]) -> list[str]:
    topic = tool["topic_lower"]
    kind = tool["type"]
    article = _indefinite_article(topic)
    if kind == "calculator":
        derived = [f"{topic} {kind}", f"how to estimate {topic} costs", f"{topic} cost checklist"]
    elif kind == "converter":
        derived = [f"{topic} {kind}", f"how to convert {topic} measurements", f"{topic} conversion guide"]
    elif kind == "generator":
        derived = [f"{topic} {kind}", f"how to write {article} {topic} plan", f"{topic} checklist"]
    else:
        derived = [f"{topic} {kind}", f"how to check {article} {topic} quote", f"{topic} checklist"]
    seeds = list(tool["keywords"]) if tool.get("keywords_custom") else []
    merged: list[str] = []
    for item in seeds + derived:
        cleaned = re.sub(r"\s+", " ", str(item or "").strip()).lower()
        if cleaned and cleaned not in merged:
            merged.append(cleaned)
    return merged[:3]


def _hub_cta_label(entry: dict[str, str], brand_anchor: str) -> str:
    platform = entry["platform"]
    labels = {
        "website": "Visit website",
        "hub": f"Open {brand_anchor}'s hub",
        "instagram": "Follow on Instagram",
        "tiktok": "Follow on TikTok",
        "youtube": "Subscribe on YouTube",
        "youtube_shorts": "Subscribe on YouTube",
        "x": "Follow on X",
        "github": "See GitHub",
        "facebook": "Follow on Facebook",
        "linkedin": "Connect on LinkedIn",
        "threads": "Follow on Threads",
        "twitch": "Watch on Twitch",
    }
    return labels.get(platform, f"Open {entry['label']}")


def _preview_svg(alt_text: str) -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 360" width="640" height="360" role="img" '
        f'aria-label="{_esc(alt_text)}">\n'
        f"  <title>{html_lib.escape(alt_text, quote=False)}</title>\n"
        "  <defs>\n"
        '    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">\n'
        '      <stop offset="0%" stop-color="#0f172a"/>\n'
        '      <stop offset="100%" stop-color="#134e4a"/>\n'
        "    </linearGradient>\n"
        "  </defs>\n"
        '  <rect width="640" height="360" rx="24" fill="url(#bg)"/>\n'
        '  <rect x="36" y="40" width="230" height="280" rx="18" fill="#f8fafc" opacity="0.96"/>\n'
        '  <rect x="60" y="72" width="120" height="12" rx="6" fill="#0f766e"/>\n'
        '  <rect x="60" y="104" width="180" height="34" rx="10" fill="#e2e8f0"/>\n'
        '  <rect x="60" y="152" width="180" height="34" rx="10" fill="#e2e8f0"/>\n'
        '  <rect x="60" y="200" width="180" height="34" rx="10" fill="#e2e8f0"/>\n'
        '  <rect x="60" y="262" width="110" height="34" rx="10" fill="#0f766e"/>\n'
        '  <rect x="300" y="40" width="304" height="280" rx="18" fill="#ffffff" opacity="0.96"/>\n'
        '  <rect x="328" y="76" width="150" height="14" rx="7" fill="#94a3b8"/>\n'
        '  <rect x="328" y="116" width="230" height="46" rx="12" fill="#ccfbf1"/>\n'
        '  <rect x="328" y="186" width="180" height="12" rx="6" fill="#cbd5e1"/>\n'
        '  <rect x="328" y="214" width="210" height="12" rx="6" fill="#cbd5e1"/>\n'
        '  <rect x="328" y="264" width="130" height="30" rx="10" fill="#0f766e"/>\n'
        "</svg>\n"
    )


def _write_text(path: Path, content: str) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    except OSError as exc:
        raise StrategyError("write_failed", f"Could not write {path}: {exc}") from exc


def _sitemap_xml(urls: list[dict[str, str]]) -> str:
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]
    for item in urls:
        lines.extend(
            [
                "  <url>",
                f"    <loc>{xml_escape(item['loc'])}</loc>",
                f"    <lastmod>{xml_escape(item['lastmod'])}</lastmod>",
                "  </url>",
            ]
        )
    lines.append("</urlset>")
    return "\n".join(lines) + "\n"


def _index_html(
    tool: dict[str, Any],
    *,
    page_title: str,
    meta_description: str,
    json_ld: dict[str, Any],
    articles: list[dict[str, Any]],
    cta_links: list[dict[str, str]],
    alt_text: str,
    brand_url: str,
) -> str:
    anchor = tool["brand_anchor"]
    slug = tool["slug"]
    utm = tool["utm_source"]
    header_href = utm_url(brand_url, utm_source=utm, utm_medium="microtool", utm_campaign=slug, utm_content="header")
    footer_href = utm_url(brand_url, utm_source=utm, utm_medium="microtool", utm_campaign=slug, utm_content="footer")
    guide_items = "\n".join(
        f'        <li><a href="blog/{_esc(article["slug"])}.html">{_esc(article["title"])}</a> — '
        f'{_esc(_trim_chars(tool["outcome"], 110))}</li>'
        for article in articles
    )
    hub_buttons = "\n".join(
        f'        <a class="button{" button-secondary" if index else ""}" href="{_esc(link["url"])}" '
        f'data-utm-content="{_esc(link["utm_content"])}">{_esc(link["label"])}</a>'
        for index, link in enumerate(cta_links)
    )
    config_json = _json_script(
        {
            "app": tool["app"],
            "utm": {"source": utm, "medium": "microtool", "campaign": slug},
            "slug": slug,
        }
    )
    meta_desc = _esc(meta_description)
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{_esc(page_title)}</title>
  <meta name="description" content="{meta_desc}">
  <meta name="built-by" content="{_esc(anchor)}">
  <meta name="author" content="{_esc(anchor)}">
  <meta name="robots" content="index,follow">
  <link rel="canonical" href="{_esc(tool['site_url'])}/">
  <meta property="og:type" content="website">
  <meta property="og:title" content="{_esc(page_title)}">
  <meta property="og:description" content="{meta_desc}">
  <meta property="og:url" content="{_esc(tool['site_url'])}/">
  <link rel="stylesheet" href="styles.css">
  <script type="application/ld+json">{_json_script(json_ld)}</script>
</head>
<body>
  <header class="site-header">
    <a class="brand" href="{_esc(header_href)}">{_esc(anchor)}</a>
    <span class="brand-note">Free browser tool · No signup</span>
  </header>
  <main>
    <section class="hero">
      <p class="eyebrow">Free browser tool · No signup</p>
      <h1>{_esc(tool['title'])}</h1>
      <p class="lede">{_esc(tool['outcome'])}</p>
      <p class="pain">{_esc(tool['pain'])}</p>
    </section>
    <section class="tool-card" aria-label="{_esc(tool['title'])}">
      <noscript><p class="result-note">This tool runs in your browser and needs JavaScript. Enable JavaScript to use it.</p></noscript>
      <div id="tool"></div>
    </section>
    <figure class="preview">
      <img src="assets/tool-preview.svg" alt="{_esc(alt_text)}" width="640" height="360" loading="lazy">
      <figcaption>How the {_esc(tool['type'])} looks: one short form, one clear result.</figcaption>
    </figure>
    <section class="steps">
      <h2>How it works</h2>
      <ol>
        <li>Open the page. Nothing to install and no account to create.</li>
        <li>Enter your own numbers or tick the checks that apply to you.</li>
        <li>Read the result, copy it, and share the link. Everything stays in your browser.</li>
      </ol>
    </section>
    <section class="guides" aria-labelledby="guides-title">
      <h2 id="guides-title">Guides</h2>
      <ul>
{guide_items}
      </ul>
    </section>
    <section class="cta-card" aria-labelledby="cta-title">
      <h2 id="cta-title">Built by {_esc(anchor)}</h2>
      <p>{_esc(tool['outcome'])} If this saved you time, follow {_esc(anchor)} for more free tools and breakdowns.</p>
      <div class="cta-links">
{hub_buttons}
      </div>
    </section>
  </main>
  <footer class="site-footer">
    <p>Free {_esc(tool['type'])} built by {_esc(anchor)}. No signup. No server-side storage. <a href="{_esc(footer_href)}">More from {_esc(anchor)}</a></p>
  </footer>
  <script id="tool-config" type="application/json">{config_json}</script>
  <script src="app.js" defer></script>
</body>
</html>
"""


def _blog_html(tool: dict[str, Any], article: dict[str, Any]) -> str:
    anchor = tool["brand_anchor"]
    utm = tool["utm_source"]
    slug = tool["slug"]
    article_slug = article["slug"]
    tool_link = utm_url(f"{tool['site_url']}/", utm_source=utm, utm_medium="blog", utm_campaign=article_slug, utm_content="footer_tool")
    hub_links = " ".join(
        f'<a href="{_esc(utm_url(entry["url"], utm_source=utm, utm_medium="blog", utm_campaign=article_slug, utm_content="footer_" + entry["platform"]))}">{_esc(_hub_cta_label(entry, anchor))}</a>'
        for entry in tool.get("social_hub") or []
    )
    title_tag = _trim_chars(f"{article['title']} | {anchor}", 70)
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{_esc(title_tag)}</title>
  <meta name="description" content="{_esc(article['meta_description'])}">
  <meta name="built-by" content="{_esc(anchor)}">
  <meta name="author" content="{_esc(anchor)}">
  <link rel="canonical" href="{_esc(article['url'])}">
  <meta property="og:type" content="article">
  <meta property="og:title" content="{_esc(article['title'])}">
  <meta property="og:description" content="{_esc(article['meta_description'])}">
  <meta property="og:url" content="{_esc(article['url'])}">
  <link rel="stylesheet" href="../styles.css">
  <script type="application/ld+json">{_json_script(article['article_schema'])}</script>
  <script type="application/ld+json">{_json_script(article['faq_schema'])}</script>
</head>
<body>
  <header class="site-header">
    <a class="brand" href="../index.html">← {_esc(tool['title'])}</a>
    <span class="brand-note">Built by {_esc(anchor)}</span>
  </header>
  <main class="article">
{article['html']}
  </main>
  <footer class="site-footer">
    <p>Written by {_esc(anchor)}. Try <a href="{_esc(tool_link)}">{_esc(tool['title'])}</a> in your browser, free.</p>
    <p>{hub_links}</p>
  </footer>
</body>
</html>
"""


def scaffold_microtool_site(
    niche_spec: Any,
    brand_anchor: str,
    social_hub: Any,
    out_dir: str = "spawned_sites",
    *,
    apply: bool = False,
    buy_domain: bool = False,
    domain: str = "",
    sibling_tools: Any = None,
    creator_type: str = "",
    utm_source: str = "",
    tool_number: int | None = None,
    approval_token: str = "",
    approved: bool = False,
) -> dict[str, Any]:
    """Write a deploy-ready static micro-tool bundle with 3 SEO posts and entity hygiene."""
    if isinstance(niche_spec, dict):
        base_spec = copy.deepcopy(niche_spec)
    elif isinstance(niche_spec, str):
        base_spec = {"title": niche_spec}
    else:
        raise StrategyError(
            "invalid_input",
            "niche_spec must be an idea object from discover_microtool_niches or a tool title string.",
        )
    if creator_type:
        base_spec["creator_type"] = creator_type
    if tool_number is not None:
        base_spec["tool_number"] = tool_number
    if sibling_tools is not None:
        base_spec["sibling_tools"] = list(sibling_tools) if isinstance(sibling_tools, (list, tuple)) else [sibling_tools]

    tool = normalize_tool_spec(
        base_spec,
        brand_anchor,
        social_hub=social_hub,
        utm_source=utm_source,
        tool_number=tool_number,
    )
    if not tool["social_hub"]:
        raise StrategyError(
            "invalid_input",
            "social_hub is required. Pass a URL or an object of platform handles/URLs so CTA links funnel back to the brand.",
        )
    anchor = tool["brand_anchor"]
    slug = tool["slug"]

    out_path = Path(out_dir).expanduser()
    if not out_path.is_absolute():
        out_path = ROOT / out_path
    site_dir = out_path / slug

    deploy: dict[str, Any] = {
        "requested": False,
        "approved": False,
        "target": f"{slug}.pages.dev",
        "status": "local_build_only",
        "live_calls_made": 0,
        "note": "apply=false: local bundle only. No production deploy was attempted.",
    }
    if apply:
        receipt = require_human_approval(
            "pages.dev production deploy",
            spend_usd=None,
            approval_token=approval_token,
            approved=approved,
            details={"target": f"{slug}.pages.dev", "out_dir": str(site_dir)},
        )
        deploy = {
            "requested": True,
            "approved": True,
            "approval": receipt,
            "target": f"{slug}.pages.dev",
            "project_name": slug,
            "status": "approved_not_deployed",
            "live_calls_made": 0,
            "command_hint": f"npx wrangler pages deploy {site_dir} --project-name {slug}",
            "note": "Human approval recorded. This tool does not call Cloudflare or wrangler; run the deploy command yourself.",
        }

    domain_purchase: dict[str, Any] = {"requested": False, "status": "not_requested"}
    if buy_domain:
        target_domain = re.sub(r"\s+", "", str(domain or "")).lower().strip(".") or f"{slug}.com"
        if not re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,251}\.[a-z]{2,24}", target_domain):
            raise StrategyError("invalid_input", "domain must be a valid domain name, for example mytool.com.")
        receipt = require_human_approval(
            "domain purchase",
            spend_usd=None,
            approval_token=approval_token,
            approved=approved,
            details={"domain": target_domain},
        )
        domain_purchase = {
            "requested": True,
            "approved": True,
            "approval": receipt,
            "domain": target_domain,
            "status": "approved_not_purchased",
            "live_calls_made": 0,
            "note": "Human approval recorded. No registrar API call was made; buy the domain through your registrar.",
        }

    utm = tool["utm_source"]
    site_url = tool["site_url"]
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    cluster_keywords = _scaffold_keywords(tool)
    articles = build_article_cluster(tool, cluster_keywords, sibling_tools=tool.get("sibling_tools"), brand_anchor=anchor)

    page_title = _trim_chars(f"{tool['title']} | {anchor}", 60)
    meta_description = _trim_chars(f"{tool['outcome']} Free, private, and runs in your browser.", 155)
    alt_text = f"UI preview of the {tool['type']} form and result card — built by {anchor}"

    creator_block: dict[str, Any] = {"@type": tool["creator_type"], "name": anchor}
    if tool["brand_same_as"]:
        creator_block["sameAs"] = list(tool["brand_same_as"])
    if tool["brand_url"]:
        creator_block["url"] = tool["brand_url"]
    json_ld = {
        "@context": "https://schema.org",
        "@type": "WebApplication",
        "name": tool["title"],
        "url": f"{site_url}/",
        "description": meta_description,
        "applicationCategory": "UtilitiesApplication",
        "operatingSystem": "Any modern browser",
        "browserRequirements": "Requires JavaScript",
        "isAccessibleForFree": True,
        "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"},
        "creator": creator_block,
        "keywords": ", ".join(tool["keywords"]),
    }

    cta_links = [
        {
            "platform": entry["platform"],
            "label": _hub_cta_label(entry, anchor),
            "url": utm_url(entry["url"], utm_source=utm, utm_medium="microtool", utm_campaign=slug, utm_content=f"cta_{entry['platform']}"),
            "utm_content": f"cta_{entry['platform']}",
        }
        for entry in tool["social_hub"]
    ]

    sitemap_urls = [{"loc": f"{site_url}/", "lastmod": today}] + [
        {"loc": f"{site_url}/blog/{article['slug']}.html", "lastmod": today} for article in articles
    ]

    files: dict[str, str] = {
        "index.html": _index_html(
            tool,
            page_title=page_title,
            meta_description=meta_description,
            json_ld=json_ld,
            articles=articles,
            cta_links=cta_links,
            alt_text=alt_text,
            brand_url=tool["brand_url"],
        ),
        "styles.css": SITE_CSS,
        "app.js": APP_JS,
        "robots.txt": f"User-agent: *\nAllow: /\nSitemap: {site_url}/sitemap.xml\n",
        "sitemap.xml": _sitemap_xml(sitemap_urls),
        "_headers": f"/*\n  X-Built-By: {anchor}\n  X-Content-Type-Options: nosniff\n  Referrer-Policy: strict-origin-when-cross-origin\n",
        "assets/tool-preview.svg": _preview_svg(alt_text),
    }
    for article in articles:
        files[f"blog/{article['slug']}.html"] = _blog_html(tool, article)

    for relative, content in files.items():
        _write_text(site_dir / relative, content)

    return {
        "ok": True,
        "brand_anchor": anchor,
        "tool": {
            "title": tool["title"],
            "slug": slug,
            "type": tool["type"],
            "template_id": tool["template_id"],
            "topic": tool["topic"],
            "pain": tool["pain"],
            "outcome": tool["outcome"],
            "audience": tool["audience"],
            "keywords": tool["keywords"],
            "primary_keyword": tool["primary_keyword"],
            "utm_source": utm,
            "site_url": site_url,
            "creator_type": tool["creator_type"],
        },
        "social_hub": tool["social_hub"],
        "out_dir": str(site_dir),
        "files": sorted(files.keys()),
        "site_url": site_url,
        "seo": {
            "title": page_title,
            "meta_description": meta_description,
            "primary_keyword": tool["primary_keyword"],
            "keywords": tool["keywords"],
        },
        "utm": {"source": utm, "medium": "microtool", "campaign": slug, "example_cta": cta_links[0]["url"]},
        "cta_links": cta_links,
        "json_ld": json_ld,
        "sitemap": {"file": "sitemap.xml", "lastmod": today, "urls": sitemap_urls},
        "posts": [
            {
                "title": article["title"],
                "slug": article["slug"],
                "url": article["url"],
                "file": article["file"],
                "word_count": article["word_count"],
                "min_word_count": article["min_word_count"],
            }
            for article in articles
        ],
        "alt_texts": [alt_text],
        "entity": {
            "creator": creator_block,
            "meta_tag": f'<meta name="built-by" content="{anchor}">',
            "http_header": f"X-Built-By: {anchor}",
            "utm_source": utm,
        },
        "deploy": deploy,
        "domain_purchase": domain_purchase,
        "simulated": True,
        "live_calls_made": 0,
        "audit_command": f"python scripts/audit_campaign_bundle.py --sites-dir {out_path}",
        "next_steps": [
            "Run scripts/audit_campaign_bundle.py to verify sitemap, JSON-LD, alt text, and CTA parity.",
            "Preview index.html locally, then deploy the folder to Cloudflare Pages or any static host.",
            "Gate the promo idea with evaluate_idea, then write the video prompts and posts that point at this tool.",
            "Production deploys and domain purchases need an explicit human approval token/flag.",
        ],
    }
