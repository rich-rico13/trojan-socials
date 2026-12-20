"""Structured prompts for AI video generators (Kling, Higgsfield, Veo, Runway).

Each angle gets 3-5 second shots with explicit framing, lighting, movement,
subject action, and pacing. Text overlays are listed separately so the editor
adds crisp text instead of asking the video model to render letters.
"""

from __future__ import annotations

import re
from typing import Any

from .strategy import (
    ANGLE_LABELS,
    VIDEO_PLATFORMS,
    StrategyError,
    _brand_name,
    clean_angle_overrides,
    generate_promo_plan,
    normalize_platform,
)

NEGATIVE_PROMPT = (
    "no on-screen text, no logos, no watermarks, no celebrity likeness, no extra fingers, "
    "no deformed hands, no warped product UI, no flicker, no jump cuts inside a shot, no letterboxing"
)

# Setting, mood and shot recipe per angle. Durations are 3-5 seconds by design.
SHOT_RECIPES: dict[str, dict[str, Any]] = {
    "before_after": {
        "setting": "split-screen studio set: left side cool gray and cluttered, right side warm sunlight and minimal",
        "lighting": "left side cool softbox, right side warm window key light; clear color contrast between the two halves",
        "shots": [
            {
                "duration_seconds": 3,
                "framing": "9:16 medium close-up, subject centered in the upper third with clean space at the top for overlay text",
                "movement": "Static for half a second, then a fast 15% punch-in",
                "subject_action": "A hand drops a messy stack of papers or tabs on the left, then slides a phone or laptop showing the finished result into the right half",
                "pacing": "Hard pattern interrupt at frame zero. No fade, no establishing shot.",
                "overlay": "BEFORE → AFTER",
            },
            {
                "duration_seconds": 4,
                "framing": "9:16 tight close-up on the product screen (upper two-thirds of the frame)",
                "movement": "Smooth slow push-in, no handheld shake",
                "subject_action": "A finger taps once and the product runs the task; the progress state changes visibly",
                "pacing": "Cut on every tap. Keep each action under 1.5 seconds.",
                "overlay": "ONE TAP",
            },
            {
                "duration_seconds": 4,
                "framing": "9:16 over-the-shoulder shot showing the screen and the person's relaxed posture",
                "movement": "Slow arc from behind the shoulder toward the screen",
                "subject_action": "The person leans back as the finished result fills the screen, then gives a small nod",
                "pacing": "Calm after the fast cuts. Let the result sit on screen for one full beat.",
                "overlay": "DONE",
            },
            {
                "duration_seconds": 3,
                "framing": "9:16 close-up of the finished result, same framing as shot one's right half",
                "movement": "Static, locked-off frame",
                "subject_action": "Cursor highlights the finished output, then the frame holds",
                "pacing": "Hold for two seconds, then loop back to the opening frame.",
                "overlay": "BEFORE → AFTER",
            },
        ],
    },
    "contrarian": {
        "setting": "matte black studio with one hard side light and a single monitor glowing in the frame",
        "lighting": "low-key lighting, hard cool key from camera right, thin rim light separating the subject from the black wall",
        "shots": [
            {
                "duration_seconds": 3,
                "framing": "9:16 medium shot, subject slightly off-center on the right third, empty dark space on the left for overlay text",
                "movement": "Locked-off camera with a sudden 20% crash zoom on the first beat",
                "subject_action": "A person in a plain dark shirt looks straight into the lens and shakes their head once",
                "pacing": "Start on movement. No title card. Cut immediately after the head shake.",
                "overlay": "DO LESS. GET MORE.",
            },
            {
                "duration_seconds": 4,
                "framing": "9:16 screen capture framed as a physical monitor, camera slightly below eye level",
                "movement": "Quick whip-pan from the person to the monitor",
                "subject_action": "The screen shows three manual steps crossed out one by one in fast succession",
                "pacing": "Three beats in four seconds. Each crossed-out step lands on a cut.",
                "overlay": "THE OLD WAY",
            },
            {
                "duration_seconds": 5,
                "framing": "9:16 macro close-up of the product screen filling the frame",
                "movement": "Smooth lateral slide from left to right across the interface, then a small push-in",
                "subject_action": "The product completes the same task in one clean flow; the cursor moves with purpose and clicks once",
                "pacing": "Fast at the start, then slow down on the result for the last second.",
                "overlay": "ONE STEP",
            },
            {
                "duration_seconds": 4,
                "framing": "9:16 medium shot of the person from shot one, now leaning forward",
                "movement": "Slow push-in ending on a tight close-up",
                "subject_action": "The person taps the monitor once, leans back, and holds eye contact",
                "pacing": "Calm, confident ending. Hold the last frame for a clean loop.",
                "overlay": "DO LESS. GET MORE.",
            },
        ],
    },
    "pov": {
        "setting": "real home office from a first-person viewpoint: cluttered desk, three open tabs on a laptop, morning window light",
        "lighting": "soft natural morning light from camera left, practical desk lamp off, no studio polish",
        "shots": [
            {
                "duration_seconds": 3,
                "framing": "9:16 handheld POV looking down at the desk and laptop screen, slight tilt",
                "movement": "Handheld micro-shake, then a quick tilt up to the messy screen",
                "subject_action": "Hands move between a notebook, a phone, and the laptop, visibly juggling tasks",
                "pacing": "Start mid-motion. Slightly chaotic energy. Hard cut at the end.",
                "overlay": "POV: THE BUSYWORK STOPS TODAY",
            },
            {
                "duration_seconds": 3,
                "framing": "9:16 POV, camera pulled back to show a clean desk and one open laptop",
                "movement": "Locked-off, then a gentle drift forward",
                "subject_action": "Hands rest on the desk; the product interface is already open and running the task",
                "pacing": "Sudden calm. Let the contrast breathe for one beat.",
                "overlay": "SAME DESK. NEW RESULT.",
            },
            {
                "duration_seconds": 4,
                "framing": "9:16 over-the-shoulder close-up of the laptop screen, product centered",
                "movement": "Slow push-in toward the cursor",
                "subject_action": "One click starts the flow; the cursor moves to the finished output and circles it",
                "pacing": "Steady, satisfying rhythm. Cut on the click.",
                "overlay": "ONE CLICK",
            },
            {
                "duration_seconds": 4,
                "framing": "9:16 POV looking at the clean desk, finished result glowing on the screen",
                "movement": "Gentle handheld drift back",
                "subject_action": "Hands pick up the coffee mug and settle back; the screen holds the result",
                "pacing": "Relaxed hold. End on the same composition as shot two for the loop.",
                "overlay": "POV: DONE ON TIME",
            },
        ],
    },
    "demo": {
        "setting": "top-down overhead desk set with a light wood surface, coffee mug, visible analog timer, and the product on a phone or laptop",
        "lighting": "warm daylight from camera left, soft shadows, clean and bright, no colored gels",
        "shots": [
            {
                "duration_seconds": 3,
                "framing": "9:16 top-down overhead shot of the full desk, product centered",
                "movement": "Locked-off overhead camera; timer starts with a quick hand press",
                "subject_action": "A hand places one item on the desk, presses the timer, and taps the product screen once",
                "pacing": "Crisp start. The timer and tap happen in the first second.",
                "overlay": "ONE JOB. ONE TAKE.",
            },
            {
                "duration_seconds": 5,
                "framing": "9:16 macro screen capture of the product, top-down orientation",
                "movement": "Slow rotating push-in; no shake",
                "subject_action": "The product processes the input step by step; progress bar or output updates visibly",
                "pacing": "Faster middle section. One tiny zoom on each state change.",
                "overlay": "RUNNING",
            },
            {
                "duration_seconds": 4,
                "framing": "9:16 top-down medium close-up of the screen with the timer beside it",
                "movement": "Quick 10% punch-out to reveal the timer still running, then settle",
                "subject_action": "The finished output appears on screen; the hand stops the timer",
                "pacing": "Payoff beat on the stop. Hold the result for a full second.",
                "overlay": "FINISHED",
            },
            {
                "duration_seconds": 3,
                "framing": "9:16 top-down overhead shot matching shot one's framing",
                "movement": "Locked-off, identical to shot one",
                "subject_action": "Hand lifts the mug; the finished result stays centered on screen",
                "pacing": "Static hold, then loop straight back to frame one.",
                "overlay": "ONE JOB. ONE TAKE.",
            },
        ],
    },
    "receipt": {
        "setting": "raw phone-camera capture of a real screen on a plain desk, no studio set, slight lens distortion and natural imperfections",
        "lighting": "neutral office daylight, no colored grading, mild screen glare allowed",
        "shots": [
            {
                "duration_seconds": 3,
                "framing": "9:16 vertical phone capture, screen filling 80% of the frame, slightly off-center",
                "movement": "Handheld, subtle sway, then a small push-in onto the finished output",
                "subject_action": "The finished result sits on screen; a cursor circles the key output twice",
                "pacing": "Open on the receipt. No explanation yet. Let curiosity do the work.",
                "overlay": "RAW RESULT",
            },
            {
                "duration_seconds": 4,
                "framing": "9:16 phone capture of the messy starting point, screen at a slight angle",
                "movement": "Handheld pan across the raw input, then snap back to center",
                "subject_action": "The raw input is visible: the unedited file, blank page, or list that needs work",
                "pacing": "Quick pan. Cut before the input becomes boring.",
                "overlay": "THE START",
            },
            {
                "duration_seconds": 5,
                "framing": "9:16 screen capture of the product running, tight on the active area",
                "movement": "Smooth slow push-in, no cuts",
                "subject_action": "The product turns the raw input into the result in one continuous run",
                "pacing": "One unbroken take. Speed up only dead time in the edit, never the result.",
                "overlay": "THE RUN",
            },
            {
                "duration_seconds": 3,
                "framing": "9:16 close-up of the finished output, matching shot one",
                "movement": "Static, locked-off",
                "subject_action": "Cursor highlights the finished result; it remains on screen for the full beat",
                "pacing": "Hold, then hard cut back to the opening frame for the loop.",
                "overlay": "THE RESULT",
            },
        ],
    },
    "confession": {
        "setting": "founder at a wooden table in a real room with one plant and a laptop, warm and lived-in",
        "lighting": "warm window key light from camera left, soft fill from a white wall, shallow depth of field",
        "shots": [
            {
                "duration_seconds": 4,
                "framing": "9:16 medium close-up of the founder, eye level, product slightly out of focus in the foreground",
                "movement": "Subtle handheld drift, then a slow push-in",
                "subject_action": "The founder speaks straight to camera with a calm, tired-honest expression and one small hand gesture",
                "pacing": "Start mid-sentence. No intro. Hold eye contact for the full shot.",
                "overlay": "WHY I BUILT THIS",
            },
            {
                "duration_seconds": 3,
                "framing": "9:16 extreme close-up of the product screen as the founder turns it toward the camera",
                "movement": "Quick rack focus from the founder's hand to the screen, then a small push-in",
                "subject_action": "The laptop or phone is turned to camera; the product interface is already open",
                "pacing": "Hard cut. Energy shifts from talking to proof.",
                "overlay": "THE FIX",
            },
            {
                "duration_seconds": 5,
                "framing": "9:16 tight screen capture of the product doing the job, product centered",
                "movement": "Smooth slow push-in following the cursor",
                "subject_action": "The product completes the exact task the founder described; the result appears on screen",
                "pacing": "One clean run. Cut every dead second, keep the result readable.",
                "overlay": "ONE CLEAN RUN",
            },
            {
                "duration_seconds": 4,
                "framing": "9:16 medium close-up of the founder, same framing as shot one but relaxed",
                "movement": "Locked-off, then a very slow push-in",
                "subject_action": "The founder closes the laptop halfway, smiles once, and holds eye contact",
                "pacing": "Quiet ending. Hold the last look, then loop to shot one.",
                "overlay": "WHY I BUILT THIS",
            },
        ],
    },
}


