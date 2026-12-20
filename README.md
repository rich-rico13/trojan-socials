# Trojan Socials Skill by Rich Rico

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/)
[![MCP: FastMCP](https://img.shields.io/badge/MCP-FastMCP-blueviolet.svg)](https://gofastmcp.com/)
[![MCP tools: 17](https://img.shields.io/badge/MCP%20tools-17-orange.svg)](#mcp-tools)
[![Version: 1.1.0](https://img.shields.io/badge/version-1.1.0-informational.svg)](#)

**A reusable, brand-agnostic Agent Skill + local MCP server that turns any brand into a Trojan-horse growth engine.** It plans viral short-form campaigns, writes platform-native copy, schedules posts with anti-spam guardrails, tracks results, and spawns zero-backend micro-tools with SEO clusters, YouTube blueprints, stubbed ad tests, and programmatic billboard queueing that all funnel back to one social hub.

It is built to be self-hosted on Linux with minimal dependencies. It uses official APIs only, keeps every secret in `.env`, refuses weak ideas instead of politely shipping them, and never hardcodes a single brand, product, or vertical. Install it into Claude Code, FreeBuff, Codex, or OpenCode.

- **Skill:** [`SKILL.md`](SKILL.md) — strategist persona, rejection protocol, platform rules, workflow, and the universal intake → niche → funnel playbook.
- **Agent rules:** [`AGENTS.md`](AGENTS.md) — strict execution, refusal, approval-gate, consistency-audit, and shipping rules.
- **MCP server:** `mcp_server/server.py` — 17 local tools built with FastMCP (11 core + 6 growth engine).
- **Scripts:** queue manager, cooldown/hook enforcer, S3/R2 uploader, Instagram/X/blog publishing stubs, due-post runner, campaign/site audit.
- **Cloud autopost:** `.github/workflows/autopost.yml` — optional GitHub Actions cron.
- **Tracker:** SQLite `queue.db` (source of truth) mirrored to `queue.json` after every change.

### Jump to

[Quickstart](#quickstart) · [Install in your coding agent](#install-in-your-coding-agent) · [MCP tools](#mcp-tools) · [Universal growth engine](#universal-growth-engine-brand-agnostic) · [Approval gates](#approval-gates-require_human_approval) · [Entity and audit hygiene](#entity-and-audit-hygiene) · [Scripts](#scripts) · [Cloud autopost](#optional-cloud-autopost-github-actions) · [Configuration](#configuration) · [Testing and checks](#testing-and-checks) · [Honest limitations](#honest-limitations)

---

## What is inside

```text
trojan-socials/
├── .env.example
├── .github/workflows/autopost.yml
├── .gitignore
├── AGENTS.md
├── LICENSE
├── README.md
├── SKILL.md
├── mcp.json.example
├── queue.json                  # empty seed; rewritten by the queue store
├── requirements.txt
├── examples/
│   └── auto-dj-week-1/         # validated bundle: plan, prompts, drafts, calls, evaluation, queue.json snapshot
├── mcp_server/
│   ├── __init__.py
│   └── server.py               # FastMCP tools
├── scripts/
│   ├── audit_campaign_bundle.py # campaign CTA/hook parity + spawned-site entity audit
│   ├── cooldown_guard.py       # cooldown + hook-rotation checks and audit
│   ├── publish_blog.py         # SEO Markdown publisher stub
│   ├── publish_instagram.py    # official Meta Graph API publisher
│   ├── publish_x.py            # official X API v2 thread + video upload
│   ├── queue_manager.py        # add/list/cancel/mark/metrics/export/audit
│   ├── run_due.py              # due-post runner used locally and by Actions
│   └── upload_media.py         # S3 / Cloudflare R2 uploader (boto3)
├── tests/
│   └── test_smoke.py           # in-memory + real stdio MCP smoke tests
└── trojan_core/                # shared engine (no API keys needed)
    ├── __init__.py
    ├── adspend.py              # stubbed ad test + billboard queue with approval/ROI gates
    ├── analytics.py
    ├── approval.py             # require_human_approval gate
    ├── config.py
    ├── http.py
    ├── microtool_catalog.py    # utility templates + brand/hub/spec normalization
    ├── microtool_content.py    # SEO blog cluster + YouTube blueprint generators
    ├── microtools.py           # niche discovery + static site scaffolder
    ├── posts.py
    ├── queue_store.py
    ├── strategy.py
    ├── utils.py
    └── video_prompts.py
```

Runtime dependencies are only `fastmcp`, `boto3`, and `python-dotenv`. Python 3.10+ is required; the tests use Python 3.12. No API keys are needed for the MCP tools, the site scaffolder, the audit script, or the test suite.

---

## Quickstart

```bash
git clone https://github.com/rich-rico13/trojan-socials.git
cd trojan-socials

python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# Fill in what you need. The MCP tools and dry-runs work with no API keys.

# Make sure the server starts and all tools load:
python tests/test_smoke.py

# Optional: run the server over stdio (it waits for an MCP client):
python mcp_server/server.py
```

Run every command from the `trojan-socials/` folder, or use absolute paths. The server loads `.env` from this folder automatically.

---

## Install in your coding agent

The skill is portable. `SKILL.md` + `AGENTS.md` hold the playbook; `mcp_server/server.py` holds the 17 local tools. The server reads `.env` from `trojan-socials/`, so the examples below need no keys.

Set two shell variables first:

```bash
export TROJAN_DIR="/absolute/path/to/trojan-socials"
export TROJAN_PY="$TROJAN_DIR/.venv/bin/python"
```

### Generic invocation (any agent)

After install, start a chat with something like:

```text
I'm [Name]. I want to blow up in [vertical 1], [vertical 2], and [vertical 3], and become a household name.
My social hub is [handles/URLs]. Run the Trojan Socials skill.
```

Shorter example: `"I'm Rich Rico, I want local services and software — run the Trojan Socials skill."`

The agent reads `SKILL.md`, asks only for missing intake fields (`brand_anchor`, `social_hub`, `target_verticals`, `mode`), then runs the gate → discover → scaffold → content → queue → audit loop. Nothing in the tools is tied to one brand.

### Claude Code

1. **Skill:** copy `SKILL.md` into a named skill folder (project or personal):
   ```bash
   mkdir -p .claude/skills/trojan-socials
   cp "$TROJAN_DIR/SKILL.md" .claude/skills/trojan-socials/SKILL.md
   ```
   Keep `AGENTS.md` in the project root. Claude Code v2.1.277+ reads project `AGENTS.md` when no `CLAUDE.md` exists; otherwise copy the rules into `CLAUDE.md`.
2. **MCP server:**
   ```bash
   claude mcp add --scope project trojan-socials -- "$TROJAN_PY" "$TROJAN_DIR/mcp_server/server.py"
   # or user-wide across projects:
   claude mcp add --scope user trojan-socials -- "$TROJAN_PY" "$TROJAN_DIR/mcp_server/server.py"
   claude mcp list
   ```
   `--scope project` writes `.mcp.json` in the current folder. Without `--scope`, the entry stays private in `~/.claude.json`.

### Codex CLI

1. **MCP server:** add to `~/.codex/config.toml` (user-wide) or `.codex/config.toml` in a trusted project:
   ```toml
   [mcp_servers.trojan-socials]
   command = "/absolute/path/to/trojan-socials/.venv/bin/python"
   args = ["/absolute/path/to/trojan-socials/mcp_server/server.py"]

   [mcp_servers.trojan-socials.env]
   TROJAN_QUEUE_DB = "/absolute/path/to/trojan-socials/queue.db"
   TROJAN_QUEUE_JSON = "/absolute/path/to/trojan-socials/queue.json"
   ```
2. **Skill and rules:** Codex reads `AGENTS.md` from the repo root automatically. Put `SKILL.md` in `.agents/skills/trojan-socials/SKILL.md` (project) or `~/.agents/skills/trojan-socials/SKILL.md` (global), or open Codex inside `trojan-socials/` and tell it to read `SKILL.md`.

### OpenCode

1. **MCP server:** add to project `opencode.json` (or global `~/.config/opencode/opencode.json`). OpenCode V2 nests servers under `mcp.servers`:
   ```json
   {
     "$schema": "https://opencode.ai/config.json",
     "mcp": {
       "servers": {
         "trojan-socials": {
           "type": "local",
           "command": [
             "/absolute/path/to/trojan-socials/.venv/bin/python",
             "/absolute/path/to/trojan-socials/mcp_server/server.py"
           ],
           "environment": {
             "TROJAN_QUEUE_DB": "/absolute/path/to/trojan-socials/queue.db",
             "TROJAN_QUEUE_JSON": "/absolute/path/to/trojan-socials/queue.json"
           }
         }
       }
     }
   }
   ```
2. **Skill and rules:** copy `SKILL.md` to `.opencode/skills/trojan-socials/SKILL.md` (project) or `~/.config/opencode/skills/trojan-socials/SKILL.md` (global). OpenCode reads `AGENTS.md` from the project root and also discovers `.agents/skills` and `.claude/skills`.

### FreeBuff

1. **MCP server (CLI):** create `.agents/mcp.json` in the project (or `~/.agents/mcp.json` for all projects):
   ```json
   {
     "mcpServers": {
       "trojan-socials": {
         "command": "/absolute/path/to/trojan-socials/.venv/bin/python",
         "args": ["/absolute/path/to/trojan-socials/mcp_server/server.py"],
         "env": {
           "TROJAN_QUEUE_DB": "/absolute/path/to/trojan-socials/queue.db",
           "TROJAN_QUEUE_JSON": "/absolute/path/to/trojan-socials/queue.json"
         }
       }
     }
   }
   ```
   FreeBuff Desktop shares `~/.agents/mcp.json`; you can also add the same command and args under **Integrations → Custom** and approve the tools.
2. **Skill and rules:** copy `SKILL.md` to `.agents/skills/trojan-socials/SKILL.md` in the project. FreeBuff Desktop reads project-root `AGENTS.md` when project instructions are enabled.

### Config file for any other MCP client

Copy [`mcp.json.example`](mcp.json.example) to your client's config location and replace the absolute paths. `command` runs the venv Python; `args` is the server script; `env` is optional because the server reads `.env` itself.

```json
{
  "mcpServers": {
    "trojan-socials": {
      "command": "/absolute/path/to/trojan-socials/.venv/bin/python",
      "args": ["/absolute/path/to/trojan-socials/mcp_server/server.py"],
      "env": {
        "TROJAN_QUEUE_DB": "/absolute/path/to/trojan-socials/queue.db",
        "TROJAN_QUEUE_JSON": "/absolute/path/to/trojan-socials/queue.json"
      }
    }
  }
}
```

### Optional local HTTP transport

```bash
TROJAN_MCP_TRANSPORT=http python mcp_server/server.py
# Streamable HTTP on http://127.0.0.1:8765/mcp
```

The HTTP transport has no built-in auth. Keep it on `127.0.0.1` unless you add your own auth proxy.

---

## MCP tools

| Tool | What it does | Guardrail |
| --- | --- | --- |
| `evaluate_idea` | Gates any idea against the Bad Idea Rejection Protocol. Returns `reject` with a blunt reason and exactly 3 sharper alternatives, `approve`, or `override`. | Call first. On `reject`, refuse, pitch 3, wait. |
| `generate_promo_plan` | Builds 3 distinct angles with target emotion, first-2s hook, pacing beats, and CTA. `variant=1..4` rotates through four fresh angle/hook sets for new batches. Optional `angle_hooks` / `angle_overlays` / `angle_visuals` / `angle_settings` maps and `cta` sharpen stock text by angle id. | `ready_for_angle_pick`: present 3 and wait. Returns `reject` if the optional `idea` is weak. |
| `write_video_prompts` | Writes 3 video prompt packs for Kling, Higgsfield, Veo, and Runway. Each shot is 3–5 seconds with framing, lighting, movement, action, pacing, overlay plan, and negative prompt. Optional override maps, `cta`, and `shot_overrides` (partial shot objects per angle) keep packs aligned with the product and plan. | Three different hooks and visual settings. No text rendered by the model. |
| `draft_posts` | Drafts Instagram, TikTok, YouTube Shorts, X, blog, or landing-page copy with `queue_fields` ready to schedule. | Instagram max 5 hashtags; Trial Reel fallback below 1,000 followers; X posts ≤ 280 characters; YT max 3 hashtags. |
| `schedule_post` | Adds a post to the tracker. Omit `scheduled_for` for the next safe slot. | Blocks repeated opening hooks and cooldown violations. |
| `get_next_slot` | Shows the next safe UTC slot, random gap window, and the `hook_to_avoid`. | Use before writing or queueing a new hook. |
| `list_queue` | Lists posts, optionally by status or platform. | — |
| `cancel_post` | Cancels a queued or failed post. | Published and in-flight posts are not cancelled. |
| `log_metrics` | Saves `views`, `skip_rate` (0–1), `avg_watch_time`, `shares`, `clicks`, plus optional extras. | Merges into the post and rewrites `queue.json`. |
| `pull_analytics` | Local snapshot: totals, rates, by-platform, by-angle, top posts. | Reads metrics logged in the tracker. |
| `analyze_winners` | Ranks hooks and angles, names winners to repeat, weak groups to retire, and the next batch. | Returns `no_data` instead of inventing winners; reports confidence. |
| `discover_microtool_niches` | Scores zero-backend calculator, converter, generator, and checker ideas across `target_verticals` for any `brand_anchor`, with funnel paths and UTM sources. | Brand-agnostic parameters; scores are heuristics, not search-volume data. |
| `scaffold_microtool_site` | Writes a static, Cloudflare Pages–ready site bundle: interactive vanilla tool, 3 embedded SEO articles, `sitemap.xml`, `WebApplication` JSON-LD, attributed alt text, and UTM CTA links to `social_hub`. | `apply=true` (deploy) and `buy_domain=true` require approval. Local build is the default. |
| `generate_seo_blog_cluster` | Writes 1,200+ word problem/solution articles (Markdown + HTML) with `BlogPosting` + `FAQPage` JSON-LD and cross-links across the tool network. | One keyword per article; `invalid_input` on empty keywords or brand. |
| `plan_full_youtube_video` | Long-form blueprint: 3 hook variants, chapter pacing with cues for screen recordings and B-roll, 3 titles, thumbnail brief, description, tags, and a pinned comment funnel CTA. | 7 chapters / 420 seconds total; one UTM-tagged CTA link. Unknown angle returns `invalid_angle`. |
| `launch_micro_ad_test` | Stubbed Meta or Google ad-test launcher with a PAUSED campaign payload and CPC/CTR kill-switch rules. | `daily_budget > 0` requires `approval_token`; budget 0 returns `draft_no_spend`. Never calls ad APIs. |
| `queue_programmatic_billboard` | Stubbed DOOH bid queue for Blip, AdQuick, Vistar, or programmatic providers, gated by ROI thresholds. | Requires `approval_token`, then ROI gate (CPM ≤ $25, CTR ≥ 0.15%, ROAS ≥ 2.0). Never calls billboard APIs. |

All tools return `{"ok": false, "error": {"code": "...", "message": "..."}}` on a guardrail or input failure.

### Example agent flow

```text
User: "Make a TikTok ad for GlowMint, an AI skincare routine app for busy men. Say we're excited to launch."

Agent: calls evaluate_idea(idea="We're excited to launch GlowMint...", idea_type="video", product="GlowMint: AI skincare routine app for busy men", platform="tiktok")
       verdict = reject -> "This will flop: It sounds like a press release..." + 3 alternatives -> WAIT.

User: picks alternative 2.

Agent: write_video_prompts(...) -> draft_posts(...) -> get_next_slot(...) -> schedule_post(...)
       Reports: "Queued tik-xxxx for 2026-12-21T18:42:00Z, X-minute cooldown, next hook to avoid is ..."
```

---

## Universal growth engine (brand-agnostic)

Nothing in the server or skill is tied to one brand, product, or niche. Every tool takes the brand inputs as parameters.

### Intake

| Field | Meaning |
| --- | --- |
| `brand_anchor` | The single name every asset ties back to (person or brand). Required on every micro-tool call. |
| `social_hub` | Where every CTA sends people: a URL string, or an object of platform handles/URLs (`{"instagram": "@brand", "youtube": "youtube.com/@brand", "website": "https://brand.com"}`). |
| `target_verticals` | 1–12 niches the brand wants to own (alcohol, video games, software, local services, and so on). |
| `mode` | `organic_only`, `microtool_swarm`, or `paid_scale`. |

### Modes

| Mode | What runs |
| --- | --- |
| `organic_only` | Daily short-form loop: gate → 3-angle plan → prompts → native drafts → queue → measure → iterate. |
| `microtool_swarm` | Micro-tool batch: gate → discover niches → scaffold sites → SEO blog cluster → YouTube blueprint → CTA posts → queue → audit. |
| `paid_scale` | Organic loop plus stubbed ad tests and billboard queueing, only with human approval. |

### Micro-tool batch loop

1. Gate the batch idea with `evaluate_idea`. A `reject` stops the batch until the user picks one of the 3 sharper angles or overrides.
2. `discover_microtool_niches(brand_anchor, target_verticals, count=10)` returns ranked calculator, converter, generator, and checker ideas. Each idea carries a funnel path to the brand's social hub. Scores are deterministic heuristics (zero-backend fit, search intent, utility clarity, build speed, shareability), not search-volume data.
3. `scaffold_microtool_site(niche_spec, brand_anchor, social_hub, out_dir="spawned_sites")` writes a static Cloudflare Pages–friendly bundle: `index.html`, `styles.css`, `app.js`, `robots.txt`, `sitemap.xml`, `_headers`, an SVG preview, and 3 embedded SEO articles under `blog/`. The tool runs client-side with no backend. Every outbound CTA carries `utm_source=<brand>_tool_XX`.
4. `generate_seo_blog_cluster(tool_spec, brand_anchor, target_keywords, sibling_tools=[...])` writes one 1,200+ word problem/solution article per keyword, with `BlogPosting` + `FAQPage` JSON-LD and cross-links to sibling tools.
5. `plan_full_youtube_video(tool_spec, brand_anchor, angle)` returns 3 hooks, continuous chapter pacing (plus `youtube_chapters`), B-roll and screen-recording cues, 3 title options, a thumbnail brief, description, tags, and a pinned comment funnel CTA.
6. Draft short-form posts with `draft_posts`, pointing each hook at the tool's outcome, then schedule with `get_next_slot` and `schedule_post`.
7. Run `scripts/audit_campaign_bundle.py` on the batch. Fix every reported issue before delivery.

### Example batch

```text
User: "I'm Nova Labs. I want to blow up in local services and software. Run the Trojan Socials skill in microtool_swarm mode."

Agent: evaluate_idea(...) -> approve
       discover_microtool_niches(brand_anchor="Nova Labs", target_verticals=["local services", "software"], count=10)
       scaffold_microtool_site(niche_spec=ideas[0], brand_anchor="Nova Labs", social_hub={"website": "https://novalabs.example"})
       generate_seo_blog_cluster(tool_spec=ideas[0], brand_anchor="Nova Labs", target_keywords=[...])
       plan_full_youtube_video(tool_spec=ideas[0], brand_anchor="Nova Labs", angle="problem_solution")
       draft_posts(...) -> get_next_slot(...) -> schedule_post(...)
       scripts/audit_campaign_bundle.py --sites-dir spawned_sites --brand-anchor "Nova Labs"
```

## Approval gates (`require_human_approval`)

| Action | Tool call | Without approval |
| --- | --- | --- |
| Domain purchase | `scaffold_microtool_site(..., buy_domain=true)` | `approval_required` |
| Production deploy | `scaffold_microtool_site(..., apply=true)` or `wrangler pages deploy` / Cloudflare Pages production | `approval_required` |
| Ad spend > $0 | `launch_micro_ad_test(site_url, daily_budget=..., approval_token=...)` | `approval_required` |
| Billboard spend > $0 | `queue_programmatic_billboard(zip_code, creative_asset, max_budget, ..., approval_token=...)` | `approval_required` or `roi_threshold_not_met` |

How to approve:

- Set `TROJAN_APPROVAL_TOKEN` in `.env` or the environment and pass the same string as `approval_token`. In this mode a bare `approved=true` flag or sentinel word is rejected (`reason: "flag_needs_token"`).
- When `TROJAN_APPROVAL_TOKEN` is not set, pass `approval_token="APPROVED"` (or `HUMAN_APPROVED` / `I_APPROVE`), or `approved=true` on ad tests.
- All six new tools validate inputs before the approval gate. `launch_micro_ad_test` with `daily_budget=0` returns a `draft_no_spend` plan without approval.

**Stubs, not live execution.** These tools never call Cloudflare, registrars, Meta, Google, or billboard networks. `apply=false` builds files locally (`local_build_only`). Even approved calls return stubbed next steps with `live_calls_made: 0`:

| Tool | Approved status | Notes |
| --- | --- | --- |
| `scaffold_microtool_site` | `approved_not_deployed`; domain `approved_not_purchased` | Shows the deploy/registrar payload and the exact manual next step. |
| `launch_micro_ad_test` | `approved_stub_ready` | PAUSED Meta or Google campaign payload, CPC/CTR kill-switch rules (defaults: CPC > $1.00 or CTR < 1.00% → pause), no performance predictions. |
| `queue_programmatic_billboard` | `queued_stub` | ROI gate first: CPM ≤ $25, CTR ≥ 0.15%, projected ROAS ≥ 2.0 from caller-supplied projections. Missing or failing projections return `roi_threshold_not_met`. |

## Entity and audit hygiene

- **JSON-LD:** every tool page has `WebApplication` schema with `creator.name` equal to `brand_anchor` and `creator.sameAs` listing the `social_hub` URLs. Embedded articles use `BlogPosting` and `FAQPage` schema with the same author.
- **Audit markers:** `<meta name="built-by" content="<brand_anchor>">` and an `X-Built-By` header in `_headers`.
- **Alt text:** `<UI description> — built by <brand_anchor>` (for example `UI preview of the calculator form and result card — built by Nova Labs`). No stuffing.
- **Sitemap:** clean `<loc>` and `<lastmod>` entries, no query strings, no keyword-stuffed slugs. Blog slugs are capped at 6 words.
- **UTM:** every CTA link uses `?utm_source=<brand>_tool_XX&utm_medium=<channel>&utm_campaign=<slug>&utm_content=...` (for example `utm_source=rich_rico_tool_01`).

### `scripts/audit_campaign_bundle.py`

```bash
# Validate the bundled Auto DJ example against its frozen queue snapshot
python scripts/audit_campaign_bundle.py
# same, with explicit paths
python scripts/audit_campaign_bundle.py --dir examples/auto-dj-week-1 --queue examples/auto-dj-week-1/queue.json

# Audit your live queue against the bundled example plan
python scripts/audit_campaign_bundle.py --queue queue.json

# Validate spawned micro-tool sites against the expected brand anchor
python scripts/audit_campaign_bundle.py --skip-campaign --sites-dir spawned_sites --brand-anchor "Nova Labs"

# Audit both at once (JSON on stdout)
python scripts/audit_campaign_bundle.py --sites-dir spawned_sites --brand-anchor "Nova Labs"
```

The live root `queue.json` starts as an empty seed and is rewritten by the queue store as you schedule posts. The bundled example keeps its own frozen `examples/auto-dj-week-1/queue.json` snapshot, so live queue changes never break the example audit.

Campaign checks: CTA parity across `plan.json`, `video_prompts.json`, `drafts.json`, `schedule_post_calls.json`, and the queue file (default: the bundled snapshot); platform-specific CTA variants (bio / description / profile) must resolve to the same offer; on-screen end card equals the CTA; hooks match across plan, prompts, and queue; call ↔ queue alignment; and `media_url=""` must carry `metadata.media_status="awaiting_render"`.

Site checks: valid `sitemap.xml` with `<loc>`/`<lastmod>` and readable slugs; JSON-LD `WebApplication` creator and `sameAs` matching `brand_anchor` and `social_hub`; attributed natural alt text; UTM-tagged outbound links with one consistent `utm_source`; `built-by` meta tag and `X-Built-By` header parity; blog `FAQPage` schema.

Exit codes: `0` clean, `1` issues found, `2` invalid input. Output is JSON with `ok`, `issue_count`, `campaign`, and `sites`.

---

## How the guardrails work

### Bad Idea Rejection Protocol

`evaluate_idea` flags weak first-two-second hooks, ad-speak, generic listicles, cosmetic website changes, company-update blog topics, and spammy posting schedules. A weak idea gets `verdict: "reject"`, a 1–2 sentence diagnosis, and exactly 3 alternatives. The agent must wait for the user to pick one or say "override".

The rules are duplicated in `SKILL.md` and `AGENTS.md` so the agent follows them even when it does not call the tool.

### Randomized cooldowns

- Same platform gap: random integer from `TROJAN_COOLDOWN_MIN_MINUTES` to `TROJAN_COOLDOWN_MAX_MINUTES` (default **90–240** minutes).
- Different platform gap: at least `TROJAN_GLOBAL_MIN_GAP_MINUTES` (default **15** minutes).
- Omit `scheduled_for` in `schedule_post` to let the queue choose a safe random slot.
- Explicit times are validated against the minimum same-platform gap and the global gap. Past times are rejected.
- `publishing`, `published`, `failed`, and `queued` posts hold their slot. Cancelled posts do not.

### Hook rotation

The new `hook_used` is compared with the latest non-cancelled post on the same platform. Comparison ignores case and punctuation. A match returns `error.code = "hook_repeat"`, and the agent must rewrite the first two seconds or pick another angle.

Hooks are separated per platform, so the same creative can run natively on TikTok and Instagram with platform-specific drafting. The rotation check still applies on each platform.

### Tracker fields

Each post stores:

`post_id`, `platform`, `hook_used`, `video_angle`, `status`, `scheduled_for`, `metrics` (`views`, `skip_rate`, `avg_watch_time`, `shares`, `clicks`), plus caption, hashtags, CTA, media URL, keywords, thread, trial fields, cooldown, remote id, error, and timestamps.

SQLite `queue.db` is the source of truth. `queue.json` is a mirror for inspection and Git-based cloud runs. Do not hand-edit either file to skip a guardrail.

### Analyze winners

`analyze_winners` scores posts with logged metrics from 0 to 100:

| Signal | Weight |
| --- | --- |
| Relative views (against the best post in the tracker) | 25% |
| Relative average watch time | 20% |
| Retention = `1 - skip_rate` | 20% |
| Share rate, capped at 5% | 20% |
| Click rate, capped at 3% | 15% |

It returns `double_down_hooks`, `double_down_angles`, `retire_or_fix`, `insufficient_data`, `top_posts`, `confidence`, and `recommended_next_batch`.

- Fewer than 3 scored posts (or no hook with 2 samples) → `low` confidence.
- A winning group has fewer than 3 samples → `medium`.
- Otherwise → `high`, still limited to comparison inside this tracker.

Use `min_samples=3` after you have enough posts to filter one-off hooks. Never invent metrics; scores are only as good as the numbers you log.

---

## Platform rules enforced (December 2026)

### Instagram Reels / Trial Reels

- Maximum **5 hashtags**; extra tags are dropped and listed in `hashtags_dropped`.
- Searchable keywords are woven naturally into the caption and on-screen text.
- Trial Reels use `trial_params: {"graduation_strategy": "MANUAL" | "SS_PERFORMANCE"}` on a `media_type=REELS` container.
- Below `IG_TRIAL_MIN_FOLLOWERS` (default **1,000**), the draft and publisher use a **regular Reel** and omit `trial_params`.
- When live and the follower count is unknown, `publish_instagram.py` reads `followers_count` before creating the container.
- If Meta refuses a trial container, the publisher retries once as a regular Reel when `IG_TRIAL_FALLBACK_ON_ERROR=true`.
- `trial_params` follows Meta's Instagram Content Publishing guide. The 1,000-follower floor is this toolkit's conservative default; Meta's native eligibility can be lower for some professional accounts. Change `IG_TRIAL_MIN_FOLLOWERS` only if you know your account qualifies.

### TikTok and YouTube Shorts

- Native 9:16, on-screen hook text from frame one, spoken hook on the same beat.
- Loop ending or one specific comment prompt; no "like and subscribe" opener.
- YouTube Shorts: title ≤ 100 characters, max 3 hashtags, hook-led title.

### X

- Every post ≤ 280 characters. Thread target 4–8 posts.
- Post 1 stands alone and has no link. Link goes last.
- Auto hashtags are off; user-supplied tags are capped at 2 and dropped if they do not fit.

### Blog and landing page

- Blog: one search intent; primary keyword in title, H1, meta description, and first 100 words; title ≤ 60 characters; meta description ≤ 155; outline, FAQ, proof placeholder, CTA, and schema hints.
- Landing page: outcome-led hero, proof points, three-step mechanism, objections, FAQ, SEO title and description.
- Tool drafts are scaffolds. Replace the proof placeholder with real examples and expand the blog before publishing.

Platform rules change. The Meta and X documentation used for this build is linked at the end of this file.

---

## Scripts

All scripts load `.env` from the project root and print JSON. Run them from the project root with the virtualenv active.

### `queue_manager.py`

```bash
# Add a post. Omit --scheduled-for to get the next safe random slot.
python scripts/queue_manager.py add \
  --platform tiktok \
  --hook "Before GlowMint vs. after GlowMint. The difference is obvious." \
  --angle before_after \
  --media-url "https://cdn.example.com/reels/glowmint.mp4" \
  --title "GlowMint before/after" \
  --caption "A practical breakdown..." \
  --hashtags "#Skincare,#Routine,#GlowMint"

python scripts/queue_manager.py list
python scripts/queue_manager.py list --status queued --json
python scripts/queue_manager.py show --post-id tik-xxxxxxxx
python scripts/queue_manager.py next-slot --platform tiktok
python scripts/queue_manager.py cancel --post-id tik-xxxxxxxx

# Log real metrics. skip-rate is a fraction 0-1.
python scripts/queue_manager.py metrics \
  --post-id tik-xxxxxxxx \
  --views 12000 --skip-rate 0.31 --avg-watch-time 9.4 --shares 84 --clicks 190

# Manual platforms (TikTok / YouTube Shorts): mark after posting by hand.
python scripts/queue_manager.py mark --post-id tik-xxxxxxxx --status published --remote-id "https://tiktok.com/..."
python scripts/queue_manager.py mark --post-id tik-xxxxxxxx --status failed --error "Reason"

python scripts/queue_manager.py export
python scripts/queue_manager.py audit
```

For X threads, pass `--thread "post 1" --thread "post 2" ...` or `--thread-file thread.json`. For rich queue fields from `draft_posts`, save `queue_fields` to JSON and pass the parts:

```bash
python scripts/queue_manager.py add \
  --platform instagram \
  --hook "$HOOK" --angle "$ANGLE" \
  --caption "$CAPTION" \
  --hashtags "#Skincare,#Routine,#GlowMint" \
  --trial-graduation MANUAL --trial-fallback \
  --media-url "https://cdn.example.com/reels/glowmint.mp4" \
  --metadata-json '{"source":"agent"}'
```

Using the MCP `schedule_post` tool with `queue_fields` is less error-prone, because it carries metadata, thread, keywords, and trial flags together.

### `cooldown_guard.py`

```bash
# Check a hook and preview the next safe slot.
python scripts/cooldown_guard.py check --platform instagram --hook "A brand new opening line."

# Check a specific UTC time.
python scripts/cooldown_guard.py check --platform instagram --hook "A brand new opening line." --scheduled-for 2026-12-21T18:00:00Z

python scripts/cooldown_guard.py next --platform instagram
python scripts/cooldown_guard.py audit
```

Exit codes: `0` allowed/clean, `1` blocked/violations, `2` invalid input.

### `upload_media.py`

```bash
# Preview without credentials:
python scripts/upload_media.py ./reel.mp4 --dry-run

# Live upload (needs storage env):
python scripts/upload_media.py ./reel.mp4 --key socials/2026/12/reel.mp4
```

Uses the official S3 API through `boto3`. Works with AWS S3 (`S3_*` variables, optional `S3_ENDPOINT_URL`) or Cloudflare R2 (`R2_ACCOUNT_ID`, `R2_BUCKET`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_PUBLIC_BASE_URL`). Set a public base URL so the printed link can be used as `media_url`.

### `publish_instagram.py`

```bash
# Preview the exact container payload. No network call, no state change.
python scripts/publish_instagram.py --post-id ig-xxxxxxxx --dry-run --followers-count 850

# Live:
python scripts/publish_instagram.py --post-id ig-xxxxxxxx
```

Flow: resolve trial eligibility → `POST /{IG_USER_ID}/media` → poll container status → `POST /{IG_USER_ID}/media_publish` → mark post `published` with the media id. Uses `IG_ACCESS_TOKEN` or `META_ACCESS_TOKEN`, `IG_USER_ID`, `IG_GRAPH_BASE_URL`, and `META_GRAPH_API_VERSION`.

Errors mark the post `failed` with the platform message. If the trial container is refused, it retries once as a regular Reel when fallback is enabled.

### `publish_x.py`

```bash
python scripts/publish_x.py --post-id x-xxxxxxxx --dry-run
python scripts/publish_x.py --post-id x-xxxxxxxx
```

Requires `X_USER_ACCESS_TOKEN` (OAuth 2.0 user-context token). If `media_url` is set, it downloads the video and uses the v2 chunked media flow: `POST /2/media/upload/initialize`, `POST /2/media/upload/{id}/append`, `POST /2/media/upload/{id}/finalize`, then `GET /2/media/upload?command=STATUS`. Posts are created with `POST /2/tweets`, chained with `reply.in_reply_to_tweet_id`. Set `metadata.x_media_id` to reuse an existing X media id instead of uploading.

If a thread fails mid-way, the error names the tweet ids already posted. Check the account and decide whether to continue manually before retrying.

### `publish_blog.py`

```bash
python scripts/publish_blog.py --post-id blo-xxxxxxxx --dry-run
python scripts/publish_blog.py --post-id blo-xxxxxxxx
```

Writes `BLOG_OUTPUT_DIR/<slug>.md` (default `published/blog/`) with front matter: title, slug, description, date, tags, optional canonical URL and keywords. Feed that folder to your static-site generator and deploy with your own pipeline. No third-party bot or unofficial endpoint is involved.

### `run_due.py`

```bash
python scripts/run_due.py --dry-run
python scripts/run_due.py --limit 1
python scripts/run_due.py --platform instagram --limit 1
python scripts/run_due.py --dry-run --now 2026-12-21T18:00:00Z
```

Processes due queued posts for **instagram**, **x**, and **blog** only. Default limit is 1. Due TikTok and YouTube Shorts posts stay queued for manual posting. If a publisher fails before marking the post, the runner marks it `failed` so it never sticks in `publishing`.

---

## Optional cloud autopost (GitHub Actions)

`.github/workflows/autopost.yml` runs `scripts/run_due.py --limit 1` every 30 minutes for free on GitHub Actions. Scheduled runs are skipped until you enable them.

### Setup

1. Make `trojan-socials/` its own repository root and push it to GitHub. The workflow file must be at the repository root under `.github/workflows/`. If this folder lives inside a monorepo, copy the workflow to the monorepo root and set `defaults.run.working-directory: trojan-socials`.
2. In **Settings → Actions → General → Workflow permissions**, allow **Read and write permissions** so the workflow can commit updated queue state. Branch protection can block this push; allow the bot or adjust the rules.
3. Add **Secrets** (Settings → Secrets and variables → Actions → Secrets):
   - `IG_USER_ID`, `IG_ACCESS_TOKEN` (or `META_ACCESS_TOKEN`)
   - `X_USER_ACCESS_TOKEN`
4. Add optional **Variables** to override defaults:
   - `AUTOPOST_ENABLED=true` — required to turn on the 30-minute schedule.
   - `IG_GRAPH_BASE_URL`, `META_GRAPH_API_VERSION`, `IG_TRIAL_MIN_FOLLOWERS`, `IG_TRIAL_FALLBACK_ON_ERROR`
   - `X_API_BASE_URL`, `BLOG_PUBLIC_BASE_URL`
   - `TROJAN_COOLDOWN_MIN_MINUTES`, `TROJAN_COOLDOWN_MAX_MINUTES`, `TROJAN_GLOBAL_MIN_GAP_MINUTES`
5. Commit and push `queue.db` and `queue.json` once so the first cloud run has your queue. Locally, `queue.db` is gitignored; force-add it when syncing: `git add -f queue.db queue.json`.

### How state persists

The runner is ephemeral. After each live run, the workflow commits `queue.db`, `queue.json`, and `published/` back to the repository with `[skip ci]`. The next run checks out that state. If publishing fails, the post is marked `failed`, and the state commit still runs so the same failing post is not retried every 30 minutes.

### Important cloud caveats

- **Single writer.** Do not run the local scheduler and GitHub Actions against the same queue at the same time. Pull after cloud runs before working locally; push local queue changes before going offline.
- **Manual runs default to dry-run.** Actions → Trojan Socials Autopost → Run workflow. Untick `dry_run` to publish.
- **Cron can be delayed.** GitHub schedules are best-effort; `run_due.py` publishes only posts that are due, so a delay does not break cooldown order.
- **No secrets are stored in queue state.** Do not put tokens in captions, metadata, or media URLs.
- **TikTok and YouTube Shorts are not auto-posted.** Use manual posting and `queue_manager.py mark`.

---

## Configuration

Copy `.env.example` to `.env`. Environment variables override `.env`.

| Variable | Default | Purpose |
| --- | --- | --- |
| `TROJAN_QUEUE_DB` | `queue.db` | SQLite tracker path. |
| `TROJAN_QUEUE_JSON` | `queue.json` | JSON mirror path. |
| `TROJAN_COOLDOWN_MIN_MINUTES` / `TROJAN_COOLDOWN_MAX_MINUTES` | `90` / `240` | Random same-platform gap window. |
| `TROJAN_GLOBAL_MIN_GAP_MINUTES` | `15` | Minimum gap between posts on different platforms. |
| `TROJAN_APPROVAL_TOKEN` | — | When set, deploy, domain, ad, and billboard calls require this exact token as `approval_token`; bare `approved=true` flags and sentinel words are refused. |
| `TROJAN_MCP_TRANSPORT` | `stdio` | `stdio` or `http`. |
| `TROJAN_MCP_HOST` / `TROJAN_MCP_PORT` | `127.0.0.1` / `8765` | Local HTTP transport binding. |
| `IG_USER_ID` | — | Instagram professional account id. |
| `IG_ACCESS_TOKEN` / `META_ACCESS_TOKEN` | — | Meta Graph API token; `IG_ACCESS_TOKEN` wins. |
| `IG_GRAPH_BASE_URL` | `https://graph.facebook.com` | Use `https://graph.instagram.com` for Instagram Login. |
| `META_GRAPH_API_VERSION` | `v27.0` | Graph API version. |
| `IG_TRIAL_MIN_FOLLOWERS` | `1000` | Below this, use a regular Reel. |
| `IG_TRIAL_FALLBACK_ON_ERROR` | `true` | Retry once as a regular Reel if Meta refuses a trial container. |
| `IG_POLL_INTERVAL_SECONDS` / `IG_POLL_TIMEOUT_SECONDS` | `5` / `300` | Container status polling. |
| `X_USER_ACCESS_TOKEN` | — | X OAuth 2.0 user-context token. |
| `X_API_BASE_URL` | `https://api.x.com/2` | X API base. |
| `X_UPLOAD_TIMEOUT_SECONDS` / `X_MAX_MEDIA_MB` | `600` / `512` | Video upload guardrails. |
| `S3_*` / `R2_*` | — | Storage credentials and public URL base for `upload_media.py`. `S3_REGION` defaults to `auto` with an endpoint (R2) or `us-east-1` for AWS S3; set it explicitly for AWS. |
| `BLOG_OUTPUT_DIR` | `published/blog` | Markdown output folder. |
| `BLOG_PUBLIC_BASE_URL` | — | Canonical URL base for blog posts. |
| `KLING_API_KEY`, `HIGGSFIELD_API_KEY`, `VEO_API_KEY`, `RUNWAY_API_KEY` | — | Reserved for your own video generation workflow. The MCP server only writes prompts. |

Never commit `.env`. `.gitignore` excludes it, local databases, and generated output.

---

## Testing and checks

```bash
# Full smoke test: in-memory MCP tools, guardrails, and a real stdio subprocess handshake.
python tests/test_smoke.py

# Compile every Python file.
python -m compileall -q trojan_core mcp_server scripts tests

# Dry-run CLI checks without keys.
python scripts/queue_manager.py next-slot --platform tiktok
python scripts/publish_instagram.py --post-id <id> --dry-run --followers-count 850
python scripts/publish_x.py --post-id <id> --dry-run
python scripts/publish_blog.py --post-id <id> --dry-run
python scripts/run_due.py --dry-run

# Audit the bundled example against queue.json.
python scripts/audit_campaign_bundle.py
```

The test suite (`tests/test_smoke.py`, 6 tests) covers: all 17 tools registered over both in-memory and real stdio transports; the 11 core tools and guardrails (weak-idea rejection with 3 alternatives; 3-angle plans and variant rotation; 3–5 second shot prompts; Instagram max-5 hashtags and Trial fallback below 1,000 followers; X ≤ 280 characters; blog SEO limits; queue cooldowns, hook rotation, metrics, analytics, winners, and the `queue.json` mirror); niche discovery for a dynamic brand; scaffolding plus JSON-LD, alt text, sitemap, and UTM checks for two unrelated brand anchors; approval gates (flag, sentinel, env token, invalid inputs); SEO cluster and YouTube blueprint structure; ad test and billboard ROI gates; and the audit script against clean and tampered campaign and site bundles, including `examples/auto-dj-week-1/` with its 12 `awaiting_render` posts and frozen queue snapshot (while the live `queue.json` seed stays empty).

---

## Honest limitations

- **Live publishing was not tested against real accounts in this build.** The Instagram, X, and blog scripts were tested with dry-runs and local state; live calls need your approved developer apps, tokens, and accounts. Run every publisher with `--dry-run` first.
- **Publishing stubs, not a full social media manager.** There is no retry queue, media library, comment management, or multi-account support.
- **TikTok and YouTube Shorts direct publishing is not included.** Official posting APIs require separate approval and setup. Auto-post covers Instagram, X, and blog; TikTok and YouTube Shorts stay queued until you post manually and mark them.
- **Analytics are local.** `pull_analytics` and `analyze_winners` read metrics you log from native dashboards. They do not scrape or pull platform insights automatically.
- **Video generators are prompt targets.** The MCP server writes ready-to-feed prompts; it does not call Kling, Higgsfield, Veo, or Runway. The reserved API key variables are for your own integration.
- **Generated copy is a strategist scaffold.** Deterministic templates cannot know your real proof, prices, or voice. The agent should sharpen hooks and replace proof placeholders with verified facts before publishing.
- **The idea gate is heuristic.** It catches common weak patterns. The agent must still exercise judgment from `SKILL.md` and `AGENTS.md`.
- **Cloud state uses Git as a single-writer store.** Binary `queue.db` conflicts can occur if two writers push at once. Keep one active scheduler at a time.
- **Micro-tool deploy, domain, ad, and billboard calls are stubs.** No domain is bought, nothing is deployed, and no money is spent. Approved calls return the exact payload and manual next step. Live Cloudflare, registrar, Meta, and Google Ads execution is yours to wire up.
- **Niche scores are heuristics.** `discover_microtool_niches` ranks ideas with fixed weights (zero-backend fit 30%, search intent 25%, utility clarity 20%, build speed 15%, shareability 10%). Validate demand with real keyword and SERP data before scaling.
- **Generated sites and articles are scaffolds.** The embedded vanilla tool runs client-side, but the copy, FAQ answers, and examples are templates. Add real proof and review every page before publishing. The generated UI was not browser-tested in this build.
- **Billboard ROI uses caller-supplied projections.** The gate checks your numbers (CPM, CTR, ROAS); it does not verify them.

---

## Security

- No secrets are hardcoded anywhere. Use `.env` or environment variables.
- `.env` is gitignored. Do not paste tokens into queue captions, metadata, issues, or chat.
- The MCP stdio server is for local desktop agents. The optional HTTP transport binds to `127.0.0.1` and has no auth layer.
- Official APIs only. No browser automation, scraping of logged-in pages, or third-party bot services.
- Generated content can be wrong. Review claims, links, and media before publishing.

---

## References

Platform behavior changes. These are the official sources checked for the December 2026 rules in this skill:

- Meta — Instagram Platform Content Publishing (Reels, Trial Reels `trial_params`, rate limits): <https://developers.facebook.com/documentation/instagram-platform/content-publishing>
- Meta — IG User Media reference (`trial_params.graduation_strategy`): <https://developers.facebook.com/docs/instagram-api/reference/ig-user/media>
- Meta — IG Media Publish reference: <https://developers.facebook.com/docs/instagram-api/reference/ig-user/media_publish>
- X — Create or Edit Post: <https://docs.x.com/x-api/posts/create-post>
- X — Chunked Media Upload: <https://docs.x.com/x-api/media/quickstart/media-upload-chunked>

## License

MIT. See [`LICENSE`](LICENSE).

Built as **Trojan Socials Skill by Rich Rico**.
