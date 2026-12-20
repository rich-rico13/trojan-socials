"""Analytics snapshots and the analyze_winners feedback loop."""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Callable

from .queue_store import QueueStore, normalize_hook
from .strategy import ANGLE_LABELS, normalize_platform
from .utils import to_iso, utc_now

SCORE_WEIGHTS = {
    "relative_views": 0.25,
    "relative_avg_watch_time": 0.20,
    "retention_1_minus_skip_rate": 0.20,
    "share_rate_capped_at_5pct": 0.20,
    "click_rate_capped_at_3pct": 0.15,
}

SCORE_EXPLANATION = (
    "Score 0-100 compares posts inside this tracker only. It weights relative views (25%), relative average "
    "watch time (20%), retention = 1 - skip_rate (20%), share rate capped at 5% (20%), and click rate capped "
    "at 3% (15%). It is a sorting aid, not a causal verdict."
)


def _num(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _has_data(metrics: dict[str, Any]) -> bool:
    if not isinstance(metrics, dict):
        return False
    for key, value in metrics.items():
        if _num(value) > 0:
            return True
    return False


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def enrich_metrics(metrics: dict[str, Any]) -> dict[str, Any]:
    """Add derived rates without changing the stored metrics."""
    views = _num(metrics.get("views"))
    shares = _num(metrics.get("shares"))
    clicks = _num(metrics.get("clicks"))
    skip_rate = _clamp(_num(metrics.get("skip_rate")))
    return {
        "retention_rate": round(1.0 - skip_rate, 4),
        "share_rate": round(shares / views, 6) if views > 0 else 0.0,
        "click_rate": round(clicks / views, 6) if views > 0 else 0.0,
        "shares_per_1k_views": round(shares / views * 1000, 2) if views > 0 else 0.0,
        "clicks_per_1k_views": round(clicks / views * 1000, 2) if views > 0 else 0.0,
    }


def _score(metrics: dict[str, Any], max_views: float, max_watch: float) -> float | None:
    if not _has_data(metrics):
        return None
    views = _num(metrics.get("views"))
    watch = _num(metrics.get("avg_watch_time"))
    skip_rate = _clamp(_num(metrics.get("skip_rate")))
    shares = _num(metrics.get("shares"))
    clicks = _num(metrics.get("clicks"))

    relative_views = views / max_views if max_views > 0 else 0.0
    relative_watch = watch / max_watch if max_watch > 0 else 0.0
    retention = 1.0 - skip_rate
    share_rate = shares / views if views > 0 else 0.0
    click_rate = clicks / views if views > 0 else 0.0

    score = 100.0 * (
        SCORE_WEIGHTS["relative_views"] * _clamp(relative_views)
        + SCORE_WEIGHTS["relative_avg_watch_time"] * _clamp(relative_watch)
        + SCORE_WEIGHTS["retention_1_minus_skip_rate"] * retention
        + SCORE_WEIGHTS["share_rate_capped_at_5pct"] * _clamp(share_rate / 0.05)
        + SCORE_WEIGHTS["click_rate_capped_at_3pct"] * _clamp(click_rate / 0.03)
    )
    return round(score, 1)


def _scored_posts(store: QueueStore, platform: str | None = None) -> list[dict[str, Any]]:
    platform_norm = normalize_platform(platform) if platform else None
    posts = store.list_posts(platform=platform_norm, limit=1000)
    with_data = [post for post in posts if _has_data(post.get("metrics", {}))]
    max_views = max((_num(post["metrics"].get("views")) for post in with_data), default=0.0)
    max_watch = max((_num(post["metrics"].get("avg_watch_time")) for post in with_data), default=0.0)

    scored: list[dict[str, Any]] = []
    for post in with_data:
        metrics = post["metrics"]
        score = _score(metrics, max_views, max_watch)
        scored.append(
            {
                "post_id": post["post_id"],
                "platform": post["platform"],
                "status": post["status"],
                "scheduled_for": post["scheduled_for"],
                "hook_used": post["hook_used"],
                "video_angle": post["video_angle"] or "unknown",
                "angle_name": ANGLE_LABELS.get(post["video_angle"], post["video_angle"] or "Unknown"),
                "metrics": metrics,
                "derived": enrich_metrics(metrics),
                "score": score if score is not None else 0.0,
            }
        )
    scored.sort(key=lambda item: (item["score"], item["scheduled_for"]), reverse=True)
    return scored


def _aggregate_posts(posts: list[dict[str, Any]]) -> dict[str, Any]:
    with_data = [post for post in posts if _has_data(post.get("metrics", {}))]
    total_views = sum(_num(post["metrics"].get("views")) for post in with_data)
    total_shares = sum(_num(post["metrics"].get("shares")) for post in with_data)
    total_clicks = sum(_num(post["metrics"].get("clicks")) for post in with_data)
    weights = [_num(post["metrics"].get("views")) for post in with_data]
    weight_sum = sum(weights)
    if with_data and weight_sum > 0:
        avg_watch = sum(_num(post["metrics"].get("avg_watch_time")) * weight for post, weight in zip(with_data, weights)) / weight_sum
        avg_skip = sum(_clamp(_num(post["metrics"].get("skip_rate"))) * weight for post, weight in zip(with_data, weights)) / weight_sum
    elif with_data:
        avg_watch = sum(_num(post["metrics"].get("avg_watch_time")) for post in with_data) / len(with_data)
        avg_skip = sum(_clamp(_num(post["metrics"].get("skip_rate"))) for post in with_data) / len(with_data)
    else:
        avg_watch = 0.0
        avg_skip = 0.0

    return {
        "posts_tracked": len(posts),
        "posts_with_metrics": len(with_data),
        "views": int(total_views),
        "shares": int(total_shares),
        "clicks": int(total_clicks),
        "avg_watch_time": round(avg_watch, 3) if with_data else 0.0,
        "avg_skip_rate": round(avg_skip, 4) if with_data else 0.0,
        "derived": {
            "retention_rate": round(1.0 - avg_skip, 4) if with_data else 0.0,
            "share_rate": round(total_shares / total_views, 6) if total_views > 0 else 0.0,
            "click_rate": round(total_clicks / total_views, 6) if total_views > 0 else 0.0,
        },
    }


def pull_analytics(*, platform: str | None = None, store: QueueStore | None = None) -> dict[str, Any]:
    """Pull a local analytics snapshot from the queue tracker, grouped by platform and angle."""
    store = store or QueueStore()
    platform_norm = normalize_platform(platform) if platform else None
    posts = store.list_posts(platform=platform_norm, limit=1000)
    scored = _scored_posts(store, platform_norm)

    status_counts: dict[str, int] = defaultdict(int)
    for post in posts:
        status_counts[post["status"]] += 1

    platforms = sorted({post["platform"] for post in posts}) if posts else []
    by_platform: dict[str, Any] = {}
    for name in platforms:
        group = [post for post in posts if post["platform"] == name]
        by_platform[name] = _aggregate_posts(group)

    score_by_id = {item["post_id"]: item["score"] for item in scored}
    angle_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for post in posts:
        if _has_data(post.get("metrics", {})):
            angle_groups[post["video_angle"] or "unknown"].append(post)

    by_angle: list[dict[str, Any]] = []
    for angle_id, group in angle_groups.items():
        aggregate = _aggregate_posts(group)
        scores = [score_by_id.get(post["post_id"], 0.0) for post in group]
        by_angle.append(
            {
                "angle_id": angle_id,
                "angle_name": ANGLE_LABELS.get(angle_id, angle_id or "Unknown"),
                "samples": len(group),
                "avg_score": round(sum(scores) / len(scores), 1) if scores else 0.0,
                "views": aggregate["views"],
                "shares": aggregate["shares"],
                "clicks": aggregate["clicks"],
                "avg_watch_time": aggregate["avg_watch_time"],
                "avg_skip_rate": aggregate["avg_skip_rate"],
                "share_rate": aggregate["derived"]["share_rate"],
                "click_rate": aggregate["derived"]["click_rate"],
            }
        )
    by_angle.sort(key=lambda item: (item["avg_score"], item["samples"]), reverse=True)

    platform_snapshot = _aggregate_posts(posts)
    return {
        "status": "ok",
        "source": "local_queue_tracker",
        "generated_at": to_iso(utc_now()),
        "filters": {"platform": platform_norm},
        "status_counts": dict(sorted(status_counts.items())),
        "totals": platform_snapshot,
        "by_platform": by_platform,
        "by_angle": by_angle,
        "top_posts": [
            {
                "post_id": item["post_id"],
                "platform": item["platform"],
                "video_angle": item["video_angle"],
                "angle_name": item["angle_name"],
                "hook_used": item["hook_used"],
                "score": item["score"],
                "metrics": item["metrics"],
                "derived": item["derived"],
                "scheduled_for": item["scheduled_for"],
            }
            for item in scored[:5]
        ],
        "note": (
            "This snapshot reads metrics logged in queue.json / queue.db. Log numbers from each platform's "
            "native analytics before calling analyze_winners."
        ),
    }


def _group_stats(
    scored: list[dict[str, Any]],
    key_fn: Callable[[dict[str, Any]], str],
    label_fn: Callable[[str, dict[str, Any]], str],
) -> list[dict[str, Any]]:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in scored:
        groups[key_fn(item)].append(item)

    result: list[dict[str, Any]] = []
    for key, items in groups.items():
        total_views = sum(_num(item["metrics"].get("views")) for item in items)
        total_shares = sum(_num(item["metrics"].get("shares")) for item in items)
        total_clicks = sum(_num(item["metrics"].get("clicks")) for item in items)
        result.append(
            {
                "key": key,
                "label": label_fn(key, items[0]),
                "samples": len(items),
                "avg_score": round(sum(item["score"] for item in items) / len(items), 1),
                "avg_views": round(total_views / len(items), 1),
                "avg_watch_time": round(sum(_num(item["metrics"].get("avg_watch_time")) for item in items) / len(items), 3),
                "avg_skip_rate": round(sum(_clamp(_num(item["metrics"].get("skip_rate"))) for item in items) / len(items), 4),
                "total_shares": int(total_shares),
                "total_clicks": int(total_clicks),
                "share_rate": round(total_shares / total_views, 6) if total_views > 0 else 0.0,
                "click_rate": round(total_clicks / total_views, 6) if total_views > 0 else 0.0,
                "post_ids": [item["post_id"] for item in items],
            }
        )
    result.sort(key=lambda item: (item["avg_score"], item["samples"]), reverse=True)
    return result


def analyze_winners(
    *,
    platform: str | None = None,
    min_samples: int = 1,
    store: QueueStore | None = None,
) -> dict[str, Any]:
    """Read logged metrics and say which hooks and angles to double down on next."""
    store = store or QueueStore()
    platform_norm = normalize_platform(platform) if platform else None
    try:
        min_samples = max(1, int(min_samples))
    except (TypeError, ValueError):
        min_samples = 1
    scored = _scored_posts(store, platform_norm)

    if not scored:
        return {
            "status": "no_data",
            "platform": platform_norm,
            "min_samples": min_samples,
            "summary": "No metrics logged yet. Log views, skip_rate, avg_watch_time, shares, and clicks before judging winners.",
            "confidence": "none",
            "confidence_note": "No scored posts. Any 'winner' you pick now is a guess.",
            "double_down_hooks": [],
            "double_down_angles": [],
            "retire_or_fix": [],
            "insufficient_data": [],
            "top_posts": [],
            "recommended_next_batch": [
                "Publish the approved angles in separate slots, then log metrics for each post.",
                "Call analyze_winners again after at least 3 posts have metrics.",
            ],
            "scoring": {"weights": SCORE_WEIGHTS, "explanation": SCORE_EXPLANATION},
        }

    hook_groups = _group_stats(
        scored,
        key_fn=lambda item: normalize_hook(item["hook_used"]),
        label_fn=lambda _key, item: item["hook_used"],
    )
    angle_groups = _group_stats(
        scored,
        key_fn=lambda item: item["video_angle"] or "unknown",
        label_fn=lambda key, _item: ANGLE_LABELS.get(key, key.replace("_", " ").title()),
    )
    for group in angle_groups:
        group["angle_id"] = group["key"]

    eligible_hooks = [group for group in hook_groups if group["samples"] >= min_samples]
    eligible_angles = [group for group in angle_groups if group["samples"] >= min_samples]
    double_down_hooks = eligible_hooks[:3]
    double_down_angles = eligible_angles[:3]
    top_hook_keys = {group["key"] for group in double_down_hooks}
    top_angle_keys = {group["key"] for group in double_down_angles}

    retire_or_fix = [
        {"type": "hook", **group}
        for group in reversed(hook_groups)
        if group["key"] not in top_hook_keys and group["avg_score"] < 45.0
    ][:2]
    retire_or_fix += [
        {"type": "angle", **group}
        for group in reversed(angle_groups)
        if group["key"] not in top_angle_keys and group["avg_score"] < 45.0
    ][:2]
    retire_or_fix = retire_or_fix[:3]

    insufficient_data: list[dict[str, Any]] = []
    for group in hook_groups:
        if group["samples"] < min_samples:
            insufficient_data.append({"type": "hook", "label": group["label"], "samples": group["samples"], "avg_score": group["avg_score"]})
    for group in angle_groups:
        if group["samples"] < min_samples:
            insufficient_data.append({"type": "angle", "label": group["label"], "samples": group["samples"], "avg_score": group["avg_score"]})

    total = len(scored)
    max_hook_samples = max((group["samples"] for group in hook_groups), default=0)
    max_angle_samples = max((group["samples"] for group in angle_groups), default=0)
    if total < 3 or max_hook_samples < 2:
        confidence = "low"
        confidence_note = "Fewer than 3 posts have metrics, or no hook has 2 samples. Treat this as directional, not proof."
    elif max_hook_samples < 3 or max_angle_samples < 3:
        confidence = "medium"
        confidence_note = "At least one winning group has fewer than 3 samples. One outlier can still flip the ranking."
    else:
        confidence = "high"
        confidence_note = "Winning hook and angle groups each have at least 3 samples. Keep comparing within this tracker only."

    next_batch: list[str] = []
    if double_down_hooks:
        best_hook = double_down_hooks[0]
        next_batch.append(
            f"Write the next 3 angles around the winning hook pattern: '{best_hook['label']}' "
            f"(avg score {best_hook['avg_score']}/100 across {best_hook['samples']} post(s)). "
            "Keep the promise and the emotion. Change the visual setting. Do not reuse the exact opening line."
        )
    if double_down_angles:
        best_angle = double_down_angles[0]
        next_batch.append(
            f"Give the '{best_angle['label']}' angle the next prime slot "
            f"(avg score {best_angle['avg_score']}/100, share rate {best_angle['share_rate']:.2%}, "
            f"click rate {best_angle['click_rate']:.2%})."
        )
    if retire_or_fix:
        worst = retire_or_fix[0]
        next_batch.append(
            f"Retire or rewrite the {worst['type']} '{worst['label']}' (avg score {worst['avg_score']}/100). "
            "If you test it again, replace the first two seconds, not the caption."
        )
    if confidence in {"low", "medium"}:
        next_batch.append("Log at least 3 posts per winning group before making a large cadence or budget change.")
    next_batch.append("Generate the next batch with generate_promo_plan(variant=...) so hooks differ, then gate the idea with evaluate_idea before scheduling.")

    return {
        "status": "ok",
        "platform": platform_norm,
        "min_samples": min_samples,
        "summary": (
            f"{total} scored post(s). Best hook: '{double_down_hooks[0]['label']}'."
            if double_down_hooks
            else f"{total} scored post(s), but no hook group reached min_samples={min_samples}."
        ),
        "confidence": confidence,
        "confidence_note": confidence_note,
        "double_down_hooks": double_down_hooks,
        "double_down_angles": double_down_angles,
        "retire_or_fix": retire_or_fix,
        "insufficient_data": insufficient_data,
        "top_posts": scored[:5],
        "recommended_next_batch": next_batch,
        "scoring": {"weights": SCORE_WEIGHTS, "explanation": SCORE_EXPLANATION},
        "caveats": [
            "Scores compare only the stored posts; they are not causal proof.",
            "Small samples are noisy. One outlier can create a false winner.",
            "Do not invent or backfill metrics. Log real numbers from native analytics.",
        ],
    }