SHOT_OVERRIDE_FIELDS = {"duration_seconds", "framing", "lighting", "movement", "subject_action", "pacing", "overlay"}


def _clean_shot_overrides(mapping: dict[str, list[dict[str, Any]]] | None) -> dict[str, list[dict[str, Any]]]:
    """Validate per-angle, per-shot partial overrides (shot 1 first)."""
    if not mapping:
        return {}
    if not isinstance(mapping, dict):
        raise StrategyError("invalid_shot_overrides", "shot_overrides must be an object mapping angle_id to a list of partial shot objects.")
    cleaned: dict[str, list[dict[str, Any]]] = {}
    for raw_key, raw_shots in mapping.items():
        key = str(raw_key).strip().lower().replace("-", "_").replace(" ", "_")
        if key not in ANGLE_LABELS:
            raise StrategyError(
                "invalid_shot_overrides",
                f"Unknown angle id {raw_key!r} in shot_overrides. Allowed: {', '.join(sorted(ANGLE_LABELS))}.",
            )
        if not raw_shots:
            continue
        if not isinstance(raw_shots, list) or len(raw_shots) > 8:
            raise StrategyError("invalid_shot_overrides", f"shot_overrides.{key} must be a list of at most 8 partial shot objects.")
        items: list[dict[str, Any]] = []
        for shot_number, raw_item in enumerate(raw_shots, start=1):
            if raw_item is None:
                items.append({})
                continue
            if not isinstance(raw_item, dict):
                raise StrategyError("invalid_shot_overrides", f"shot_overrides.{key}[{shot_number - 1}] must be an object.")
            item: dict[str, Any] = {}
            for field, value in raw_item.items():
                if field not in SHOT_OVERRIDE_FIELDS:
                    raise StrategyError(
                        "invalid_shot_overrides",
                        f"shot_overrides.{key} shot {shot_number} has unknown field {field!r}. Allowed: {', '.join(sorted(SHOT_OVERRIDE_FIELDS))}.",
                    )
                if field == "duration_seconds":
                    try:
                        duration = int(value)
                    except (TypeError, ValueError) as exc:
                        raise StrategyError("invalid_shot_overrides", f"shot_overrides.{key} shot {shot_number} duration_seconds must be an integer from 3 to 5.") from exc
                    if duration < 3 or duration > 5:
                        raise StrategyError("invalid_shot_overrides", f"shot_overrides.{key} shot {shot_number} duration_seconds must be 3-5 seconds.")
                    item[field] = duration
                    continue
                text = re.sub(r"\s+", " ", str(value or "")).strip()
                if not text:
                    continue
                limit = 80 if field == "overlay" else 500
                if len(text) > limit:
                    raise StrategyError("invalid_shot_overrides", f"shot_overrides.{key} shot {shot_number} {field} is {len(text)} characters; keep it under {limit}.")
                item[field] = text
            items.append(item)
        if any(items):
            cleaned[key] = items
    return cleaned


