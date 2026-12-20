"""Long-form content builders: SEO blog clusters and full YouTube video plans.

Both tools accept a brand anchor and a tool spec at call time. Nothing here is
tied to a single client, vertical, or platform account.
"""

from __future__ import annotations

import copy
import html
import json
import re
from typing import Any
from urllib.parse import urlparse

from .microtool_catalog import (
    normalize_tool_spec,
    slugify,
    title_case,
    utm_url,
)
from .strategy import StrategyError, _trim_chars

ARTICLE_MIN_WORDS = 1200

TITLE_SUFFIXES = (
    "A Clear, No-Signup Guide",
    "Straight Answer and Checklist",
    "How to Decide Without Guesswork",
)

YOUTUBE_ANGLE_ALIASES = {
    "problem_solution": "problem_solution",
    "problem": "problem_solution",
    "problem_solution_walkthrough": "problem_solution",
    "tutorial": "tutorial",
    "how_to": "tutorial",
    "howto": "tutorial",
    "walkthrough": "tutorial",
    "step_by_step": "tutorial",
    "demo": "demo",
    "demonstration": "demo",
    "before_after": "before_after",
    "beforeafter": "before_after",
    "transformation": "before_after",
    "contrarian": "contrarian",
    "myth": "contrarian",
    "teardown": "contrarian",
    "mistake": "mistake",
    "mistakes": "mistake",
    "autopsy": "mistake",
}
YOUTUBE_ANGLE_LABELS = {
    "problem_solution": "Problem → Solution Walkthrough",
    "tutorial": "Step-by-Step Tutorial",
    "demo": "Live Tool Demo",
    "before_after": "Before/After Comparison",
    "contrarian": "Contrarian Teardown",
    "mistake": "Mistake Autopsy",
}


def word_count(text: str) -> int:
    return len(re.findall(r"[A-Za-z0-9]+(?:['’-][A-Za-z0-9]+)*", text or ""))


def normalize_target_keywords(target_keywords: Any) -> list[str]:
    if isinstance(target_keywords, str):
        raw_values = [part for part in re.split(r"[,\n]+", target_keywords)]
    elif isinstance(target_keywords, list):
        raw_values = target_keywords
    else:
        raise StrategyError("invalid_input", "target_keywords must be a list of keywords or a comma-separated string.")
    cleaned: list[str] = []
    seen: set[str] = set()
    for value in raw_values:
        text = re.sub(r"\s+", " ", str(value or "").strip()).strip(" .,;:-")
        if not text:
            continue
        if not re.search(r"[A-Za-z0-9]", text):
            continue
        if len(text) > 80:
            raise StrategyError("invalid_input", f"Keyword {text[:40]!r}... is longer than 80 characters. Use a real search phrase.")
        key = text.lower()
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(key)
        if len(cleaned) >= 10:
            break
    if not cleaned:
        raise StrategyError("invalid_input", "target_keywords needs at least one non-empty search phrase.")
    return cleaned


# ---------------------------------------------------------------------------
# Markdown to HTML


def _inline(text: str) -> str:
    escaped = html.escape(text, quote=False)

    def repl_link(match: re.Match[str]) -> str:
        label = match.group(1)
        url = match.group(2).replace("&amp;", "&")
        return f'<a href="{html.escape(url, quote=True)}">{label}</a>'

    escaped = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", repl_link, escaped)
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escaped)
    return escaped


def markdown_to_html(markdown: str) -> str:
    """Small, safe Markdown renderer for headings, paragraphs, lists, links, and bold."""
    parts: list[str] = []
    in_list = False

    def close_list() -> None:
        nonlocal in_list
        if in_list:
            parts.append("</ul>")
            in_list = False

    for raw_line in (markdown or "").splitlines():
        line = raw_line.rstrip()
        if not line.strip():
            close_list()
            continue
        if line.startswith("### "):
            close_list()
            parts.append(f"<h3>{_inline(line[4:])}</h3>")
        elif line.startswith("## "):
            close_list()
            parts.append(f"<h2>{_inline(line[3:])}</h2>")
        elif line.startswith("# "):
            close_list()
            parts.append(f"<h1>{_inline(line[2:])}</h1>")
        elif line.startswith("- "):
            if not in_list:
                parts.append("<ul>")
                in_list = True
            parts.append(f"<li>{_inline(line[2:])}</li>")
        else:
            close_list()
            parts.append(f"<p>{_inline(line)}</p>")
    close_list()
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# SEO blog cluster


def _article_title(keyword: str, index: int) -> str:
    kw_title = title_case(keyword)
    suffix = TITLE_SUFFIXES[index % len(TITLE_SUFFIXES)]
    candidate = f"{kw_title}: {suffix}"
    if len(candidate) <= 60 and keyword.lower() in candidate.lower():
        return candidate
    trimmed = _trim_chars(kw_title, 60)
    if keyword.lower() in trimmed.lower():
        return trimmed
    return _trim_chars(keyword, 60)


def _meta_description(keyword: str, tool: dict[str, Any]) -> str:
    outcome = tool["outcome"].rstrip(".")
    text = f"{title_case(keyword)}: {outcome}. Plain-English steps, a checklist, and mistakes to avoid."
    return _trim_chars(text, 155)


