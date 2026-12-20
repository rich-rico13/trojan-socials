#!/usr/bin/env python3
"""Smoke tests for the Trojan Socials engine, MCP tools, and real stdio startup.

Run with:
    python tests/test_smoke.py
    python -m unittest discover -s tests -p "test_*.py"
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from datetime import timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from trojan_core.utils import parse_iso, utc_now  # noqa: E402

EXPECTED_TOOLS = {
    "evaluate_idea",
    "generate_promo_plan",
    "write_video_prompts",
    "draft_posts",
    "schedule_post",
    "get_next_slot",
    "list_queue",
    "cancel_post",
    "log_metrics",
    "pull_analytics",
    "analyze_winners",
    "discover_microtool_niches",
    "scaffold_microtool_site",
    "generate_seo_blog_cluster",
    "plan_full_youtube_video",
    "launch_micro_ad_test",
    "queue_programmatic_billboard",
}

ENV_KEYS = (
    "TROJAN_QUEUE_DB",
    "TROJAN_QUEUE_JSON",
    "TROJAN_COOLDOWN_MIN_MINUTES",
    "TROJAN_COOLDOWN_MAX_MINUTES",
    "TROJAN_GLOBAL_MIN_GAP_MINUTES",
    "TROJAN_APPROVAL_TOKEN",
    "IG_TRIAL_MIN_FOLLOWERS",
    "IG_TRIAL_FALLBACK_ON_ERROR",
    "TROJAN_MCP_TRANSPORT",
    "IG_USER_ID",
    "IG_ACCESS_TOKEN",
    "META_ACCESS_TOKEN",
    "X_USER_ACCESS_TOKEN",
    "BLOG_OUTPUT_DIR",
    "BLOG_PUBLIC_BASE_URL",
)


def _data(result: Any) -> dict[str, Any]:
    """Read a FastMCP CallToolResult whether .data is a dict or JSON text."""
    data = getattr(result, "data", None)
    if isinstance(data, dict):
        return data
    for block in getattr(result, "content", []) or []:
        text = getattr(block, "text", None)
        if text:
            try:
                parsed = json.loads(text)
                if isinstance(parsed, dict):
                    return parsed
            except ValueError:
                pass
    raise AssertionError(f"Could not read dict data from tool result: {result!r}")


class TrojanSocialsSmokeTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self._saved = {key: os.environ.get(key) for key in ENV_KEYS}
        self._tmp = tempfile.TemporaryDirectory(prefix="trojan-socials-test-")
        self.tmp_path = Path(self._tmp.name)
        os.environ["TROJAN_QUEUE_DB"] = str(self.tmp_path / "queue.db")
        os.environ["TROJAN_QUEUE_JSON"] = str(self.tmp_path / "queue.json")
        os.environ["TROJAN_COOLDOWN_MIN_MINUTES"] = "90"
        os.environ["TROJAN_COOLDOWN_MAX_MINUTES"] = "240"
        os.environ["TROJAN_GLOBAL_MIN_GAP_MINUTES"] = "15"
        os.environ["IG_TRIAL_MIN_FOLLOWERS"] = "1000"
        os.environ["IG_TRIAL_FALLBACK_ON_ERROR"] = "true"
        os.environ["TROJAN_MCP_TRANSPORT"] = "stdio"
        os.environ["BLOG_OUTPUT_DIR"] = str(self.tmp_path / "blog")
        os.environ["BLOG_PUBLIC_BASE_URL"] = "https://example.com/blog"
        for key in ("IG_USER_ID", "IG_ACCESS_TOKEN", "META_ACCESS_TOKEN", "X_USER_ACCESS_TOKEN", "TROJAN_APPROVAL_TOKEN"):
            os.environ.pop(key, None)

    def tearDown(self) -> None:
        self._tmp.cleanup()
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    async def test_in_memory_tools_and_guardrails(self) -> None:
        from fastmcp import Client

        from mcp_server.server import mcp

        product = "GlowMint: AI skincare routine app for busy men"
        audience = "busy men"
        offer = "Start free"

        async with Client(mcp) as client:
            tools = await client.list_tools()
            names = {tool.name for tool in tools}
            self.assertTrue(EXPECTED_TOOLS.issubset(names), f"Missing tools: {EXPECTED_TOOLS - names}")

            # 1. Weak idea is rejected with exactly 3 sharper alternatives.
            weak = _data(
                await client.call_tool(
                    "evaluate_idea",
                    {
                        "idea": "We're excited to announce our new app! Check out our website and buy now!",
                        "idea_type": "video",
                        "product": product,
                        "platform": "tiktok",
                        "goal": "reach",
                    },
                )
            )
            self.assertEqual(weak["verdict"], "reject")
            self.assertEqual(len(weak["alternatives"]), 3)
            self.assertTrue(weak["why_it_will_flop"])
            self.assertIn("WAIT", weak["next_step"])

            # 2. Valid brief -> 3 distinct angles with the full viral-first structure.
            plan = _data(
                await client.call_tool(
                    "generate_promo_plan",
                    {
                        "product": product,
                        "platform": "instagram",
                        "goal": "shares",
                        "audience": audience,
                        "offer": offer,
                    },
                )
            )
            self.assertEqual(plan["verdict"], "approve")
            self.assertEqual(plan["status"], "ready_for_angle_pick")
            angles = plan["angles"]
            self.assertEqual(len(angles), 3)
            self.assertEqual(len({a["angle_id"] for a in angles}), 3)
            self.assertEqual(len({a["hook_used"] for a in angles}), 3)
            for angle in angles:
                self.assertEqual(set(angle["first_2s_hook"]), {"visual", "overlay", "spoken"})
                self.assertGreaterEqual(len(angle["retention_loop"]), 4)

            # Optional hook/overlay overrides sharpen stock angles and stay in sync.
            sharp_hook = "Raw demo in. Club flip out — stems, build-up, and drop."
            sharp_overlay = "RAW DEMO → CLUB FLIP"
            sharp_visual = "Split-screen: raw demo waveform on the left, club flip waveform on the right."
            sharp_setting = "split-screen DAW studio with neon club accents"
            sharp_cta = "3 free watermarked flips a day. Repo link in bio."
            sharp_plan = _data(
                await client.call_tool(
                    "generate_promo_plan",
                    {
                        "product": product,
                        "platform": "tiktok",
                        "angle_hooks": {"before_after": sharp_hook},
                        "angle_overlays": {"before_after": sharp_overlay},
                        "angle_visuals": {"before_after": sharp_visual},
                        "angle_settings": {"before_after": sharp_setting},
                        "cta": sharp_cta,
                    },
                )
            )
            sharp_angle = sharp_plan["angles"][0]
            self.assertEqual(sharp_angle["angle_id"], "before_after")
            self.assertEqual(sharp_angle["hook_used"], sharp_hook)
            self.assertEqual(sharp_angle["first_2s_hook"]["spoken"], sharp_hook)
            self.assertEqual(sharp_angle["first_2s_hook"]["overlay"], sharp_overlay)
            self.assertEqual(sharp_angle["first_2s_hook"]["visual"], sharp_visual)
            self.assertEqual(sharp_angle["visual_setting"], sharp_setting)
            self.assertEqual(sharp_angle["cta"], sharp_cta)
            self.assertIn(sharp_hook, sharp_angle["retention_loop"][0]["beat"])
            self.assertIn(sharp_overlay, sharp_angle["retention_loop"][0]["beat"])
            self.assertNotEqual(sharp_plan["angles"][1]["hook_used"], sharp_hook)
            self.assertEqual(sharp_plan["angles"][1]["cta"], sharp_cta)
            bad_override = _data(
                await client.call_tool(
                    "generate_promo_plan",
                    {"product": product, "angle_hooks": {"not_an_angle": "Nope"}},
                )
            )
            self.assertFalse(bad_override["ok"])
            self.assertEqual(bad_override["error"]["code"], "invalid_angle_overrides")

            # Variant 2 rotates to a fresh set of hooks/angles.
            plan_v2 = _data(
                await client.call_tool(
                    "generate_promo_plan",
                    {"product": product, "platform": "instagram", "goal": "shares", "variant": 2},
                )
            )
            self.assertEqual(len(plan_v2["angles"]), 3)
            self.assertFalse({a["hook_used"] for a in angles} & {a["hook_used"] for a in plan_v2["angles"]})

            # A one-word product name is a valid brief; placeholder briefs like 'my app' are not.
            solo = _data(await client.call_tool("generate_promo_plan", {"product": "Notion", "platform": "x"}))
            self.assertEqual(solo["verdict"], "approve")
            self.assertEqual(len(solo["angles"]), 3)
            placeholder = _data(await client.call_tool("generate_promo_plan", {"product": "my app", "platform": "tiktok"}))
            self.assertEqual(placeholder["verdict"], "reject")
            self.assertEqual(len(placeholder["alternatives"]), 3)

            # 3. Video prompts: 3 distinct packs, 3-5s shots, all required fields, all 4 generators.
            prompts = _data(
                await client.call_tool(
                    "write_video_prompts",
                    {
                        "product": "GlowMint",
                        "feature": "AI skincare routine builder",
                        "platform": "tiktok",
                        "visual_style": "clean editorial realism",
                    },
                )
            )
            self.assertTrue(prompts["ok"])
            self.assertEqual(len(prompts["angles"]), 3)
            self.assertEqual(len({a["visual_setting"] for a in prompts["angles"]}), 3)
            for pack in prompts["angles"]:
                self.assertGreaterEqual(pack["shot_count"], 3)
                for shot in pack["shots"]:
                    self.assertGreaterEqual(shot["duration_seconds"], 3)
                    self.assertLessEqual(shot["duration_seconds"], 5)
                    for field in ("framing", "lighting", "movement", "subject_action", "pacing", "prompt"):
                        self.assertTrue(shot.get(field), f"Shot missing {field}")
                self.assertEqual(set(pack["generator_prompts"]), {"kling", "higgsfield", "veo", "runway"})
                for generator in pack["generator_prompts"].values():
                    self.assertTrue(generator["prompt"])
                    self.assertTrue(generator["negative_prompt"])

            # Overrides flow into prompt packs without mutating the shared recipe.
            sharp_action = "A hand drops a raw demo waveform on the left and slides a laptop showing a club flip on the right."
            sharp_prompts = _data(
                await client.call_tool(
                    "write_video_prompts",
                    {
                        "product": "GlowMint",
                        "feature": "AI skincare routine builder",
                        "platform": "tiktok",
                        "audience": audience,
                        "offer": offer,
                        "angle_hooks": {"before_after": sharp_hook},
                        "angle_overlays": {"before_after": sharp_overlay},
                        "angle_visuals": {"before_after": sharp_visual},
                        "angle_settings": {"before_after": sharp_setting},
                        "cta": sharp_cta,
                        "shot_overrides": {
                            "before_after": [
                                {"subject_action": sharp_action},
                                {"overlay": "ONE TAP", "duration_seconds": 5},
                            ]
                        },
                    },
                )
            )
            sharp_pack = sharp_prompts["angles"][0]
            self.assertEqual(sharp_pack["angle_id"], "before_after")
            self.assertEqual(sharp_pack["hook_used"], sharp_hook)
            self.assertEqual(sharp_pack["first_2s_hook"]["overlay"], sharp_overlay)
            self.assertEqual(sharp_pack["first_2s_hook"]["visual"], sharp_visual)
            self.assertEqual(sharp_pack["visual_setting"], sharp_setting)
            self.assertEqual(sharp_pack["cta"], sharp_cta)
            self.assertIn(offer, sharp_prompts["core_pitch"])
            self.assertIn(f"End CTA overlay: {sharp_cta}", sharp_pack["editor_notes"])
            self.assertEqual(sharp_pack["overlay_plan"][0]["text"], sharp_overlay)
            self.assertEqual(sharp_pack["overlay_plan"][-1]["text"], sharp_overlay)
            self.assertEqual(sharp_pack["shots"][0]["subject_action"], sharp_action)
            self.assertIn(sharp_action, sharp_pack["shots"][0]["prompt"])
            self.assertEqual(sharp_pack["shots"][1]["duration_seconds"], 5)
            self.assertIn(sharp_hook, sharp_pack["retention_loop"][0]["beat"])
            self.assertNotEqual(prompts["angles"][0]["hook_used"], sharp_hook)
            self.assertNotEqual(prompts["angles"][0]["overlay_plan"][0]["text"], sharp_overlay)
            bad_shot = _data(
                await client.call_tool(
                    "write_video_prompts",
                    {
                        "product": "GlowMint",
                        "shot_overrides": {"before_after": [{"duration_seconds": 9}]},
                    },
                )
            )
            self.assertFalse(bad_shot["ok"])
            self.assertEqual(bad_shot["error"]["code"], "invalid_shot_overrides")

            # Single-word product + no feature still produces prompt packs.
            solo_prompts = _data(
                await client.call_tool(
                    "write_video_prompts",
                    {"product": "Notion", "platform": "youtube_shorts"},
                )
            )
            self.assertTrue(solo_prompts["ok"])
            self.assertEqual(len(solo_prompts["angles"]), 3)

            # 4. Instagram draft: hashtag cap + Trial fallback below 1,000 followers.
            first_hook = angles[0]["hook_used"]
            first_angle = angles[0]["angle_id"]
            draft = _data(
                await client.call_tool(
                    "draft_posts",
                    {
                        "product": product,
                        "platform": "instagram",
                        "hook": first_hook,
                        "video_angle": first_angle,
                        "goal": "shares",
                        "audience": audience,
                        "offer": offer,
                        "trial_graduation": "MANUAL",
                        "followers_count": 850,
                        "hashtags": ["#skincare", "#routine", "#glowmint", "#mensgrooming", "#ai", "#beauty"],
                    },
                )
            )
            self.assertTrue(draft["ok"])
            self.assertLessEqual(len(draft["hashtags"]), 5)
            self.assertEqual(len(draft["hashtags"]), 5)
            self.assertEqual(len(draft["hashtags_dropped"]), 1)
            self.assertTrue(draft["trial"]["fallback_to_regular_reel"])
            self.assertFalse(draft["trial"]["use_trial"])
            self.assertIsNone(draft["trial"]["trial_params"])
            self.assertIsNone(draft["draft"]["publishing"]["trial_params"])
            self.assertIn("regular Reel", draft["trial"]["reason"])

            # Same draft with 1,500 followers -> real Trial Reel params.
            trial_draft = _data(
                await client.call_tool(
                    "draft_posts",
                    {
                        "product": product,
                        "platform": "instagram",
                        "hook": "Before GlowMint vs. after GlowMint. The difference is obvious. (trial check)",
                        "video_angle": "before_after",
                        "goal": "shares",
                        "audience": audience,
                        "trial_graduation": "SS_PERFORMANCE",
                        "followers_count": 1500,
                    },
                )
            )
            self.assertTrue(trial_draft["trial"]["use_trial"])
            self.assertEqual(trial_draft["trial"]["trial_params"], {"graduation_strategy": "SS_PERFORMANCE"})
            self.assertFalse(trial_draft["trial"]["fallback_to_regular_reel"])

            # A custom CTA replaces the generic on-screen end card; X angle names read naturally.
            cta_draft = _data(
                await client.call_tool(
                    "draft_posts",
                    {
                        "product": "Auto DJ by Rich Rico",
                        "platform": "tiktok",
                        "hook": "Raw demo in. Club flip out.",
                        "video_angle": "before_after",
                        "cta": "3 free watermarked flips a day. Repo link in bio.",
                        "keywords": ["club flips"],
                    },
                )
            )
            self.assertEqual(cta_draft["draft"]["on_screen_text"][1], "3 free watermarked flips a day. Repo link in bio.")
            self.assertEqual(cta_draft["queue_fields"]["metadata"]["on_screen_text"][1], cta_draft["cta"])
            pov_x = _data(
                await client.call_tool(
                    "draft_posts",
                    {
                        "product": "Auto DJ by Rich Rico",
                        "platform": "x",
                        "hook": "POV: your unfinished demo just came back a club flip.",
                        "video_angle": "pov",
                        "keywords": ["club flips"],
                    },
                )
            )
            self.assertIn("The POV in three checks", pov_x["draft"]["thread"][3])

            # 5. X draft: every post <= 280 chars, no link in post 1.
            x_draft = _data(
                await client.call_tool(
                    "draft_posts",
                    {
                        "product": product,
                        "platform": "x",
                        "hook": first_hook,
                        "video_angle": first_angle,
                        "goal": "clicks",
                        "audience": audience,
                        "offer": offer,
                        "link": "https://example.com/glowmint",
                    },
                )
            )
            self.assertTrue(x_draft["ok"])
            thread = x_draft["draft"]["thread"]
            self.assertGreaterEqual(len(thread), 5)
            self.assertTrue(all(len(post) <= 280 for post in thread))
            self.assertNotIn("https://", thread[0])
            self.assertEqual(x_draft["draft"]["hashtags"], [])
            self.assertEqual(x_draft["hashtags_dropped"], [])
            self.assertFalse(any("dropped" in note.lower() for note in x_draft["compliance"]["notes"]))

            # 6. Blog draft: SEO fields and keyword placement.
            blog_draft = _data(
                await client.call_tool(
                    "draft_posts",
                    {
                        "product": product,
                        "platform": "blog",
                        "hook": "The honest guide to a skincare routine that actually fits a busy week.",
                        "video_angle": "search_answer",
                        "goal": "clicks",
                        "audience": audience,
                        "offer": offer,
                        "link": "https://example.com/glowmint",
                    },
                )
            )
            self.assertTrue(blog_draft["ok"])
            blog = blog_draft["draft"]
            self.assertLessEqual(len(blog["title"]), 60)
            self.assertLessEqual(len(blog["meta_description"]), 155)
            self.assertIn("## FAQ", blog["body_markdown"])
            self.assertTrue(blog["slug"])
            self.assertEqual(blog_draft["hashtags_dropped"], [])
            self.assertFalse(any("dropped" in note.lower() for note in blog_draft["compliance"]["notes"]))

            # 7. Queue: first post gets a slot; same hook twice in a row is blocked.
            queue_fields = draft["queue_fields"]
            scheduled = _data(
                await client.call_tool(
                    "schedule_post",
                    {
                        "platform": "instagram",
                        "hook_used": first_hook,
                        "video_angle": first_angle,
                        "media_url": "https://cdn.example.com/reels/glowmint-01.mp4",
                        **queue_fields,
                    },
                )
            )
            self.assertTrue(scheduled["ok"], scheduled)
            first = scheduled["post"]
            self.assertEqual(first["status"], "queued")
            self.assertEqual(first["metrics"]["views"], 0)
            self.assertTrue(first["trial_fallback"])
            first_time = parse_iso(first["scheduled_for"])

            repeated = _data(
                await client.call_tool(
                    "schedule_post",
                    {
                        "platform": "instagram",
                        "hook_used": first_hook + "!!!",
                        "video_angle": "demo",
                        "media_url": "https://cdn.example.com/reels/glowmint-02.mp4",
                    },
                )
            )
            self.assertFalse(repeated["ok"])
            self.assertEqual(repeated["error"]["code"], "hook_repeat")

            # A different hook gets the next safe slot: at least the 90-minute minimum later.
            second_hook = angles[1]["hook_used"]
            scheduled_second = _data(
                await client.call_tool(
                    "schedule_post",
                    {
                        "platform": "instagram",
                        "hook_used": second_hook,
                        "video_angle": angles[1]["angle_id"],
                        "media_url": "https://cdn.example.com/reels/glowmint-02.mp4",
                    },
                )
            )
            self.assertTrue(scheduled_second["ok"], scheduled_second)
            second = scheduled_second["post"]
            second_time = parse_iso(second["scheduled_for"])
            self.assertGreaterEqual(second_time - first_time, timedelta(minutes=90))
            self.assertGreaterEqual(second["cooldown_minutes"], 90)
            self.assertLessEqual(second["cooldown_minutes"], 240)

            # Explicit time that breaks cooldown is rejected.
            too_soon = (first_time + timedelta(minutes=5)).isoformat().replace("+00:00", "Z")
            blocked = _data(
                await client.call_tool(
                    "schedule_post",
                    {
                        "platform": "instagram",
                        "hook_used": "A third fresh hook that is not in the plan.",
                        "video_angle": "demo",
                        "scheduled_for": too_soon,
                        "media_url": "https://cdn.example.com/reels/glowmint-03.mp4",
                    },
                )
            )
            self.assertFalse(blocked["ok"])
            self.assertIn(blocked["error"]["code"], {"cooldown", "global_cooldown"})

            next_slot = _data(await client.call_tool("get_next_slot", {"platform": "instagram"}))
            self.assertTrue(next_slot["ok"])
            self.assertEqual(next_slot["hook_to_avoid"], second_hook)
            self.assertEqual(next_slot["last_video_angle"], angles[1]["angle_id"])

            listed = _data(await client.call_tool("list_queue", {"platform": "instagram"}))
            self.assertTrue(listed["ok"])
            self.assertEqual(listed["count"], 2)

            # 8. Metrics + winners feedback loop.
            good_metrics = _data(
                await client.call_tool(
                    "log_metrics",
                    {
                        "post_id": first["post_id"],
                        "views": 10000,
                        "skip_rate": 0.3,
                        "avg_watch_time": 8.5,
                        "shares": 500,
                        "clicks": 200,
                    },
                )
            )
            self.assertTrue(good_metrics["ok"])
            self.assertAlmostEqual(good_metrics["derived"]["share_rate"], 0.05, places=6)
            self.assertAlmostEqual(good_metrics["derived"]["click_rate"], 0.02, places=6)

            bad_metrics = _data(
                await client.call_tool(
                    "log_metrics",
                    {
                        "post_id": second["post_id"],
                        "views": 2000,
                        "skip_rate": 0.6,
                        "avg_watch_time": 4.0,
                        "shares": 20,
                        "clicks": 10,
                    },
                )
            )
            self.assertTrue(bad_metrics["ok"])

            analytics = _data(await client.call_tool("pull_analytics", {"platform": "instagram"}))
            self.assertTrue(analytics["ok"])
            self.assertEqual(analytics["totals"]["views"], 12000)
            self.assertEqual(analytics["totals"]["posts_with_metrics"], 2)

            winners = _data(await client.call_tool("analyze_winners", {"platform": "instagram"}))
            self.assertTrue(winners["ok"])
            self.assertEqual(winners["status"], "ok")
            self.assertEqual(winners["double_down_hooks"][0]["label"], first_hook)
            self.assertEqual(winners["double_down_angles"][0]["angle_id"], first_angle)
            self.assertIn(winners["confidence"], {"low", "medium"})
            self.assertTrue(winners["recommended_next_batch"])

            no_data = _data(await client.call_tool("analyze_winners", {"platform": "x"}))
            self.assertEqual(no_data["status"], "no_data")
            self.assertEqual(no_data["double_down_hooks"], [])

            # Queue JSON mirror exists and carries the required fields.
            mirror = json.loads(Path(os.environ["TROJAN_QUEUE_JSON"]).read_text(encoding="utf-8"))
            self.assertEqual(len(mirror["posts"]), 2)
            for field in ("post_id", "platform", "hook_used", "video_angle", "status", "scheduled_for", "metrics"):
                self.assertIn(field, mirror["posts"][0])
            self.assertFalse(Path(os.environ["TROJAN_QUEUE_JSON"] + ".tmp").exists())

    async def test_microtool_discovery_and_scaffold(self) -> None:
        from fastmcp import Client

        from mcp_server.server import mcp

        async with Client(mcp) as client:
            tools = await client.list_tools()
            names = {tool.name for tool in tools}
            self.assertTrue(EXPECTED_TOOLS.issubset(names), f"Missing tools: {EXPECTED_TOOLS - names}")
            self.assertEqual(len(names), len(EXPECTED_TOOLS))

            discovery = _data(
                await client.call_tool(
                    "discover_microtool_niches",
                    {"brand_anchor": "Nova Labs", "target_verticals": ["local services", "software"], "count": 10},
                )
            )
            self.assertTrue(discovery["ok"], discovery)
            self.assertEqual(discovery["brand_anchor"], "Nova Labs")
            self.assertEqual(discovery["count"], 10)
            self.assertEqual(set(discovery["target_verticals"]), {"local services", "software"})
            ideas = discovery["ideas"]
            self.assertEqual([idea["rank"] for idea in ideas], list(range(1, 11)))
            self.assertEqual({idea["vertical"] for idea in ideas}, {"local services", "software"})
            self.assertEqual({idea["type"] for idea in ideas}, {"calculator", "converter", "generator", "checker"})
            self.assertEqual(len({idea["slug"] for idea in ideas}), 10)
            for idea in ideas:
                self.assertEqual(idea["brand_anchor"], "Nova Labs")
                self.assertTrue(idea["zero_backend"])
                self.assertTrue(idea["client_side_only"])
                self.assertTrue(idea["deploy_target"].endswith(".pages.dev"))
                self.assertRegex(idea["utm_source"], r"^nova_labs_tool_\d{2}$")
                self.assertGreaterEqual(idea["score"], 0)
                self.assertLessEqual(idea["score"], 100)
                self.assertEqual(idea["funnel"]["cta_destination"], "social_hub")
                self.assertIn("Nova Labs", idea["funnel"]["path"])
                self.assertIn("social hub", idea["funnel"]["path"])
                self.assertTrue(idea["pain"])
                self.assertTrue(idea["outcome"])
                self.assertTrue(idea["search_intent"])

            no_verticals = _data(
                await client.call_tool(
                    "discover_microtool_niches", {"brand_anchor": "Nova Labs", "target_verticals": [], "count": 3}
                )
            )
            self.assertFalse(no_verticals["ok"])
            self.assertEqual(no_verticals["error"]["code"], "invalid_input")
            bad_count = _data(
                await client.call_tool(
                    "discover_microtool_niches", {"brand_anchor": "Nova Labs", "target_verticals": ["software"], "count": 99}
                )
            )
            self.assertFalse(bad_count["ok"])
            no_brand = _data(
                await client.call_tool(
                    "discover_microtool_niches", {"brand_anchor": "   ", "target_verticals": ["software"]}
                )
            )
            self.assertFalse(no_brand["ok"])

            idea = ideas[0]
            out_dir = self.tmp_path / "spawned_sites"
            social_hub = {
                "instagram": "@novalabs",
                "youtube": "youtube.com/@novalabs",
                "website": "https://novalabs.example",
            }
            site = _data(
                await client.call_tool(
                    "scaffold_microtool_site",
                    {"niche_spec": idea, "brand_anchor": "Nova Labs", "social_hub": social_hub, "out_dir": str(out_dir)},
                )
            )
            self.assertTrue(site["ok"], site)
            self.assertEqual(site["brand_anchor"], "Nova Labs")
            self.assertEqual(site["utm"]["source"], idea["utm_source"])
            self.assertEqual(site["deploy"]["status"], "local_build_only")
            self.assertEqual(site["live_calls_made"], 0)
            site_dir = Path(site["out_dir"])
            self.assertEqual(site_dir, out_dir / idea["slug"])
            for relative in ("index.html", "styles.css", "app.js", "sitemap.xml", "robots.txt", "_headers", "assets/tool-preview.svg"):
                self.assertTrue((site_dir / relative).exists(), relative)
            self.assertEqual(len(site["files"]), 10)
            self.assertEqual(len(site["posts"]), 3)
            for post in site["posts"]:
                self.assertGreaterEqual(post["word_count"], 1200)
                self.assertTrue((site_dir / post["file"]).exists(), post["file"])

            index_html = (site_dir / "index.html").read_text(encoding="utf-8")
            json_ld_blocks = [
                json.loads(raw)
                for raw in re.findall(r'<script type="application/ld\+json">(.*?)</script>', index_html, re.S)
            ]
            web_app = json_ld_blocks[0]
            self.assertEqual(web_app["@type"], "WebApplication")
            self.assertEqual(web_app["creator"]["name"], "Nova Labs")
            self.assertIn("https://novalabs.example", web_app["creator"]["sameAs"])
            self.assertIn("https://www.instagram.com/novalabs/", web_app["creator"]["sameAs"])
            self.assertIn("https://youtube.com/@novalabs", web_app["creator"]["sameAs"])
            self.assertIn('<meta name="built-by" content="Nova Labs">', index_html)
            self.assertIn("X-Built-By: Nova Labs", (site_dir / "_headers").read_text(encoding="utf-8"))
            self.assertNotIn("Rich Rico", index_html)

            alts = re.findall(r'<img[^>]+alt="([^"]+)"', index_html)
            self.assertTrue(alts)
            for alt in alts:
                self.assertTrue(alt.endswith("— built by Nova Labs"), alt)
            external_links = re.findall(r'<a[^>]+href="(https?://[^"]+)"', index_html)
            self.assertGreaterEqual(len(external_links), 3)
            for href in external_links:
                self.assertIn("utm_source=nova_labs_tool_", href)
                self.assertIn("utm_medium=microtool", href)
                self.assertIn("utm_campaign=", href)

            sitemap = ET.fromstring((site_dir / "sitemap.xml").read_text(encoding="utf-8"))
            ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
            entries = sitemap.findall("s:url", ns)
            self.assertEqual(len(entries), 4)
            for entry in entries:
                loc = entry.find("s:loc", ns).text
                lastmod = entry.find("s:lastmod", ns).text
                self.assertRegex(lastmod, r"^\d{4}-\d{2}-\d{2}$")
                self.assertTrue(loc.startswith(f"https://{idea['slug']}.pages.dev"), loc)
                self.assertNotIn("?", loc)
                if loc.endswith(".html"):
                    slug_part = loc.rsplit("/", 1)[-1][:-5]
                    self.assertLessEqual(len(slug_part.split("-")), 6)

            blog_file = next((site_dir / "blog").glob("*.html"))
            blog_text = blog_file.read_text(encoding="utf-8")
            blog_blocks = [
                json.loads(raw)
                for raw in re.findall(r'<script type="application/ld\+json">(.*?)</script>', blog_text, re.S)
            ]
            self.assertEqual([block["@type"] for block in blog_blocks], ["BlogPosting", "FAQPage"])
            self.assertEqual(blog_blocks[0]["author"]["name"], "Nova Labs")
            self.assertEqual(len(blog_blocks[1]["mainEntity"]), 6)
            self.assertIn("Written by Nova Labs", blog_text)

            blocked_deploy = _data(
                await client.call_tool(
                    "scaffold_microtool_site",
                    {"niche_spec": idea, "brand_anchor": "Nova Labs", "social_hub": social_hub, "out_dir": str(out_dir), "apply": True},
                )
            )
            self.assertFalse(blocked_deploy["ok"])
            self.assertEqual(blocked_deploy["error"]["code"], "approval_required")
            self.assertEqual(blocked_deploy["error"]["details"]["action"], "pages.dev production deploy")
            self.assertEqual(blocked_deploy["error"]["details"]["reason"], "missing")

            blocked_domain = _data(
                await client.call_tool(
                    "scaffold_microtool_site",
                    {
                        "niche_spec": idea,
                        "brand_anchor": "Nova Labs",
                        "social_hub": social_hub,
                        "out_dir": str(out_dir),
                        "buy_domain": True,
                        "domain": "novalabs-tool.com",
                    },
                )
            )
            self.assertFalse(blocked_domain["ok"])
            self.assertEqual(blocked_domain["error"]["code"], "approval_required")
            self.assertEqual(blocked_domain["error"]["details"]["action"], "domain purchase")
            self.assertEqual(blocked_domain["error"]["details"]["domain"], "novalabs-tool.com")

            approved = _data(
                await client.call_tool(
                    "scaffold_microtool_site",
                    {
                        "niche_spec": idea,
                        "brand_anchor": "Nova Labs",
                        "social_hub": social_hub,
                        "out_dir": str(out_dir),
                        "apply": True,
                        "buy_domain": True,
                        "domain": "novalabs-tool.com",
                        "approval_token": "APPROVED",
                    },
                )
            )
            self.assertTrue(approved["ok"], approved)
            self.assertEqual(approved["deploy"]["status"], "approved_not_deployed")
            self.assertEqual(approved["deploy"]["live_calls_made"], 0)
            self.assertEqual(approved["domain_purchase"]["status"], "approved_not_purchased")
            self.assertEqual(approved["domain_purchase"]["domain"], "novalabs-tool.com")

            # When TROJAN_APPROVAL_TOKEN is configured, the flag alone is not enough.
            os.environ["TROJAN_APPROVAL_TOKEN"] = "test-approval-token"
            flag_only = _data(
                await client.call_tool(
                    "scaffold_microtool_site",
                    {
                        "niche_spec": idea,
                        "brand_anchor": "Nova Labs",
                        "social_hub": social_hub,
                        "out_dir": str(out_dir),
                        "apply": True,
                        "approved": True,
                    },
                )
            )
            self.assertFalse(flag_only["ok"])
            self.assertEqual(flag_only["error"]["details"]["reason"], "flag_needs_token")
            wrong_token = _data(
                await client.call_tool(
                    "scaffold_microtool_site",
                    {
                        "niche_spec": idea,
                        "brand_anchor": "Nova Labs",
                        "social_hub": social_hub,
                        "out_dir": str(out_dir),
                        "apply": True,
                        "approval_token": "wrong-token",
                    },
                )
            )
            self.assertFalse(wrong_token["ok"])
            self.assertEqual(wrong_token["error"]["details"]["reason"], "invalid_token")
            self.assertNotIn("test-approval-token", json.dumps(wrong_token))
            env_token = _data(
                await client.call_tool(
                    "scaffold_microtool_site",
                    {
                        "niche_spec": idea,
                        "brand_anchor": "Nova Labs",
                        "social_hub": social_hub,
                        "out_dir": str(out_dir),
                        "apply": True,
                        "approval_token": "test-approval-token",
                    },
                )
            )
            self.assertTrue(env_token["ok"], env_token)
            self.assertEqual(env_token["deploy"]["approval"]["method"], "env_token")
            os.environ.pop("TROJAN_APPROVAL_TOKEN", None)

            plain_handle = _data(
                await client.call_tool(
                    "scaffold_microtool_site", {"niche_spec": idea, "brand_anchor": "Nova Labs", "social_hub": "@novalabs"}
                )
            )
            self.assertFalse(plain_handle["ok"])
            self.assertEqual(plain_handle["error"]["code"], "invalid_input")

            # A different brand anchor and a plain string spec must work with zero code changes.
            second = _data(
                await client.call_tool(
                    "scaffold_microtool_site",
                    {
                        "niche_spec": "Coffee Brew Ratio Calculator",
                        "brand_anchor": "Ankle Biters",
                        "social_hub": "https://anklebiters.example",
                        "out_dir": str(out_dir),
                    },
                )
            )
            self.assertTrue(second["ok"], second)
            self.assertEqual(second["json_ld"]["creator"]["name"], "Ankle Biters")
            self.assertEqual(second["json_ld"]["creator"]["sameAs"], ["https://anklebiters.example"])
            self.assertTrue(second["utm"]["source"].startswith("ankle_biters_tool_"))
            second_html = (Path(second["out_dir"]) / "index.html").read_text(encoding="utf-8")
            second_alts = re.findall(r'<img[^>]+alt="([^"]+)"', second_html)
            self.assertTrue(second_alts)
            self.assertTrue(all(alt.endswith("— built by Ankle Biters") for alt in second_alts))
            self.assertNotIn("Nova Labs", second_html)

    async def test_seo_cluster_and_youtube_plan(self) -> None:
        from fastmcp import Client

        from mcp_server.server import mcp

        tool_spec = {
            "title": "Roof Repair Cost Calculator",
            "audience": "homeowners comparing quotes",
            "outcome": "A clear monthly and yearly comparison you can share before you commit.",
        }
        async with Client(mcp) as client:
            cluster = _data(
                await client.call_tool(
                    "generate_seo_blog_cluster",
                    {
                        "tool_spec": tool_spec,
                        "brand_anchor": "Rich Rico",
                        "target_keywords": ["roof repair cost", "how much does roof repair cost", "Roof Repair Cost"],
                        "sibling_tools": ["gutter-cost-calculator", "https://example.com/tools/roof-pitch-checker"],
                        "social_hub": {"website": "https://electricalbyrichrico.com"},
                    },
                )
            )
            self.assertTrue(cluster["ok"], cluster)
            self.assertEqual(cluster["brand_anchor"], "Rich Rico")
            self.assertEqual(cluster["article_count"], 2)
            self.assertGreaterEqual(cluster["total_word_count"], 2400)
            for article in cluster["articles"]:
                self.assertGreaterEqual(article["word_count"], 1200)
                self.assertGreaterEqual(len(re.findall(r"[A-Za-z0-9]+", article["markdown"])), 1200)
                self.assertIn("## FAQ", article["markdown"])
                self.assertEqual(article["faq_schema"]["@type"], "FAQPage")
                self.assertEqual(len(article["faq_schema"]["mainEntity"]), 6)
                self.assertEqual(article["article_schema"]["author"]["name"], "Rich Rico")
                self.assertEqual(article["article_schema"]["author"]["sameAs"], ["https://electricalbyrichrico.com"])
                self.assertLessEqual(len(article["title"]), 60)
                self.assertIn(article["primary_keyword"], article["markdown"][:900].lower())
                self.assertTrue(all(len(link["label"]) <= 80 for link in article["cross_links"]))
                kinds = {link["kind"] for link in article["cross_links"]}
                self.assertIn("tool", kinds)
                self.assertIn("article", kinds)
                self.assertIn("sibling_tool", kinds)
                sibling_links = [link["url"] for link in article["cross_links"] if link["kind"] == "sibling_tool"]
                self.assertEqual(len(sibling_links), 2)
                self.assertTrue(any("gutter-cost-calculator.pages.dev" in url for url in sibling_links))
                for link in article["cross_links"]:
                    self.assertIn("utm_source=rich_rico_tool_", link["url"])
                self.assertIn("gutter-cost-calculator.pages.dev", article["markdown"])
                self.assertIn("<h2>FAQ</h2>", article["html"])
                self.assertIn("<a href=\"https://", article["html"])

            # Brand anchor changes propagate into schema; no brand is hardcoded.
            other = _data(
                await client.call_tool(
                    "generate_seo_blog_cluster",
                    {"tool_spec": tool_spec, "brand_anchor": "Ankle Biters", "target_keywords": "roof repair cost"},
                )
            )
            self.assertTrue(other["ok"], other)
            self.assertEqual(other["article_count"], 1)
            self.assertEqual(other["articles"][0]["article_schema"]["author"]["name"], "Ankle Biters")
            self.assertTrue(other["articles"][0]["utm_source"].startswith("ankle_biters_tool_"))

            bad_keywords = _data(
                await client.call_tool(
                    "generate_seo_blog_cluster", {"tool_spec": tool_spec, "brand_anchor": "Rich Rico", "target_keywords": []}
                )
            )
            self.assertFalse(bad_keywords["ok"])
            self.assertEqual(bad_keywords["error"]["code"], "invalid_input")

            yt = _data(
                await client.call_tool(
                    "plan_full_youtube_video",
                    {
                        "tool_spec": tool_spec,
                        "brand_anchor": "Rich Rico",
                        "angle": "problem_solution",
                        "social_hub": {"youtube": "@richrico", "website": "https://electricalbyrichrico.com"},
                    },
                )
            )
            self.assertTrue(yt["ok"], yt)
            self.assertEqual(yt["brand_anchor"], "Rich Rico")
            self.assertEqual(yt["angle"], "problem_solution")
            self.assertEqual(len(yt["hook_variants"]), 3)
            self.assertEqual(len({h["hook"] for h in yt["hook_variants"]}), 3)
            for hook in yt["hook_variants"]:
                for key in ("hook", "first_2s_visual", "text_overlay", "why_it_works", "delivery_note"):
                    self.assertTrue(hook[key], key)
            chapters = yt["chapters"]
            self.assertGreaterEqual(len(chapters), 5)
            self.assertEqual(chapters[0]["start"], "0:00")
            self.assertEqual(chapters[0]["start_seconds"], 0)
            self.assertEqual(yt["target_duration_seconds"], sum(chapter["duration_seconds"] for chapter in chapters))
            for previous, current in zip(chapters, chapters[1:]):
                self.assertEqual(previous["end_seconds"], current["start_seconds"])
                self.assertGreaterEqual(current["start_seconds"] - previous["start_seconds"], 10)
            for chapter in chapters:
                for key in ("title", "script_beat", "screen_cue", "b_roll_cue", "pacing", "retention_note"):
                    self.assertTrue(chapter[key], key)
            self.assertEqual(yt["youtube_chapters"][0], "0:00 Hook: the result first")
            self.assertEqual(len(yt["youtube_chapters"]), len(chapters))
            self.assertEqual(len(yt["title_options"]), 3)
            self.assertTrue(all(len(title) <= 100 for title in yt["title_options"]))
            thumb = yt["thumbnail_brief"]
            self.assertLessEqual(len(re.findall(r"[A-Za-z0-9]+", thumb["text_overlay"])), 4)
            self.assertEqual(len(thumb["test_variants"]), 3)
            self.assertTrue(thumb["concept"] and thumb["composition"] and thumb["visual"])
            pinned = yt["pinned_cta"]
            self.assertIn("utm_source=rich_rico_tool_", pinned["link"])
            self.assertIn("utm_medium=youtube", pinned["link"])
            self.assertIn(pinned["link"], pinned["comment"])
            self.assertIn(pinned["link"], yt["description"])
            self.assertTrue(
                any(link["platform"] == "youtube" and "utm_source=rich_rico_tool_" in link["url"] for link in pinned["hub_links"])
            )
            self.assertLessEqual(len(yt["hashtags"]), 3)

            other_yt = _data(
                await client.call_tool(
                    "plan_full_youtube_video", {"tool_spec": tool_spec, "brand_anchor": "Ankle Biters", "angle": "demo"}
                )
            )
            self.assertTrue(other_yt["ok"], other_yt)
            self.assertEqual(other_yt["brand_anchor"], "Ankle Biters")
            self.assertIn("ankle_biters_tool_", other_yt["pinned_cta"]["link"])
            self.assertNotIn("Rich Rico", json.dumps(other_yt))

            bad_angle = _data(
                await client.call_tool(
                    "plan_full_youtube_video", {"tool_spec": tool_spec, "brand_anchor": "Rich Rico", "angle": "nonsense"}
                )
            )
            self.assertFalse(bad_angle["ok"])
            self.assertEqual(bad_angle["error"]["code"], "invalid_angle")

    async def test_ad_test_and_billboard_gates(self) -> None:
        from fastmcp import Client

        from mcp_server.server import mcp

        async with Client(mcp) as client:
            blocked = _data(await client.call_tool("launch_micro_ad_test", {"site_url": "https://roof-cost.pages.dev"}))
            self.assertFalse(blocked["ok"])
            self.assertEqual(blocked["error"]["code"], "approval_required")
            self.assertEqual(blocked["error"]["details"]["action"], "micro ad test spend")
            self.assertEqual(blocked["error"]["details"]["spend_usd"], 5.0)
            self.assertEqual(blocked["error"]["details"]["reason"], "missing")

            meta = _data(
                await client.call_tool(
                    "launch_micro_ad_test",
                    {"site_url": "https://roof-cost.pages.dev", "daily_budget": 5.0, "platform": "meta", "approval_token": "APPROVED"},
                )
            )
            self.assertTrue(meta["ok"], meta)
            self.assertEqual(meta["status"], "approved_stub_ready")
            self.assertEqual(meta["platform"], "meta")
            self.assertEqual(meta["daily_budget_usd"], 5.0)
            self.assertFalse(meta["launched"])
            self.assertEqual(meta["live_calls_made"], 0)
            self.assertTrue(meta["simulated"])
            self.assertEqual(meta["approval"]["method"], "sentinel_token")
            self.assertNotIn("APPROVED", json.dumps(meta["approval"]))
            switches = meta["kill_switches"]
            self.assertEqual(switches["cpc"]["cpc_max_usd"], 1.0)
            self.assertEqual(switches["ctr"]["ctr_min_percent"], 1.0)
            self.assertIn("pause", switches["cpc"]["rule"])
            self.assertIn("pause", switches["ctr"]["rule"])
            self.assertTrue(switches["rules"])
            plan = meta["campaign_plan"]
            self.assertEqual(plan["platform"], "meta")
            self.assertEqual(plan["campaign"]["status"], "PAUSED")
            self.assertIn("ad_set", plan)
            self.assertIn("ad_creative", plan)
            self.assertIn("utm_source=meta_ads", plan["ad_creative"]["link_url"])

            google = _data(
                await client.call_tool(
                    "launch_micro_ad_test",
                    {
                        "site_url": "roof-cost.pages.dev",
                        "daily_budget": 12.5,
                        "platform": "google",
                        "approval_token": "APPROVED",
                        "cpc_kill_usd": 2.0,
                        "ctr_kill_percent": 0.5,
                    },
                )
            )
            self.assertTrue(google["ok"], google)
            self.assertEqual(google["platform"], "google")
            self.assertEqual(google["kill_switches"]["cpc"]["cpc_max_usd"], 2.0)
            self.assertEqual(google["kill_switches"]["ctr"]["ctr_min_percent"], 0.5)
            self.assertIn("responsive_search_ad", google["campaign_plan"])
            self.assertIn("ad_group", google["campaign_plan"])
            self.assertEqual(google["live_calls_made"], 0)

            free = _data(
                await client.call_tool(
                    "launch_micro_ad_test", {"site_url": "https://roof-cost.pages.dev", "daily_budget": 0, "platform": "google"}
                )
            )
            self.assertTrue(free["ok"], free)
            self.assertEqual(free["status"], "draft_no_spend")
            self.assertFalse(free["approval"]["required"])
            self.assertFalse(free["launched"])

            os.environ["TROJAN_APPROVAL_TOKEN"] = "ad-secret-token"
            flag_only = _data(
                await client.call_tool(
                    "launch_micro_ad_test", {"site_url": "https://roof-cost.pages.dev", "approved": True}
                )
            )
            self.assertFalse(flag_only["ok"])
            self.assertEqual(flag_only["error"]["details"]["reason"], "flag_needs_token")
            wrong_token = _data(
                await client.call_tool(
                    "launch_micro_ad_test", {"site_url": "https://roof-cost.pages.dev", "approval_token": "nope"}
                )
            )
            self.assertFalse(wrong_token["ok"])
            right_token = _data(
                await client.call_tool(
                    "launch_micro_ad_test", {"site_url": "https://roof-cost.pages.dev", "approval_token": "ad-secret-token"}
                )
            )
            self.assertTrue(right_token["ok"], right_token)
            self.assertEqual(right_token["approval"]["method"], "env_token")
            self.assertNotIn("ad-secret-token", json.dumps(right_token))
            os.environ.pop("TROJAN_APPROVAL_TOKEN", None)

            for payload, expected_code in (
                ({"site_url": "https://roof-cost.pages.dev", "platform": "tiktok", "approval_token": "APPROVED"}, "invalid_platform"),
                ({"site_url": "https://roof-cost.pages.dev", "daily_budget": -1, "approval_token": "APPROVED"}, "invalid_input"),
                ({"site_url": "not a url", "approval_token": "APPROVED"}, "invalid_input"),
            ):
                bad = _data(await client.call_tool("launch_micro_ad_test", payload))
                self.assertFalse(bad["ok"])
                self.assertEqual(bad["error"]["code"], expected_code)

            dooh_blocked = _data(
                await client.call_tool(
                    "queue_programmatic_billboard",
                    {"zip_code": "90210", "creative_asset": "https://cdn.example.com/ad.png", "max_budget": 250.0},
                )
            )
            self.assertFalse(dooh_blocked["ok"])
            self.assertEqual(dooh_blocked["error"]["code"], "approval_required")
            self.assertEqual(dooh_blocked["error"]["details"]["action"], "programmatic billboard booking")
            self.assertEqual(dooh_blocked["error"]["details"]["spend_usd"], 250.0)

            roi_blocked = _data(
                await client.call_tool(
                    "queue_programmatic_billboard",
                    {
                        "zip_code": "90210",
                        "creative_asset": "https://cdn.example.com/ad.png",
                        "max_budget": 250.0,
                        "approval_token": "APPROVED",
                    },
                )
            )
            self.assertFalse(roi_blocked["ok"])
            self.assertEqual(roi_blocked["error"]["code"], "roi_threshold_not_met")
            gate = roi_blocked["error"]["details"]["roi_gate"]
            self.assertFalse(gate["passed"])
            self.assertIn("expected_impressions", gate["missing_estimates"])
            self.assertEqual(
                {check["name"] for check in gate["checks"]},
                {"cpm_within_ceiling", "ctr_above_floor", "roas_at_or_above_target"},
            )
            self.assertFalse(any(check["passed"] for check in gate["checks"]))

            low_roas = _data(
                await client.call_tool(
                    "queue_programmatic_billboard",
                    {
                        "zip_code": "90210",
                        "creative_asset": "https://cdn.example.com/ad.png",
                        "max_budget": 250.0,
                        "approval_token": "APPROVED",
                        "expected_impressions": 20000,
                        "expected_clicks": 100,
                        "expected_conversions": 1,
                        "average_order_value": 200,
                    },
                )
            )
            self.assertFalse(low_roas["ok"])
            self.assertEqual(low_roas["error"]["code"], "roi_threshold_not_met")
            failed_checks = [
                check["name"] for check in low_roas["error"]["details"]["roi_gate"]["checks"] if not check["passed"]
            ]
            self.assertEqual(failed_checks, ["roas_at_or_above_target"])

            queued = _data(
                await client.call_tool(
                    "queue_programmatic_billboard",
                    {
                        "zip_code": "90210-1234",
                        "creative_asset": "https://cdn.example.com/ad.png",
                        "max_budget": 250.0,
                        "provider": "adquick",
                        "approval_token": "APPROVED",
                        "expected_impressions": 20000,
                        "expected_clicks": 100,
                        "expected_conversions": 5,
                        "average_order_value": 200,
                    },
                )
            )
            self.assertTrue(queued["ok"], queued)
            self.assertTrue(queued["queued"])
            self.assertEqual(queued["status"], "queued_stub")
            self.assertEqual(queued["provider"]["key"], "adquick")
            self.assertEqual(queued["queue_entry"]["zip_code"], "90210")
            self.assertEqual(queued["queue_entry"]["status"], "queued_stub")
            self.assertTrue(queued["roi_gate"]["passed"])
            self.assertAlmostEqual(queued["roi_gate"]["computed"]["estimated_cpm"], 12.5, places=4)
            self.assertAlmostEqual(queued["roi_gate"]["computed"]["estimated_ctr_percent"], 0.5, places=4)
            self.assertAlmostEqual(queued["roi_gate"]["computed"]["projected_roas"], 4.0, places=4)
            self.assertEqual(queued["live_calls_made"], 0)
            self.assertTrue(queued["simulated"])
            self.assertIn("pause_if_roas_below", queued["queue_entry"]["kill_switches"])

            for payload in (
                {"zip_code": "abc", "creative_asset": "https://cdn.example.com/ad.png", "max_budget": 250.0, "approval_token": "APPROVED"},
                {"zip_code": "90210", "creative_asset": "", "max_budget": 250.0, "approval_token": "APPROVED"},
                {"zip_code": "90210", "creative_asset": "https://cdn.example.com/ad.png", "max_budget": 0, "approval_token": "APPROVED"},
                {"zip_code": "90210", "creative_asset": "https://cdn.example.com/ad.png", "max_budget": -5, "approval_token": "APPROVED"},
            ):
                bad = _data(await client.call_tool("queue_programmatic_billboard", payload))
                self.assertFalse(bad["ok"])
                self.assertEqual(bad["error"]["code"], "invalid_input")
            bad_provider = _data(
                await client.call_tool(
                    "queue_programmatic_billboard",
                    {
                        "zip_code": "90210",
                        "creative_asset": "https://cdn.example.com/ad.png",
                        "max_budget": 250.0,
                        "provider": "billboard_xyz",
                        "approval_token": "APPROVED",
                    },
                )
            )
            self.assertFalse(bad_provider["ok"])
            self.assertEqual(bad_provider["error"]["code"], "invalid_provider")

    def test_audit_campaign_bundle_script(self) -> None:
        audit_script = ROOT / "scripts" / "audit_campaign_bundle.py"
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}

        # 1. The validated Auto DJ example must pass and keep awaiting_render flags.
        proc = subprocess.run(
            [
                sys.executable,
                str(audit_script),
                "--dir",
                str(ROOT / "examples" / "auto-dj-week-1"),
                "--queue",
                str(ROOT / "examples" / "auto-dj-week-1" / "queue.json"),
            ],
            capture_output=True,
            text=True,
            cwd=str(ROOT),
            env=env,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout[-2000:] + proc.stderr)
        report = json.loads(proc.stdout)
        self.assertTrue(report["ok"], report.get("issues"))
        self.assertEqual(report["issue_count"], 0)
        campaign = report["campaign"]
        self.assertTrue(campaign["ok"])
        summary = campaign["summary"]
        self.assertEqual(summary["queue_posts"], 12)
        self.assertEqual(summary["drafts"], 12)
        self.assertEqual(summary["schedule_calls"], 12)
        self.assertEqual(summary["prompt_packs"], 3)
        self.assertEqual(summary["awaiting_render"], 12)
        self.assertEqual(summary["with_media"], 0)

        # The live queue seed stays empty; the example carries its own frozen snapshot.
        seed = json.loads((ROOT / "queue.json").read_text(encoding="utf-8"))
        self.assertEqual(seed["schema_version"], 1)
        self.assertEqual(seed["posts"], [])
        snapshot = json.loads((ROOT / "examples" / "auto-dj-week-1" / "queue.json").read_text(encoding="utf-8"))
        self.assertEqual(len(snapshot["posts"]), 12)
        parity = campaign["cta_parity"]
        self.assertEqual(parity["canonical_cta"], "3 free watermarked flips a day. Open-source repo link in bio.")
        self.assertEqual(parity["platform_ctas"]["tiktok"], "3 free watermarked flips a day. Repo link in bio.")
        self.assertEqual(parity["platform_ctas"]["youtube_shorts"], "3 free watermarked flips a day. Repo link in the description.")
        self.assertEqual(parity["platform_ctas"]["x"], "3 free watermarked flips a day. Open-source repo link is on the profile.")

        # 2. Tampered copy: CTA drift, stale end card, missing media flag must be caught.
        broken_dir = self.tmp_path / "broken_campaign"
        shutil.copytree(ROOT / "examples" / "auto-dj-week-1", broken_dir)
        broken_queue_path = self.tmp_path / "broken_queue.json"
        drafts = json.loads((broken_dir / "drafts.json").read_text(encoding="utf-8"))
        drafts["tiktok"]["before_after"]["cta"] = "Follow for part 2."
        drafts["tiktok"]["before_after"]["queue_fields"]["cta"] = "Follow for part 2."
        (broken_dir / "drafts.json").write_text(json.dumps(drafts), encoding="utf-8")
        queue_data = json.loads((ROOT / "examples" / "auto-dj-week-1" / "queue.json").read_text(encoding="utf-8"))
        post = next(item for item in queue_data["posts"] if item["post_id"] == "autodj-w1-ba-tt")
        post["cta"] = "Follow for part 2."
        post["metadata"].pop("media_status", None)
        broken_queue_path.write_text(json.dumps(queue_data), encoding="utf-8")
        proc_bad = subprocess.run(
            [sys.executable, str(audit_script), "--dir", str(broken_dir), "--queue", str(broken_queue_path)],
            capture_output=True,
            text=True,
            cwd=str(ROOT),
            env=env,
        )
        self.assertEqual(proc_bad.returncode, 1)
        bad_report = json.loads(proc_bad.stdout)
        self.assertFalse(bad_report["ok"])
        codes = {issue["code"] for issue in bad_report["campaign"]["issues"]}
        for expected in (
            "draft_cta_offer_mismatch",
            "draft_onscreen_cta_mismatch",
            "draft_copy_missing_cta",
            "queue_cta_offer_mismatch",
            "queue_onscreen_cta_mismatch",
            "media_awaiting_render_missing",
            "call_cta_mismatch",
            "call_queue_mismatch",
        ):
            self.assertIn(expected, codes, sorted(codes))

        # 3. Spawned site bundle: clean audit, then tampered bundle must fail with named issues.
        from trojan_core.microtools import discover_microtool_niches, scaffold_microtool_site

        ideas = discover_microtool_niches("Nova Labs", ["local services"], count=1)["ideas"]
        sites_root = self.tmp_path / "spawned_sites"
        site = scaffold_microtool_site(
            ideas[0],
            "Nova Labs",
            {"website": "https://novalabs.example", "instagram": "@novalabs"},
            out_dir=str(sites_root),
        )
        self.assertTrue(site["ok"], site)
        proc_sites = subprocess.run(
            [sys.executable, str(audit_script), "--skip-campaign", "--sites-dir", str(sites_root), "--brand-anchor", "Nova Labs"],
            capture_output=True,
            text=True,
            cwd=str(ROOT),
            env=env,
        )
        self.assertEqual(proc_sites.returncode, 0, proc_sites.stdout[-2000:] + proc_sites.stderr)
        sites_report = json.loads(proc_sites.stdout)
        self.assertTrue(sites_report["ok"], sites_report)
        self.assertEqual(sites_report["sites"]["count"], 1)
        site_result = sites_report["sites"]["sites"][0]
        self.assertTrue(site_result["ok"], site_result["issues"])
        site_summary = site_result["summary"]
        self.assertEqual(site_summary["creator_name"], "Nova Labs")
        self.assertEqual(site_summary["sitemap_urls"], 4)
        self.assertEqual(site_summary["blog_posts"], 3)
        self.assertEqual(site_summary["creator_same_as"], ["https://novalabs.example", "https://www.instagram.com/novalabs/"])
        self.assertEqual(site_summary["utm_sources"], [ideas[0]["utm_source"]])
        self.assertGreaterEqual(site_summary["external_links"], 2)

        site_dir = Path(site["out_dir"])
        index_path = site_dir / "index.html"
        html_text = index_path.read_text(encoding="utf-8")
        html_text = html_text.replace("\u2014 built by Nova Labs", "cheap local services calculator checklist deals")
        html_text = html_text.replace('name="built-by" content="Nova Labs"', 'name="built-by" content="Someone Else"')
        html_text = re.sub(r'\?utm_source=[^"]+', "", html_text)
        index_path.write_text(html_text, encoding="utf-8")
        sitemap_path = site_dir / "sitemap.xml"
        sitemap_path.write_text(re.sub(r"\s*<lastmod>[^<]+</lastmod>", "", sitemap_path.read_text(encoding="utf-8")), encoding="utf-8")
        proc_bad_sites = subprocess.run(
            [sys.executable, str(audit_script), "--skip-campaign", "--sites-dir", str(sites_root), "--brand-anchor", "Nova Labs"],
            capture_output=True,
            text=True,
            cwd=str(ROOT),
            env=env,
        )
        self.assertEqual(proc_bad_sites.returncode, 1)
        bad_sites = json.loads(proc_bad_sites.stdout)
        self.assertFalse(bad_sites["ok"])
        bad_codes = {issue["code"] for issue in bad_sites["sites"]["issues"]}
        for expected in ("alt_attribution_mismatch", "sitemap_missing_lastmod", "brand_meta_mismatch", "utm_missing"):
            self.assertIn(expected, bad_codes, sorted(bad_codes))

    async def test_stdio_server_starts_cleanly(self) -> None:
        """Launch server.py as a real subprocess over MCP stdio and call a tool."""
        from fastmcp import Client
        from fastmcp.client.transports import StdioTransport

        env = {
            "PATH": os.environ.get("PATH", ""),
            "TROJAN_QUEUE_DB": os.environ["TROJAN_QUEUE_DB"],
            "TROJAN_QUEUE_JSON": os.environ["TROJAN_QUEUE_JSON"],
            "TROJAN_MCP_TRANSPORT": "stdio",
        }
        transport = StdioTransport(
            command=sys.executable,
            args=[str(ROOT / "mcp_server" / "server.py")],
            env=env,
            cwd=str(ROOT),
        )
        async with Client(transport) as client:
            tools = await client.list_tools()
            names = {tool.name for tool in tools}
            self.assertTrue(EXPECTED_TOOLS.issubset(names), f"Missing tools over stdio: {EXPECTED_TOOLS - names}")
            self.assertEqual(len(names), len(EXPECTED_TOOLS))

            slot = _data(await client.call_tool("get_next_slot", {"platform": "tiktok"}))
            self.assertTrue(slot["ok"])
            self.assertEqual(slot["platform"], "tiktok")
            self.assertTrue(slot["next_available"].endswith("Z"))
            self.assertIsNone(slot["hook_to_avoid"])

            # Timestamps are sane UTC values close to now.
            scheduled = parse_iso(slot["next_available"])
            self.assertLess(abs((scheduled - utc_now()).total_seconds()), 120)


if __name__ == "__main__":
    unittest.main(verbosity=2)