def _shot_prompt(
    *,
    shot: dict[str, Any],
    setting: str,
    product_subject: str,
    visual_style: str,
) -> str:
    return (
        f"Vertical 9:16, {shot['duration_seconds']} seconds, {visual_style}. "
        f"Setting: {setting}. Framing: {shot['framing']}. "
        f"Lighting: {shot['lighting']}. "
        f"Camera movement: {shot['movement']}. "
        f"Subject action: {shot['subject_action']}. Show {product_subject} visibly in use where the action calls for the product. "
        f"Pacing: {shot['pacing']} "
        "Leave clean negative space for text overlay. Do not render any text, captions, logos, or UI labels in the generated video."
    )


def _sequence_prompt(shots: list[dict[str, Any]], setting: str, product_subject: str) -> str:
    lines = [f"A 9:16 vertical short-form video in three to four shots. Setting: {setting}."]
    for shot in shots:
        lines.append(
            f"Shot {shot['shot_number']} ({shot['duration_seconds']}s) — {shot['framing']}. "
            f"Action: {shot['subject_action']} Camera: {shot['movement']} Pacing: {shot['pacing']}"
        )
    lines.append(f"Keep {product_subject} consistent across every shot. No on-screen text; overlays are added in the edit.")
    return " ".join(lines)