def _sibling_links(sibling_tools: Any, *, utm_source: str, article_slug: str) -> list[dict[str, str]]:
    if not isinstance(sibling_tools, (list, tuple)):
        return []
    links: list[dict[str, str]] = []
    for item in sibling_tools:
        title = ""
        base_url = ""
        if isinstance(item, dict):
            raw_slug = str(item.get("slug") or "").strip()
            title = re.sub(r"\s+", " ", str(item.get("title") or item.get("name") or "")).strip()
            base_url = str(item.get("site_url") or item.get("url") or item.get("deploy_target") or "").strip()
            if not base_url and raw_slug:
                base_url = f"https://{slugify(raw_slug, max_words=6, max_chars=60)}.pages.dev/"
            if not title and raw_slug:
                title = title_case(raw_slug.replace("-", " "))
        elif isinstance(item, str):
            raw = item.strip()
            if not raw:
                continue
            if re.match(r"^https?://", raw, re.I):
                base_url = raw
                host = (urlparse(raw).hostname or "tool").split(".")[0]
                title = title_case(host.replace("-", " "))
            elif re.search(r"[.\/]", raw) and " " not in raw:
                base_url = "https://" + raw.lstrip("/")
                host = (urlparse(base_url).hostname or "tool").split(".")[0]
                title = title_case(host.replace("-", " "))
            else:
                slug_value = slugify(raw, max_words=6, max_chars=60)
                base_url = f"https://{slug_value}.pages.dev/"
                title = title_case(raw.replace("-", " ").replace("_", " "))
        else:
            continue
        if not base_url:
            continue
        if not base_url.startswith(("http://", "https://")):
            base_url = "https://" + base_url.lstrip("/")
        url = utm_url(
            base_url,
            utm_source=utm_source,
            utm_medium="blog",
            utm_campaign=article_slug,
            utm_content="sibling_tool",
        )
        if any(link["url"] == url for link in links):
            continue
        links.append(
            {
                "label": _trim_chars(title or "Related tool", 80),
                "url": url,
                "kind": "sibling_tool",
                "description": "A related tool from the same network.",
            }
        )
        if len(links) >= 6:
            break
    return links


def _faq_pairs(tool: dict[str, Any], keyword: str) -> list[tuple[str, str]]:
    tool_title = tool["title"]
    topic = tool["topic_lower"]
    kw = keyword.lower()
    return [
        (
            f'What does "{kw}" mean in plain terms?',
            f"It is a search for a clear answer about {topic}. A useful answer explains the problem, the practical options, and what to check before you commit.",
        ),
        (
            f"How do I know if {topic} applies to my situation?",
            "Start with your goal, your hard budget cap, and your deadline. If an option does not fit all three, it is not a fit yet.",
        ),
        (
            "What should I prepare before I start?",
            f"Write down the outcome you want, the scope you are comparing, and any quotes or measurements you already have. {tool_title} works best when you bring your real numbers.",
        ),
        (
            "Can I get a useful answer without an account or paid software?",
            f"Yes. {tool_title} runs entirely in your browser, stores nothing on a server, and needs no signup or email address.",
        ),
        (
            f"What is the biggest mistake people make with {topic}?",
            "Comparing options that do not cover the same scope. Match the inputs first, then compare the totals and the exclusions.",
        ),
        (
            f"Where can I use {tool_title}?",
            "Open it on a phone or laptop, enter your numbers, and copy the result. It is a static page, so it loads fast and works without a backend.",
        ),
    ]


def _build_markdown(
    *,
    title: str,
    keyword: str,
    tool: dict[str, Any],
    brand_anchor: str,
    faq: list[tuple[str, str]],
    cross_links: list[dict[str, str]],
) -> str:
    kw = keyword.lower()
    kw_title = title_case(keyword)
    topic = tool["topic_lower"]
    tool_title = tool["title"]
    audience = tool["audience"]
    pain = tool["pain"].rstrip(".")
    outcome = tool["outcome"].rstrip(".")
    tool_link = cross_links[0]["url"] if cross_links else utm_url(
        tool["site_url"] + "/", utm_source=tool["utm_source"], utm_medium="blog", utm_content="tool"
    )

    parts: list[str] = [f"# {kw_title}: What to Know Before You Decide"]
    parts.append(
        f'If you are searching for "{kw}", you want a direct answer without a sales pitch. '
        f"Most pages bury the answer under vague promises. This guide breaks the problem down, "
        f"shows what a good solution looks like, and gives you a checklist you can use right away. "
        f"It is written for {audience}, and it uses {tool_title} as a working example of a simpler way to reach a decision."
    )
    parts.append(
        "The goal is simple: understand the real problem, see what a good outcome looks like, and avoid the "
        "mistakes that show up after you commit. Everything below is practical. There are no fake numbers and no pressure."
    )

    parts.append(f"## The real problem behind {kw}")
    parts.append(
        f"{pain}. Most people start by opening ten tabs, collecting opinions, and comparing numbers that were never "
        f"calculated the same way. That feels like progress, but it usually leaves you with more questions than answers. "
        f"The result is a stack of screenshots, half-finished notes, and a decision that still feels like a guess."
    )
    parts.append(
        f"The hard part is not finding information about {topic}. The hard part is turning that information into a "
        f"decision you can trust. A useful answer has to do three things: name what you are trying to change, put the "
        f"options on the same footing, and show what could go wrong. When one of those pieces is missing, people either "
        f"delay the decision or pay for something they do not need. {outcome}."
    )

    parts.append("## Why waiting or guessing gets expensive")
    parts.append(
        f"When {topic} is handled with guesswork, the cost rarely shows up as one big mistake. It shows up as small "
        f"leaks: a quote that looked cheaper until the extras arrived, a plan that missed a step, or a choice that had "
        f"to be redone. None of those leaks looks dramatic on its own. Together they drain time, budget, and attention."
    )
    parts.append("Three costs are worth watching before you commit:")
    parts.append(
        "- **The comparison trap:** two options look comparable until you notice that one leaves out a fee, a step, or a delivery item.\n"
        "- **The scope drift:** the job starts small and grows because the original scope was never written down.\n"
        "- **The decision tax:** every extra day spent comparing costs attention that could go into the work itself."
    )
    parts.append(
        "None of this means you need a complicated system. It means you need the same small set of facts in front of "
        "you every time you compare options. When the facts match, the decision gets faster and the result is easier to defend."
    )

    parts.append("## What a good solution looks like")
    parts.append(
        f"A good solution for {kw} is not the busiest dashboard or the longest checklist. It is a short path from "
        f"question to answer. You should be able to see what is included, what it costs, and what happens next without "
        f"creating an account or handing over your data. That is why {tool_title} is built as a single static page that "
        f"runs entirely in your browser."
    )
    parts.append("A useful tool or guide should pass five simple tests:")
    parts.append(
        "- One clear input form with plain labels.\n"
        "- One answer you can read in a few seconds.\n"
        "- A result you can copy and share with someone else.\n"
        "- No signup, no email wall, and no server-side storage.\n"
        "- No hidden steps after the answer is shown."
    )
    parts.append(
        "Those five rules sound basic, but they remove most of the friction people feel when they are trying to make a "
        "decision under time pressure. You get the answer and move on."
    )

    parts.append("## How to solve it step by step")
    parts.append(
        f"Use this sequence the next time you need a straight answer about {topic}. Each step takes only a few minutes, "
        f"and you can repeat the process whenever the numbers change."
    )
    steps = [
        (
            "Write the outcome in one sentence.",
            f"Before you touch a calculator or a quote, finish this sentence: I want to ... . For {kw}, the clearer the outcome, the easier it is to spot an option that does not fit. Keep the sentence where you can see it while you compare options.",
        ),
        (
            "List what you already know.",
            f"Write down your current numbers, the budget cap you cannot cross, and the deadline that matters. If a number is a guess, label it as a guess. {tool_title} can work with rough inputs, but you should know which ones need a real figure later.",
        ),
        (
            "Put every option on the same footing.",
            "Compare options on the same unit: the same month, the same scope, and the same time window. This is where most comparisons fall apart. When one quote covers a full job and another covers part of it, the cheaper headline number is not a real comparison.",
        ),
        (
            "Run the numbers and read the result out loud.",
            f"Enter the inputs into {tool_title} and read the result once. If the answer surprises you, check the inputs before you doubt the math. A wrong decimal or a missing fee will show up faster when you say the result out loud.",
        ),
        (
            "Save the result and check it against your goal.",
            "Copy the result, write down the assumptions behind it, and compare it with the outcome sentence from step one. If the answer does not fit your budget, deadline, or scope, you now know that before you spend anything.",
        ),
    ]
    for index, (step_title, step_body) in enumerate(steps, start=1):
        parts.append(f"### Step {index}: {step_title}")
        parts.append(step_body)

    parts.append("## Common mistakes to avoid")
    parts.append(f"Most bad decisions around {kw} come from a small number of repeatable mistakes. Watch for these:")
    parts.append(
        "- **Comparing a headline price with a full-scope price.** Match the scope first, then compare the totals.\n"
        "- **Trusting a number you cannot explain.** If you cannot say where an input came from, do not build a decision on it.\n"
        "- **Skipping the exclusions.** Read what is not included. That list usually explains the gap between two quotes.\n"
        "- **Waiting for perfect information.** At some point you have enough to decide. Use a checklist, set a date, and move."
    )

    parts.append(f"## How {tool_title} helps")
    parts.append(
        f"{tool_title} is a free, client-side {tool['type']} for {topic}. It loads as a static page, runs entirely in "
        f"your browser, and sends nothing to a server. You can open it on a phone or a laptop, enter your own numbers, "
        f"and copy the result without creating an account."
    )
    parts.append(
        "It is not a substitute for professional advice, and it does not guess your numbers. It simply does the small "
        f"piece of math or checking that usually slows people down, so you can focus on the decision. "
        f"[Open {tool_title}]({tool_link}) and try it with your own inputs."
    )

    parts.append("## Related tools")
    parts.append("Use these next, or keep them open while you compare:")
    parts.append(
        "\n".join(f"- [{item['label']}]({item['url']}) — {item['description']}" for item in cross_links)
    )

    parts.append("## FAQ")
    for question, answer in faq:
        parts.append(f"### {question}")
        parts.append(answer)

    parts.append("## Bottom line")
    parts.append(
        f"Getting a straight answer about {kw} does not require an account, a sales call, or a spreadsheet. Write down "
        f"the outcome, put your options on the same footing, run the numbers, and check the result against your budget "
        f"and deadline. {brand_anchor} builds free browser tools like {tool_title} so that step takes seconds instead "
        f"of hours. Open the tool, test it with your own numbers, and keep the result for your next decision."
    )
    return "\n\n".join(parts)


def _article_schema(
    *,
    title: str,
    meta_description: str,
    article_url: str,
    brand_anchor: str,
    tool: dict[str, Any],
    keywords: list[str],
) -> dict[str, Any]:
    creator: dict[str, Any] = {"@type": tool["creator_type"], "name": brand_anchor}
    if tool["brand_same_as"]:
        creator["sameAs"] = list(tool["brand_same_as"])
    return {
        "@context": "https://schema.org",
        "@type": "BlogPosting",
        "headline": title,
        "description": meta_description,
        "mainEntityOfPage": {"@type": "WebPage", "@id": article_url},
        "author": creator,
        "publisher": creator,
        "keywords": ", ".join(keywords),
        "inLanguage": "en",
        "isAccessibleForFree": True,
    }