def write_video_prompts(
    *,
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
    """Write three distinct, generator-ready video prompt packs for one product/feature."""
    platform_norm = normalize_platform(platform)
    if platform_norm not in VIDEO_PLATFORMS:
        raise StrategyError(
            "not_a_video_platform",
            "write_video_prompts supports tiktok, instagram, and youtube_shorts only. Use draft_posts for text platforms.",
            {"platform": platform_norm},
        )
    product_clean = re.sub(r"\s+", " ", (product or "").strip())
    feature_clean = re.sub(r"\s+", " ", (feature or "").strip())
    if not product_clean:
        raise StrategyError("invalid_input", "product is required.")
    style = re.sub(r"\s+", " ", (visual_style or "").strip()) or "clean cinematic realism"
    variant = max(1, int(variant or 1))

    hooks = clean_angle_overrides(angle_hooks, "angle_hooks", 140)
    overlays = clean_angle_overrides(angle_overlays, "angle_overlays", 80)
    visuals = clean_angle_overrides(angle_visuals, "angle_visuals", 400)
    settings = clean_angle_overrides(angle_settings, "angle_settings", 400)
    shots_by_angle = _clean_shot_overrides(shot_overrides)
    plan_product = f"{product_clean}: {feature_clean}" if feature_clean else product_clean
    plan = generate_promo_plan(
        product=plan_product,
        platform=platform_norm,
        audience=audience,
        offer=offer,
        variant=variant,
        angle_hooks=hooks,
        angle_overlays=overlays,
        angle_visuals=visuals,
        angle_settings=settings,
        cta=cta,
    )
    if plan.get("verdict") == "reject":
        # Only happens for placeholder product names. Pass the refusal straight through.
        return plan  # type: ignore[return-value]

    brand = _brand_name(product_clean)
    product_subject = f"the product '{brand}'" + (f" with the '{feature_clean}' feature" if feature_clean else "")
    ops: list[str] = []
    generators: list[str] = ["kling", "higgsfield", "veo", "runway"]

    prompt_packs: list[dict[str, Any]] = []
    for index, angle in enumerate(plan["angles"], start=1):
        recipe = SHOT_RECIPES[angle["angle_id"]]
        setting = settings.get(angle["angle_id"], recipe["setting"])
        lighting_base = recipe["lighting"]
        shots: list[dict[str, Any]] = []
        original_first_overlay = recipe["shots"][0].get("overlay", "")
        is_bookended = recipe["shots"][-1].get("overlay") == original_first_overlay
        overrides_for_angle = shots_by_angle.get(angle["angle_id"], [])
        if len(overrides_for_angle) > len(recipe["shots"]):
            raise StrategyError(
                "invalid_shot_overrides",
                f"shot_overrides.{angle['angle_id']} has {len(overrides_for_angle)} shots; this angle has {len(recipe['shots'])}.",
            )
        for shot_number, raw_shot in enumerate(recipe["shots"], start=1):
            shot = dict(raw_shot)
            shot["shot_number"] = shot_number
            shot["lighting"] = shot.get("lighting") or lighting_base
            if angle["angle_id"] in overlays:
                is_last_loop = shot_number == len(recipe["shots"]) and is_bookended
                if shot_number == 1 or is_last_loop:
                    shot["overlay"] = overlays[angle["angle_id"]]
            if shot_number <= len(overrides_for_angle):
                shot.update(overrides_for_angle[shot_number - 1])
            shot["prompt"] = _shot_prompt(
                shot=shot,
                setting=setting,
                product_subject=product_subject,
                visual_style=style,
            )
            shots.append(shot)

        sequence = _sequence_prompt(shots, setting, product_subject)
        first_shot_prompt = shots[0]["prompt"]
        hook = angle["hook_used"]
        pack_cta = angle["cta"]
        total_seconds = sum(int(shot["duration_seconds"]) for shot in shots)

        prompt_packs.append(
            {
                "angle_number": index,
                "angle_id": angle["angle_id"],
                "name": angle["name"],
                "target_emotion": angle["target_emotion"],
                "hook_used": hook,
                "angle": hook,
                "visual_setting": setting,
                "why_this_angle_is_different": angle["why_it_works"],
                "first_2s_hook": angle["first_2s_hook"],
                "retention_loop": angle["retention_loop"],
                "cta": pack_cta,
                "total_duration_seconds": total_seconds,
                "shot_count": len(shots),
                "negative_prompt": NEGATIVE_PROMPT,
                "overlay_plan": [
                    {"shot": shot["shot_number"], "text": shot["overlay"], "place": "upper third, safe zone"}
                    for shot in shots
                ],
                "editor_notes": [
                    "Add all text overlays in the edit. AI video models still garble small text.",
                    "Keep captions on every spoken beat, high contrast, inside the 9:16 safe zone.",
                    f"End CTA overlay: {pack_cta}",
                    "Keep the product UI consistent between shots. Regenerate any shot that warps it.",
                ],
                "shots": shots,
                "generator_prompts": {
                    "kling": {
                        "mode_hint": "professional / high-quality mode where available",
                        "aspect_ratio": "9:16",
                        "clip_seconds": 5,
                        "prompt": sequence,
                        "negative_prompt": NEGATIVE_PROMPT,
                        "shot_prompts": [shot["prompt"] for shot in shots],
                    },
                    "higgsfield": {
                        "preset_hint": "product ad / handheld / cinematic, depending on the angle",
                        "aspect_ratio": "9:16",
                        "clip_seconds": 5,
                        "prompt": sequence,
                        "negative_prompt": NEGATIVE_PROMPT,
                        "shot_prompts": [shot["prompt"] for shot in shots],
                    },
                    "veo": {
                        "aspect_ratio": "9:16",
                        "clip_seconds": 5,
                        "prompt": sequence,
                        "negative_prompt": NEGATIVE_PROMPT,
                        "audio_hint": "Generate ambient room tone only. Add voiceover and music in the edit.",
                        "shot_prompts": [shot["prompt"] for shot in shots],
                    },
                    "runway": {
                        "aspect_ratio": "9:16",
                        "clip_seconds": 5,
                        "camera_preset_hint": "use the camera movement written in each shot prompt",
                        "prompt": sequence,
                        "negative_prompt": NEGATIVE_PROMPT,
                        "shot_prompts": [shot["prompt"] for shot in shots],
                    },
                },
            }
        )
        ops.append(
            f"Generate {len(shots)} shots x {total_seconds}s for angle {index} ({angle['angle_id']}); pull the per-shot prompt list and negative prompt for each generation. Do not reuse the setting or opening frame from another angle."
        )

    return {
        "ok": True,
        "product": product_clean,
        "feature": feature_clean or None,
        "platform": platform_norm,
        "visual_style": style,
        "variant": variant,
        "core_pitch": plan["core_pitch"],
        "distinctness_rule": "Three angles. Different opening hook, different visual setting, same core pitch. Never post the same edit three times.",
        "target_generators": generators,
        "angles": prompt_packs,
        "generator_limits_note": (
            "Duration settings differ by model and plan. Prompts are written as 3-5 second shots; generate one shot at a time "
            "and trim in the edit. Check your generator account for current limits."
        ),
        "operator_checklist": ops + [
            "Generate each shot separately, pick the best take, then assemble in the edit.",
            "Add overlays, captions, voiceover, and music in the edit, not in the generator.",
            "Export native 9:16 at 1080x1920. Remove any generator watermark before posting (paid plans usually allow this).",
        ],
    }