def build_article_cluster(
    tool: dict[str, Any],
    target_keywords: list[str],
    *,
    sibling_tools: Any = None,
    brand_anchor: str | None = None,
) -> list[dict[str, Any]]:
    """Build one problem/solution article per keyword for an already-normalized tool."""
    anchor = brand_anchor or tool["brand_anchor"]
    utm = tool["utm_source"]
    site_url = tool["site_url"]

    plans: list[dict[str, str]] = []
    used_slugs: set[str] = set()
    for index, keyword in enumerate(target_keywords):
        base_slug = slugify(keyword, max_words=6, max_chars=56)
        slug = base_slug
        suffix = index + 1
        while slug in used_slugs:
            slug = f"{base_slug[:52]}-{suffix}"
            suffix += 1
        used_slugs.add(slug)
        plans.append({"keyword": keyword, "title": _article_title(keyword, index), "slug": slug})

    articles: list[dict[str, Any]] = []
    for index, plan in enumerate(plans):
        keyword = plan["keyword"]
        slug = plan["slug"]
        article_url = f"{site_url}/blog/{slug}.html"
        title = plan["title"]
        meta_description = _meta_description(keyword, tool)

        tool_link = utm_url(
            f"{site_url}/",
            utm_source=utm,
            utm_medium="blog",
            utm_campaign=slug,
            utm_content="tool",
        )
        cross_links: list[dict[str, str]] = [
            {
                "label": tool["title"],
                "url": tool_link,
                "kind": "tool",
                "description": _trim_chars(tool["outcome"], 120),
            }
        ]
        for other in plans:
            if other["slug"] == slug:
                continue
            other_url = utm_url(
                f"{site_url}/blog/{other['slug']}.html",
                utm_source=utm,
                utm_medium="blog",
                utm_campaign=slug,
                utm_content="related_article",
            )
            cross_links.append(
                {
                    "label": other["title"],
                    "url": other_url,
                    "kind": "article",
                    "description": "Another guide in this problem/solution cluster.",
                }
            )
        custom_links = _sibling_links(tool.get("sibling_tools") or sibling_tools, utm_source=utm, article_slug=slug)
        existing_urls = {link["url"] for link in cross_links}
        for link in custom_links:
            if link["url"] not in existing_urls:
                cross_links.append(link)
                existing_urls.add(link["url"])

        faq_pairs = _faq_pairs(tool, keyword)
        markdown = _build_markdown(
            title=title,
            keyword=keyword,
            tool=tool,
            brand_anchor=anchor,
            faq=faq_pairs,
            cross_links=cross_links,
        )
        count = word_count(markdown)
        if count < ARTICLE_MIN_WORDS:
            extra = (
                "## Quick recap\n\n"
                f"Keep this short recap next to your notes while you work through {keyword}. First, state the outcome "
                f"you want for {tool['topic_lower']} and write down the budget cap and deadline that come with it. "
                "Second, collect the inputs you already trust and mark every guess as a guess. Third, put each option "
                "on the same monthly, scope, and time footing before you compare totals. Fourth, run the numbers, read "
                "the result aloud, and check it against your goal. Fifth, save the result with its assumptions so you "
                "can explain the decision later. Repeat the same five moves whenever a quote, a deadline, or a budget "
                "changes, and skip any option that cannot survive all five checks."
            )
            markdown = markdown + "\n\n" + extra
            count = word_count(markdown)

        keywords_for_schema = list(dict.fromkeys([keyword] + [kw for kw in tool["keywords"] if kw != keyword]))[:8]
        post_html = markdown_to_html(markdown)
        headings = [
            re.sub(r"^#+\s*", "", line).strip()
            for line in markdown.splitlines()
            if line.startswith("# ")
        ]
        section_headings = [
            line[3:].strip() for line in markdown.splitlines() if line.startswith("## ")
        ]
        faq = [{"question": question, "answer": answer} for question, answer in faq_pairs]
        faq_schema = {
            "@context": "https://schema.org",
            "@type": "FAQPage",
            "mainEntity": [
                {
                    "@type": "Question",
                    "name": question,
                    "acceptedAnswer": {"@type": "Answer", "text": answer},
                }
                for question, answer in faq_pairs
            ],
        }
        articles.append(
            {
                "article_id": f"{tool['slug']}-{slug}"[:80],
                "title": title,
                "slug": slug,
                "h1": headings[0] if headings else title,
                "headline": headings[0] if headings else title,
                "url": article_url,
                "file": f"blog/{slug}.html",
                "primary_keyword": keyword,
                "target_keywords": list(target_keywords),
                "secondary_keywords": [kw for kw in keywords_for_schema if kw != keyword],
                "meta_description": meta_description,
                "article_type": "problem_solution",
                "word_count": count,
                "min_word_count": ARTICLE_MIN_WORDS,
                "sections": section_headings,
                "markdown": markdown,
                "html": post_html,
                "faq": faq,
                "faq_schema": faq_schema,
                "article_schema": _article_schema(
                    title=title,
                    meta_description=meta_description,
                    article_url=article_url,
                    brand_anchor=anchor,
                    tool=tool,
                    keywords=keywords_for_schema,
                ),
                "cross_links": cross_links,
                "utm_source": utm,
                "brand_anchor": anchor,
                "tool_slug": tool["slug"],
            }
        )
    return articles


def generate_seo_blog_cluster(
    tool_spec: Any,
    brand_anchor: str,
    target_keywords: Any,
    *,
    social_hub: Any = None,
    sibling_tools: Any = None,
    utm_source: str = "",
) -> dict[str, Any]:
    """Generate one 1,200+ word problem/solution article per target keyword with FAQ schema and cross-links."""
    tool = normalize_tool_spec(tool_spec, brand_anchor, social_hub=social_hub, utm_source=utm_source)
    keywords = normalize_target_keywords(target_keywords)
    siblings = sibling_tools if sibling_tools is not None else tool.get("sibling_tools")
    articles = build_article_cluster(tool, keywords, sibling_tools=siblings, brand_anchor=tool["brand_anchor"])
    total_words = sum(article["word_count"] for article in articles)
    return {
        "ok": True,
        "brand_anchor": tool["brand_anchor"],
        "tool": {
            "title": tool["title"],
            "slug": tool["slug"],
            "type": tool["type"],
            "template_id": tool["template_id"],
            "site_url": tool["site_url"],
            "topic": tool["topic"],
            "primary_keyword": tool["primary_keyword"],
            "utm_source": tool["utm_source"],
        },
        "target_keywords": keywords,
        "article_count": len(articles),
        "total_word_count": total_words,
        "min_word_count": ARTICLE_MIN_WORDS,
        "cluster_rule": (
            "One search intent per article. Each article solves the problem behind its primary keyword, carries "
            "FAQPage and BlogPosting schema, and links to the tool plus the other articles and sibling tools."
        ),
        "cross_link_targets": [
            {"label": link["label"], "url": link["url"], "kind": link["kind"]}
            for link in (articles[0]["cross_links"] if articles else [])
        ],
        "articles": articles,
        "how_to_publish": (
            "Save each article's html as /blog/<slug>.html (or paste the markdown into your CMS), add every url to "
            "sitemap.xml, and link them from the tool page so the cluster is crawlable."
        ),
    }


# ---------------------------------------------------------------------------
# Full YouTube video plan


def normalize_youtube_angle(angle: Any) -> str:
    raw = re.sub(r"[\s\-]+", "_", str(angle or "").strip().lower())
    key = YOUTUBE_ANGLE_ALIASES.get(raw)
    if not key:
        raise StrategyError(
            "invalid_angle",
            f"Unknown video angle {angle!r}. Use one of: {', '.join(sorted(set(YOUTUBE_ANGLE_ALIASES.values())))}.",
            {"angle": angle, "allowed": sorted(set(YOUTUBE_ANGLE_ALIASES.values()))},
        )
    return key


HOOK_PATTERNS: dict[str, list[dict[str, str]]] = {
    "problem_solution": [
        {
            "hook": "Most people make {topic} harder than it needs to be. Here is the whole fix in seven minutes.",
            "first_2s_visual": "Cold open on the finished result for one beat, then hard cut to the host mid-sentence. No intro animation.",
            "text_overlay": "STOP GUESSING",
            "why_it_works": "Naming the shared frustration first earns attention from people who already feel the pain.",
            "delivery_note": "Flat, confident delivery. Start the line on the first frame.",
        },
        {
            "hook": "Before you spend another hour on {topic}, watch this one step.",
            "first_2s_visual": "Split-screen: the slow manual way on the left, {tool} on the right, action starting at frame zero.",
            "text_overlay": "WATCH THIS FIRST",
            "why_it_works": "A direct warning creates curiosity and promises a specific payoff.",
            "delivery_note": "Slightly faster pace. Cut to the tool screen on the word 'step'.",
        },
        {
            "hook": "I tested the simplest way to handle {topic} so you do not have to.",
            "first_2s_visual": "Host holds a phone or laptop showing the finished result, then flips it toward the camera.",
            "text_overlay": "THE SIMPLE WAY",
            "why_it_works": "First-person testing frames the video as proof, not a sales pitch.",
            "delivery_note": "Conversational tone. Show the result as the last word lands.",
        },
    ],
    "tutorial": [
        {
            "hook": "Here is how to handle {topic} in three steps, without a spreadsheet or a signup.",
            "first_2s_visual": "Screen recording already in motion at frame zero: cursor clicks the first field in {tool}.",
            "text_overlay": "3 STEPS",
            "why_it_works": "A bounded promise tells the viewer exactly when the payoff arrives.",
            "delivery_note": "Steady tutorial pace. Say the step count clearly.",
        },
        {
            "hook": "If {topic} always takes too long, you are probably skipping this step.",
            "first_2s_visual": "Close-up on the host pointing at the screen, then a hard cut to the tool form.",
            "text_overlay": "YOU SKIPPED A STEP",
            "why_it_works": "Calling out a hidden mistake makes the viewer check their own process.",
            "delivery_note": "Lean in toward the lens on the word 'skipping'.",
        },
        {
            "hook": "Start to finish: {topic} on one screen in about seven minutes.",
            "first_2s_visual": "Start frame of the blank form, already moving as the first input is typed.",
            "text_overlay": "START TO FINISH",
            "why_it_works": "A clear end-to-end promise attracts search-minded viewers who want the full walkthrough.",
            "delivery_note": "Calm and direct. Let the screen motion carry the first two seconds.",
        },
    ],
    "demo": [
        {
            "hook": "Watch {tool} turn a messy {topic} question into a clear answer in seconds.",
            "first_2s_visual": "Close-up of the screen as real inputs are typed; the result updates on camera.",
            "text_overlay": "WATCH IT WORK",
            "why_it_works": "Showing the tool working immediately proves value without setup.",
            "delivery_note": "Keep voice low under the first click, then speak on the result.",
        },
        {
            "hook": "No signup, no email, no upload. Just this one {topic} tool.",
            "first_2s_visual": "Host opens a fresh browser window and loads {tool} on camera.",
            "text_overlay": "NO SIGNUP",
            "why_it_works": "Removing friction up front answers the viewer's first objection.",
            "delivery_note": "Count the three negatives with quick cuts or on-screen ticks.",
        },
        {
            "hook": "I gave {tool} my real {topic} numbers. Here is what came back.",
            "first_2s_visual": "Over-the-shoulder shot of the host entering real numbers into the tool.",
            "text_overlay": "REAL NUMBERS",
            "why_it_works": "Real inputs make the demo feel like proof instead of a polished ad.",
            "delivery_note": "Show your actual inputs, but blur anything private.",
        },
    ],
    "before_after": [
        {
            "hook": "This is {topic} the slow way. This is the same job with {tool}.",
            "first_2s_visual": "Split-screen opens on both halves at once: old way on the left, the tool on the right.",
            "text_overlay": "BEFORE / AFTER",
            "why_it_works": "A side-by-side comparison lets the brain measure the change in one glance.",
            "delivery_note": "Point left, then right. Keep both halves on screen for the full line.",
        },
        {
            "hook": "The old way took a stack of tabs. The new way takes one page.",
            "first_2s_visual": "Fast pan across a cluttered desktop, then a hard cut to the clean tool page.",
            "text_overlay": "ONE PAGE",
            "why_it_works": "A concrete contrast creates a visible gap the viewer wants explained.",
            "delivery_note": "Cut on the word 'page'.",
        },
        {
            "hook": "Same {topic} problem. Same inputs. Completely different process.",
            "first_2s_visual": "Two identical inputs typed in both halves, then the right side finishes first.",
            "text_overlay": "SAME INPUTS",
            "why_it_works": "Holding inputs constant turns the comparison into a fair test.",
            "delivery_note": "Emphasize 'same' both times, then pause before 'different'.",
        },
    ],
    "contrarian": [
        {
            "hook": "Everyone tells you to do more for {topic}. That advice is why you are stuck.",
            "first_2s_visual": "Host looks straight into the lens, shakes head once, then cut to the tool screen.",
            "text_overlay": "WRONG ADVICE",
            "why_it_works": "A confident, specific disagreement stops the scroll.",
            "delivery_note": "No smile on the first line. Keep it matter-of-fact.",
        },
        {
            "hook": "Stop collecting {topic} tips. You need one page and one decision.",
            "first_2s_visual": "Quick cuts of closed tabs and discarded notes, then the clean tool page.",
            "text_overlay": "STOP COLLECTING TIPS",
            "why_it_works": "It names a behavior the viewer recognizes and offers a simpler path.",
            "delivery_note": "Start on the desk, not the face.",
        },
        {
            "hook": "The {topic} checklist you saved is probably too long to use.",
            "first_2s_visual": "Long checklist on screen, then a hard cut to a short result card.",
            "text_overlay": "TOO LONG",
            "why_it_works": "It challenges a common habit without insulting the viewer.",
            "delivery_note": "Keep the tone friendly and specific, not smug.",
        },
    ],
    "mistake": [
        {
            "hook": "The biggest mistake people make with {topic} happens before they compare any numbers.",
            "first_2s_visual": "Host holds up a quote or list and circles the missing line.",
            "text_overlay": "BIGGEST MISTAKE",
            "why_it_works": "Naming a specific, avoidable error creates immediate curiosity.",
            "delivery_note": "Pause for half a beat after 'mistake'.",
        },
        {
            "hook": "If your {topic} quotes look different, you are comparing the wrong things.",
            "first_2s_visual": "Two quotes side by side, one highlighted line at a time.",
            "text_overlay": "WRONG COMPARISON",
            "why_it_works": "It points to a hidden cause viewers may not have considered.",
            "delivery_note": "Circle or zoom each highlighted line as you say it.",
        },
        {
            "hook": "One missing line in a {topic} quote can change the whole decision.",
            "first_2s_visual": "Close-up of a quote line being revealed, then the tool input screen.",
            "text_overlay": "CHECK THIS LINE",
            "why_it_works": "A small, specific warning feels actionable and credible.",
            "delivery_note": "Slow down on 'one missing line'.",
        },
    ],
}

ANGLE_STEPS: dict[str, tuple[str, str, str]] = {
    "problem_solution": ("Step 1: Set up your inputs", "Step 2: Run the workflow", "Step 3: Check the result"),
    "tutorial": ("Step 1: Gather your numbers", "Step 2: Walk through the tool", "Step 3: Save and verify the result"),
    "demo": ("Step 1: Enter real inputs", "Step 2: Watch the result update", "Step 3: Check the edge cases"),
    "before_after": ("Before: the slow way", "After: the {tool} way", "Verify the difference"),
    "contrarian": ("The common advice", "What actually works", "Where it still breaks"),
    "mistake": ("The mistake", "The fix", "Make it stick"),
}

CHAPTER_DURATIONS = (15, 50, 60, 80, 80, 70, 65)  # total 420 seconds = 7:00

THUMBNAIL_TEXT: dict[str, str] = {
    "problem_solution": "THE SIMPLE FIX",
    "tutorial": "STEP BY STEP",
    "demo": "WATCH IT WORK",
    "before_after": "BEFORE / AFTER",
    "contrarian": "WRONG ADVICE?",
    "mistake": "AVOID THIS",
}


def _timestamp(seconds: int) -> str:
    minutes, secs = divmod(int(seconds), 60)
    return f"{minutes}:{secs:02d}"


def _hash_tag(text: str) -> str:
    words = re.findall(r"[A-Za-z0-9]+", text or "")
    return "#" + "".join(word[:1].upper() + word[1:] for word in words) if words else ""


def plan_full_youtube_video(
    tool_spec: Any,
    brand_anchor: str,
    angle: str,
    *,
    social_hub: Any = None,
    utm_source: str = "",
) -> dict[str, Any]:
    """Build a complete long-form YouTube blueprint with 3 hooks, chapters, thumbnail, and pinned CTA."""
    tool = normalize_tool_spec(tool_spec, brand_anchor, social_hub=social_hub, utm_source=utm_source)
    angle_key = normalize_youtube_angle(angle)
    anchor = tool["brand_anchor"]
    label = YOUTUBE_ANGLE_LABELS[angle_key]
    utm = tool["utm_source"]
    slug = tool["slug"]
    site_url = tool["site_url"]
    formatted = {
        "topic": tool["topic_lower"],
        "tool": tool["title"],
        "brand": anchor,
        "outcome": tool["outcome"].rstrip("."),
        "audience": tool["audience"],
    }

    hook_variants: list[dict[str, Any]] = []
    for index, pattern in enumerate(HOOK_PATTERNS[angle_key], start=1):
        entry = {"rank": index}
        for key, value in pattern.items():
            entry[key] = value.format(**formatted)
        hook_variants.append(entry)
    hooks = [variant["hook"] for variant in hook_variants]

    step1, step2, step3 = (text.format(**formatted) for text in ANGLE_STEPS[angle_key])
    pinned_link = utm_url(
        f"{site_url}/",
        utm_source=utm,
        utm_medium="youtube",
        utm_campaign=f"{slug}_video",
        utm_content="pinned_comment",
    )
    pain = tool["pain"].rstrip(".")
    outcome = tool["outcome"].rstrip(".")

    chapter_specs = [
        {
            "title": "Hook: the result first",
            "pacing": "Very fast: 2-3 cuts",
            "script_beat": f'Open with: "{hooks[0]}" Then one sentence: this video shows how to get a clear answer for {tool["topic_lower"]} in seven minutes, start to finish.',
            "screen_cue": "Finished result or tool output on screen at 0:00. Add the hook as a bold text overlay in the edit.",
            "b_roll_cue": "No B-roll yet. One clean capture of the payoff frame.",
            "retention_note": "No intro, no channel logo, no welcome line. Open a loop: name the result, save the how for later.",
        },
        {
            "title": f"What makes {tool['topic_lower']} harder than it should be",
            "pacing": "Fast: one visual change every 3-4 seconds",
            "script_beat": f"Describe the problem in plain words: {pain}. Name who this is for: {tool['audience']}. Promise the fix before the first minute ends.",
            "screen_cue": "Screen capture of the old way: open tabs, messy notes, or a long quote. Blur any private data.",
            "b_roll_cue": "B-roll: hands typing, tabs closing, or a quote being highlighted. Two or three short cuts.",
            "retention_note": "Pattern interrupt at 0:15: hard cut and a new visual. Keep the open loop alive.",
        },
        {
            "title": f"What changes when you use {tool['title']}",
            "pacing": "Steady: let the result sit for two full seconds",
            "script_beat": f"Show the finished workflow at a glance: input, result, copy. Keep it high level so the viewer knows what the payoff looks like. End with: {outcome}.",
            "screen_cue": f"Full-screen capture of {tool['title']} on a clean desktop: enter sample inputs, show the result, copy it.",
            "b_roll_cue": "B-roll: split-screen of the old way and the tool running side by side.",
            "retention_note": "Tease the three steps that follow. One sentence per step, no deep dive yet.",
        },
        {
            "title": step1,
            "pacing": "Tutorial pace: slow enough to follow every click",
            "script_beat": f"Walk through {step1.lower()} with your own real numbers and say each input out loud. Explain what each field means in one sentence.",
            "screen_cue": "Screen capture: zoom to 125% on the form fields as they are filled.",
            "b_roll_cue": "B-roll: close-up of hands on keyboard or phone, three seconds max.",
            "retention_note": "First chapter that delivers on the promise. No sponsor read or detour here.",
        },
        {
            "title": step2,
            "pacing": "Steady: cut on each result change",
            "script_beat": f"Show {step2.lower()}. Explain what changed on screen and why it matters. Pause on the result for two full seconds.",
            "screen_cue": "Screen capture of the result or next screen; add a circle or arrow overlay in the edit to point at the key number.",
            "b_roll_cue": "B-roll: reaction shot of the host nodding or leaning in, one beat.",
            "retention_note": "Mid-video is the drop-off zone. Change the shot type every 10-15 seconds and keep captions on.",
        },
        {
            "title": step3,
            "pacing": "Medium: alternate screen and host every 8-10 seconds",
            "script_beat": f"Cover {step3.lower()} and the three common mistakes people make at this point. Be specific and honest about what the tool does not do.",
            "screen_cue": "Screen capture of an edge case: zero or empty input, a second scenario, or the copied result.",
            "b_roll_cue": "B-roll: talking head direct to camera for the mistakes section; cut back to screen on each mistake.",
            "retention_note": "Raise the stakes: name what goes wrong if someone skips this step.",
        },
        {
            "title": "Result, recap, and next step",
            "pacing": "Calm: hold the payoff frame, then end cleanly",
            "script_beat": f"Return to the opening result. Recap the three steps in one sentence each. Then give one CTA: open {tool['title']} using the pinned link. End on the same frame as the opening shot.",
            "screen_cue": f"Screen capture of the final result plus a clean CTA card with the tool URL and the label built by {anchor}.",
            "b_roll_cue": "B-roll: loop back to the opening frame for a clean replay transition.",
            "retention_note": "Close the loop opened at 0:00. One CTA only, repeated in the pinned comment and end screen.",
        },
    ]

    chapters: list[dict[str, Any]] = []
    youtube_chapters: list[str] = []
    elapsed = 0
    for index, (spec, duration) in enumerate(zip(chapter_specs, CHAPTER_DURATIONS)):
        start = elapsed
        end = start + duration
        chapters.append(
            {
                "index": index + 1,
                "start": _timestamp(start),
                "end": _timestamp(end),
                "start_seconds": start,
                "end_seconds": end,
                "duration_seconds": duration,
                "title": spec["title"],
                "pacing": spec["pacing"],
                "script_beat": spec["script_beat"],
                "screen_cue": spec["screen_cue"],
                "b_roll_cue": spec["b_roll_cue"],
                "retention_note": spec["retention_note"],
            }
        )
        youtube_chapters.append(f"{_timestamp(start)} {spec['title']}")
        elapsed = end
    total_duration = elapsed

    topic_title = tool["topic_title"]
    angle_label = label
    title_candidates = [
        _trim_chars(f"{title_case(tool['primary_keyword'])}: {angle_label}", 100),
        _trim_chars(f"Stop Guessing at {topic_title}: {angle_label.replace('→', 'to')} in 7 Minutes", 100),
        _trim_chars(f"{tool['title']} — Full {angle_label}", 100),
    ]
    title_options = list(dict.fromkeys(title_candidates))

    preview_alt = f"UI preview of the {tool['type']} form and result card — built by {anchor}"
    thumb_main = THUMBNAIL_TEXT[angle_key]
    thumb_alternates = [text for text in ["THE SIMPLE FIX", "START HERE", "WATCH IT WORK", "NO SIGNUP NEEDED"] if text != thumb_main][:3]
    thumbnail_brief = {
        "concept": f"One clear before/after contrast: the messy old way for {tool['topic_lower']} on the left, the finished result from {tool['title']} on the right.",
        "text_overlay": thumb_main,
        "text_overlay_word_limit": 4,
        "visual": f"Real screen capture of {tool['title']} plus a cutout of the host or a clean result card. No stock handshake or generic laptop photo.",
        "composition": "Result or host fills the right two-thirds. The text overlay sits in the left third inside the title-safe area. Keep the contrast between the two halves strong.",
        "colors": "One warm accent against a dark background. White overlay text with a dark outline so it stays readable on a phone.",
        "expression": "Focused or quietly surprised. No exaggerated open-mouth face and no fake reaction.",
        "must_show": [f"The real {tool['type']} UI or result", "The text overlay", "A clear visual gap between before and after"],
        "avoid": ["No fake numbers or fake UI.", "No more than four words on the thumbnail.", "No logos or stickers in the corner."],
        "test_variants": thumb_alternates,
    }

    hub_links: list[dict[str, str]] = []
    for entry in tool.get("social_hub") or []:
        hub_links.append(
            {
                "platform": entry["platform"],
                "label": entry["label"],
                "url": utm_url(
                    entry["url"],
                    utm_source=utm,
                    utm_medium="youtube",
                    utm_campaign=f"{slug}_video",
                    utm_content=f"pinned_{entry['platform']}",
                ),
            }
        )

    pinned_cta = {
        "placement": "Pinned comment and end screen",
        "comment": (
            f"Run your own numbers with {tool['title']}: {pinned_link} "
            "It is free, works in your browser, and needs no signup. "
            "If you want a walkthrough for your exact case, reply with your question."
        ),
        "action": "Open the free tool",
        "link": pinned_link,
        "utm": {
            "utm_source": utm,
            "utm_medium": "youtube",
            "utm_campaign": f"{slug}_video",
            "utm_content": "pinned_comment",
        },
        "when_to_pin": "Pin right after upload and keep it pinned for the life of the video.",
        "why": "Viewers who finish the video look for the next step. One link and one action remove the guesswork.",
        "hub_links": hub_links,
    }

    brand_hash = _hash_tag(anchor)
    topic_hash = _hash_tag(topic_title)
    kind_hash = _hash_tag(tool["type"])
    hashtags = [tag for tag in dict.fromkeys([topic_hash, kind_hash, brand_hash]) if tag][:3]
    tags = list(dict.fromkeys([kw for kw in tool["keywords"]] + [tool["topic_lower"], tool["type"], anchor]))[:8]

    description_lines = [
        hooks[0],
        "",
        f"{angle_label} for {tool['topic_lower']} from {anchor}.",
        "",
        "Try it:",
        pinned_link,
        "",
        "Chapters:",
        *youtube_chapters,
        "",
        f"Built by {anchor}. {tool['outcome']}",
        "",
        " ".join(hashtags),
    ]
    description = "\n".join(description_lines)
    if len(description) > 5000:
        description = _trim_chars(description, 5000)

    return {
        "ok": True,
        "brand_anchor": anchor,
        "tool": {
            "title": tool["title"],
            "slug": slug,
            "type": tool["type"],
            "template_id": tool["template_id"],
            "topic": tool["topic"],
            "site_url": site_url,
            "primary_keyword": tool["primary_keyword"],
            "utm_source": utm,
        },
        "angle": angle_key,
        "angle_label": angle_label,
        "video_format": "Long-form YouTube video (16:9, 1920x1080)",
        "target_duration_seconds": total_duration,
        "target_duration_display": _timestamp(total_duration),
        "title_options": title_options,
        "hook_variants": hook_variants,
        "chapters": chapters,
        "youtube_chapters": youtube_chapters,
        "thumbnail_brief": thumbnail_brief,
        "thumbnail_alt_text": preview_alt,
        "pinned_cta": pinned_cta,
        "description": description,
        "tags": tags,
        "hashtags": hashtags,
        "production_notes": [
            "Record real screen capture at 1080p or higher with bookmarks and notifications hidden.",
            "Record voiceover separately, then cut to it. No intro card and no channel logo at the start.",
            "Add captions and text overlays in the edit. Never ask a video model to render text.",
            "Do not show private data, client names, or numbers you cannot defend.",
            "Render the thumbnail after the final cut so the visual matches the video.",
            "Use the UTM-tagged pinned link so traffic from this video is easy to attribute.",
        ],
        "retention_rules": [
            "Start on the payoff frame or mid-action. Never open with a title card.",
            "Change the shot type every 10-15 seconds to reset attention.",
            "Every chapter must earn the next one with a small open loop.",
            "Keep one CTA only: the pinned link and end screen.",
        ],
    }
