"""SQLite-backed campaign queue with JSON mirror, cooldowns, and hook rotation.

SQLite is the source of truth. ``queue.json`` is rewritten after every change so
the queue is easy to inspect, diff, and persist in Git for cloud runs.
"""

from __future__ import annotations

import json
import os
import random
import re
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .config import (
    ROOT,
    cooldown_range,
    global_min_gap_minutes,
    queue_db_path,
    queue_json_path,
)
from .utils import parse_iso, to_iso, utc_now

DEFAULT_METRICS: dict[str, Any] = {
    "views": 0,
    "skip_rate": 0.0,
    "avg_watch_time": 0.0,
    "shares": 0,
    "clicks": 0,
}
INT_METRICS = (
    "views",
    "shares",
    "clicks",
    "likes",
    "comments",
    "saves",
    "profile_visits",
    "followers_gained",
)
FLOAT_METRICS = ("avg_watch_time", "skip_rate", "watch_through_rate")
RATE_METRICS = ("skip_rate", "watch_through_rate")
ALL_METRICS = set(INT_METRICS) | set(FLOAT_METRICS)

STATUSES = ("queued", "publishing", "published", "failed", "cancelled")
ACTIVE_STATUSES = ("queued", "publishing", "published", "failed")

POST_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{1,63}$")

SCHEMA = """
CREATE TABLE IF NOT EXISTS posts (
    post_id TEXT PRIMARY KEY,
    platform TEXT NOT NULL,
    hook_used TEXT NOT NULL,
    video_angle TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'queued',
    scheduled_for TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    caption TEXT NOT NULL DEFAULT '',
    hashtags TEXT NOT NULL DEFAULT '[]',
    cta TEXT NOT NULL DEFAULT '',
    media_url TEXT NOT NULL DEFAULT '',
    keywords TEXT NOT NULL DEFAULT '[]',
    trial_graduation TEXT NOT NULL DEFAULT '',
    trial_mode TEXT NOT NULL DEFAULT '',
    trial_fallback INTEGER NOT NULL DEFAULT 0,
    thread TEXT NOT NULL DEFAULT '[]',
    metadata TEXT NOT NULL DEFAULT '{}',
    cooldown_minutes INTEGER NOT NULL DEFAULT 0,
    remote_id TEXT NOT NULL DEFAULT '',
    error TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    published_at TEXT NOT NULL DEFAULT '',
    metrics TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_posts_schedule ON posts (scheduled_for);
CREATE INDEX IF NOT EXISTS idx_posts_platform ON posts (platform, scheduled_for);
CREATE INDEX IF NOT EXISTS idx_posts_status ON posts (status, scheduled_for);
"""


class QueueError(Exception):
    """A guardrail or validation failure with a stable machine-readable code."""

    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "details": self.details}


def normalize_hook(hook: str) -> str:
    """Case- and punctuation-insensitive form used for rotation checks."""
    cleaned = re.sub(r"[^\w\s]", " ", (hook or "").lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def _json_load(value: str | None, default: Any) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


def _clean_str_list(values: list[str] | None) -> list[str]:
    if not values:
        return []
    return [str(item).strip() for item in values if str(item).strip()]


class QueueStore:
    """All queue reads and writes go through this class."""

    def __init__(self, db_path: str | Path | None = None, json_path: str | Path | None = None):
        self.db_path = Path(db_path) if db_path else queue_db_path()
        self.json_path = Path(json_path) if json_path else queue_json_path()
        self._init_db()
        if not self.json_path.exists():
            self.export_queue_json()

    # ------------------------------------------------------------------ setup
    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), timeout=30, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 30000")
        return conn

    def _init_db(self) -> None:
        conn = self._connect()
        try:
            conn.executescript(SCHEMA)
        finally:
            conn.close()

    # --------------------------------------------------------------- mapping
    @staticmethod
    def _from_row(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["hashtags"] = _json_load(data.get("hashtags"), [])
        data["keywords"] = _json_load(data.get("keywords"), [])
        data["thread"] = _json_load(data.get("thread"), [])
        data["metadata"] = _json_load(data.get("metadata"), {})
        saved_metrics = _json_load(data.get("metrics"), {})
        data["metrics"] = {**DEFAULT_METRICS, **saved_metrics}
        data["trial_fallback"] = bool(data.get("trial_fallback"))
        return data

    @staticmethod
    def _fetch(conn: sqlite3.Connection, post_id: str) -> sqlite3.Row | None:
        return conn.execute("SELECT * FROM posts WHERE post_id = ?", (post_id,)).fetchone()

    # ------------------------------------------------------------- guardrails
    @staticmethod
    def _hook_rotation(
        conn: sqlite3.Connection, platform: str, hook: str, ignore_post_id: str | None = None
    ) -> dict[str, Any]:
        sql = "SELECT post_id, hook_used, status, scheduled_for FROM posts WHERE platform = ? AND status != 'cancelled'"
        params: list[Any] = [platform]
        if ignore_post_id:
            sql += " AND post_id != ?"
            params.append(ignore_post_id)
        sql += " ORDER BY scheduled_for DESC, created_at DESC LIMIT 1"
        previous = conn.execute(sql, params).fetchone()
        if previous is None:
            return {"ok": True, "previous_hook": None, "previous_post_id": None, "message": "No previous hook on this platform."}
        if normalize_hook(previous["hook_used"]) == normalize_hook(hook):
            return {
                "ok": False,
                "previous_hook": previous["hook_used"],
                "previous_post_id": previous["post_id"],
                "message": (
                    f"Hook rotation blocked: this platform's latest post ({previous['post_id']}) already uses this "
                    "opening hook. Rewrite the first two seconds or pick another angle."
                ),
            }
        return {
            "ok": True,
            "previous_hook": previous["hook_used"],
            "previous_post_id": previous["post_id"],
            "message": "Hook differs from the previous post on this platform.",
        }

    @staticmethod
    def _anchor_rows(
        conn: sqlite3.Connection, platform: str, ignore_post_id: str | None = None
    ) -> tuple[sqlite3.Row | None, sqlite3.Row | None]:
        params: list[Any] = [platform]
        same_sql = "SELECT * FROM posts WHERE platform = ? AND status != 'cancelled'"
        if ignore_post_id:
            same_sql += " AND post_id != ?"
            params.append(ignore_post_id)
        same_sql += " ORDER BY scheduled_for DESC, created_at DESC LIMIT 1"
        same = conn.execute(same_sql, params).fetchone()

        other_sql = "SELECT * FROM posts WHERE platform != ? AND status != 'cancelled'"
        other_params: list[Any] = [platform]
        if ignore_post_id:
            other_sql += " AND post_id != ?"
            other_params.append(ignore_post_id)
        other_sql += " ORDER BY scheduled_for DESC, created_at DESC LIMIT 1"
        other = conn.execute(other_sql, other_params).fetchone()
        return same, other

    def _next_slot(
        self, conn: sqlite3.Connection, platform: str, now: datetime, ignore_post_id: str | None = None
    ) -> dict[str, Any]:
        minimum, maximum = cooldown_range()
        gap = random.SystemRandom().randint(minimum, maximum)
        same, other = self._anchor_rows(conn, platform, ignore_post_id)
        global_gap = global_min_gap_minutes()

        candidate = now
        if same is not None:
            candidate = max(candidate, parse_iso(same["scheduled_for"]) + timedelta(minutes=gap))
        if other is not None and global_gap > 0:
            candidate = max(candidate, parse_iso(other["scheduled_for"]) + timedelta(minutes=global_gap))

        return {
            "platform": platform,
            "now": to_iso(now),
            "next_available": to_iso(candidate),
            "random_gap_minutes": gap,
            "cooldown_window_minutes": {"min": minimum, "max": maximum},
            "global_min_gap_minutes": global_gap,
            "last_same_platform_post": same["scheduled_for"] if same is not None else None,
            "last_other_platform_post": (
                {"post_id": other["post_id"], "platform": other["platform"], "scheduled_for": other["scheduled_for"]}
                if other is not None
                else None
            ),
        }

    def _validate_explicit_slot(
        self,
        conn: sqlite3.Connection,
        platform: str,
        when: datetime,
        now: datetime,
        ignore_post_id: str | None = None,
    ) -> dict[str, Any]:
        minimum, _ = cooldown_range()
        global_gap = global_min_gap_minutes()
        same, other = self._anchor_rows(conn, platform, ignore_post_id)
        blockers: list[dict[str, Any]] = []

        if when < now:
            blockers.append({"code": "in_the_past", "message": f"scheduled_for {to_iso(when)} is earlier than now ({to_iso(now)})."})

        earliest_same = None
        if same is not None:
            earliest_same = parse_iso(same["scheduled_for"]) + timedelta(minutes=minimum)
            if when < earliest_same:
                blockers.append(
                    {
                        "code": "cooldown",
                        "message": (
                            f"Cooldown blocked: the last {platform} post is at {same['scheduled_for']}. "
                            f"Earliest allowed is {to_iso(earliest_same)} ({minimum} minute minimum gap)."
                        ),
                        "earliest_allowed": to_iso(earliest_same),
                        "conflicts_with": same["post_id"],
                    }
                )

        earliest_global = None
        if other is not None and global_gap > 0:
            earliest_global = parse_iso(other["scheduled_for"]) + timedelta(minutes=global_gap)
            if when < earliest_global:
                blockers.append(
                    {
                        "code": "global_cooldown",
                        "message": (
                            f"Global spacing blocked: the latest post on another platform ({other['platform']}) is at "
                            f"{other['scheduled_for']}. Earliest allowed is {to_iso(earliest_global)} "
                            f"({global_gap} minute minimum gap)."
                        ),
                        "earliest_allowed": to_iso(earliest_global),
                        "conflicts_with": other["post_id"],
                    }
                )

        return {
            "ok": not blockers,
            "earliest_same_platform": to_iso(earliest_same) if earliest_same else None,
            "earliest_global": to_iso(earliest_global) if earliest_global else None,
            "blockers": blockers,
        }

    # ---------------------------------------------------------------- reads
    def get_post(self, post_id: str) -> dict[str, Any]:
        conn = self._connect()
        try:
            row = self._fetch(conn, post_id)
            if row is None:
                raise QueueError("not_found", f"No queue post with id {post_id!r}.", {"post_id": post_id})
            return self._from_row(row)
        finally:
            conn.close()

    def list_posts(
        self,
        *,
        status: str | None = None,
        platform: str | None = None,
        limit: int = 100,
        due_before: str | None = None,
    ) -> list[dict[str, Any]]:
        limit = max(1, min(int(limit), 1000))
        sql = "SELECT * FROM posts WHERE 1 = 1"
        params: list[Any] = []
        if status:
            sql += " AND status = ?"
            params.append(status)
        elif due_before:
            sql += " AND status = 'queued'"
        if platform:
            sql += " AND platform = ?"
            params.append(platform)
        if due_before:
            when = parse_iso(due_before, field="due_before") if isinstance(due_before, str) else due_before
            sql += " AND scheduled_for <= ?"
            params.append(to_iso(when))
            sql += " ORDER BY scheduled_for ASC, created_at ASC LIMIT ?"
        else:
            sql += " ORDER BY scheduled_for DESC, created_at DESC LIMIT ?"
        params.append(limit)
        conn = self._connect()
        try:
            rows = conn.execute(sql, params).fetchall()
            return [self._from_row(row) for row in rows]
        finally:
            conn.close()

    def check_hook_rotation(self, platform: str, hook: str, ignore_post_id: str | None = None) -> dict[str, Any]:
        conn = self._connect()
        try:
            return self._hook_rotation(conn, platform, hook, ignore_post_id)
        finally:
            conn.close()

    def compute_next_slot(self, platform: str, now: datetime | str | None = None) -> dict[str, Any]:
        if now is None:
            current = utc_now()
        elif isinstance(now, str):
            current = parse_iso(now)
        else:
            current = now.replace(tzinfo=timezone.utc) if now.tzinfo is None else now.astimezone(timezone.utc)
        conn = self._connect()
        try:
            return self._next_slot(conn, platform, current)
        finally:
            conn.close()

    def preview_schedule(
        self,
        platform: str,
        hook: str,
        *,
        scheduled_for: str | None = None,
        ignore_post_id: str | None = None,
    ) -> dict[str, Any]:
        """Check hook rotation and either validate a chosen time or suggest the next free slot."""
        now = utc_now()
        conn = self._connect()
        try:
            rotation = self._hook_rotation(conn, platform, hook, ignore_post_id)
            blockers: list[dict[str, Any]] = []
            if not rotation["ok"]:
                blockers.append({"code": "hook_repeat", "message": rotation["message"]})
            if scheduled_for:
                when = parse_iso(scheduled_for, field="scheduled_for")
                slot = self._validate_explicit_slot(conn, platform, when, now, ignore_post_id)
                blockers.extend(slot["blockers"])
                result = {"mode": "explicit", "scheduled_for": to_iso(when), "slot": slot}
            else:
                next_slot = self._next_slot(conn, platform, now, ignore_post_id)
                result = {"mode": "next_available", "scheduled_for": next_slot["next_available"], "slot": next_slot}
            return {"ok": not blockers, "platform": platform, "hook_rotation": rotation, "blockers": blockers, **result}
        finally:
            conn.close()

    def audit(self) -> dict[str, Any]:
        """Check the stored queue for hook repeats and spacing violations."""
        posts = list(reversed(self.list_posts(limit=1000)))  # oldest first
        active = [p for p in posts if p["status"] != "cancelled"]
        issues: list[dict[str, Any]] = []
        minimum, _ = cooldown_range()
        global_gap = global_min_gap_minutes()

        last_by_platform: dict[str, dict[str, Any]] = {}
        for post in active:
            previous = last_by_platform.get(post["platform"])
            if previous is not None:
                gap = (parse_iso(post["scheduled_for"]) - parse_iso(previous["scheduled_for"])).total_seconds() / 60
                if normalize_hook(post["hook_used"]) == normalize_hook(previous["hook_used"]):
                    issues.append(
                        {
                            "type": "hook_repeat",
                            "post_id": post["post_id"],
                            "previous_post_id": previous["post_id"],
                            "message": f"{post['platform']}: post {post['post_id']} reuses the opening hook from {previous['post_id']}.",
                        }
                    )
                if gap < minimum:
                    issues.append(
                        {
                            "type": "cooldown",
                            "post_id": post["post_id"],
                            "previous_post_id": previous["post_id"],
                            "message": f"{post['platform']}: gap from {previous['post_id']} to {post['post_id']} is {gap:.1f} min; minimum is {minimum} min.",
                        }
                    )
            last_by_platform[post["platform"]] = post

        for previous, current in zip(active, active[1:]):
            gap = (parse_iso(current["scheduled_for"]) - parse_iso(previous["scheduled_for"])).total_seconds() / 60
            if global_gap > 0 and gap < global_gap:
                issues.append(
                    {
                        "type": "global_cooldown",
                        "post_id": current["post_id"],
                        "previous_post_id": previous["post_id"],
                        "message": (
                            f"Global gap from {previous['post_id']} ({previous['platform']}) to {current['post_id']} "
                            f"({current['platform']}) is {gap:.1f} min; minimum is {global_gap} min."
                        ),
                    }
                )

        return {
            "ok": not issues,
            "checked_posts": len(active),
            "cooldown_min_minutes": minimum,
            "global_min_gap_minutes": global_gap,
            "issues": issues,
        }

    # --------------------------------------------------------------- writes
    def schedule(
        self,
        *,
        platform: str,
        hook_used: str,
        video_angle: str,
        scheduled_for: str | None = None,
        post_id: str | None = None,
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
        platform = (platform or "").strip().lower()
        hook_used = (hook_used or "").strip()
        video_angle = (video_angle or "").strip()
        if not platform:
            raise QueueError("invalid_input", "platform is required.")
        if not hook_used:
            raise QueueError("invalid_input", "hook_used is required. A post without a hook is a post without a job.")
        if not video_angle:
            raise QueueError("invalid_input", "video_angle is required (for example: before_after, contrarian, demo).")

        if post_id:
            post_id = post_id.strip()
            if not POST_ID_RE.match(post_id):
                raise QueueError("invalid_input", "post_id must be 2-64 characters: letters, numbers, dot, dash, underscore.")
        else:
            prefix = {"instagram": "ig", "youtube_shorts": "yt"}.get(platform) or re.sub(r"[^a-z0-9]", "", platform)[:3] or "post"
            post_id = f"{prefix}-{uuid.uuid4().hex[:8]}"

        graduation = (trial_graduation or "").strip().upper()
        if graduation and graduation not in {"MANUAL", "SS_PERFORMANCE"}:
            raise QueueError("invalid_input", "trial_graduation must be MANUAL, SS_PERFORMANCE, or blank.")

        metadata = metadata or {}
        thread = [str(item) for item in (thread or [])]
        hashtags = _clean_str_list(hashtags)
        keywords = _clean_str_list(keywords)
        try:
            metadata_json = json.dumps(metadata, ensure_ascii=False)
            thread_json = json.dumps(thread, ensure_ascii=False)
        except (TypeError, ValueError) as exc:
            raise QueueError("invalid_input", f"metadata and thread must be JSON serializable: {exc}") from exc

        now = utc_now()
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            if self._fetch(conn, post_id) is not None:
                raise QueueError("duplicate_id", f"Post id {post_id!r} already exists.", {"post_id": post_id})

            rotation = self._hook_rotation(conn, platform, hook_used)
            if not rotation["ok"]:
                raise QueueError("hook_repeat", rotation["message"], rotation)

            if scheduled_for:
                when = parse_iso(scheduled_for, field="scheduled_for")
                slot = self._validate_explicit_slot(conn, platform, when, now)
                if not slot["ok"]:
                    first = slot["blockers"][0]
                    raise QueueError(first["code"], first["message"], slot)
                same, _ = self._anchor_rows(conn, platform)
                cooldown_minutes = (
                    max(0, int((when - parse_iso(same["scheduled_for"])).total_seconds() // 60)) if same is not None else 0
                )
            else:
                next_slot = self._next_slot(conn, platform, now)
                when = parse_iso(next_slot["next_available"])
                cooldown_minutes = int(next_slot["random_gap_minutes"])

            when_iso = to_iso(when)
            timestamp = to_iso(now)
            conn.execute(
                """
                INSERT INTO posts (
                    post_id, platform, hook_used, video_angle, status, scheduled_for, title, caption,
                    hashtags, cta, media_url, keywords, trial_graduation, trial_mode, trial_fallback,
                    thread, metadata, cooldown_minutes, remote_id, error, created_at, updated_at,
                    published_at, metrics
                ) VALUES (?, ?, ?, ?, 'queued', ?, ?, ?, ?, ?, ?, ?, ?, '', ?, ?, ?, ?, '', '', ?, ?, '', ?)
                """,
                (
                    post_id,
                    platform,
                    hook_used,
                    video_angle,
                    when_iso,
                    title or "",
                    caption or "",
                    json.dumps(hashtags, ensure_ascii=False),
                    cta or "",
                    media_url or "",
                    json.dumps(keywords, ensure_ascii=False),
                    graduation,
                    int(bool(trial_fallback)),
                    thread_json,
                    metadata_json,
                    cooldown_minutes,
                    timestamp,
                    timestamp,
                    json.dumps(DEFAULT_METRICS),
                ),
            )
            conn.execute("COMMIT")
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

        self.export_queue_json()
        return self.get_post(post_id)

    def set_status(
        self,
        post_id: str,
        status: str,
        *,
        remote_id: str | None = None,
        error: str | None = None,
        trial_mode: str | None = None,
        published_at: str | None = None,
    ) -> dict[str, Any]:
        status = (status or "").strip().lower()
        if status not in STATUSES:
            raise QueueError("invalid_input", f"status must be one of: {', '.join(STATUSES)}.")
        now = to_iso(utc_now())
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = self._fetch(conn, post_id)
            if row is None:
                raise QueueError("not_found", f"No queue post with id {post_id!r}.", {"post_id": post_id})
            if row["status"] == "cancelled" and status not in {"queued", "cancelled"}:
                raise QueueError("invalid_transition", f"Post {post_id} is cancelled. Re-queue it before publishing.")

            sets = ["status = ?", "updated_at = ?"]
            params: list[Any] = [status, now]
            if remote_id is not None:
                sets.append("remote_id = ?")
                params.append(str(remote_id))
            if error is not None:
                sets.append("error = ?")
                params.append(str(error)[:2000])
            if trial_mode is not None:
                sets.append("trial_mode = ?")
                params.append(str(trial_mode))
            if published_at is not None:
                sets.append("published_at = ?")
                params.append(str(published_at))
            elif status == "published":
                sets.append("published_at = ?")
                params.append(now)
            if status == "published":
                sets.append("error = ''")
            elif status == "queued" and error is None:
                sets.append("error = ''")
            params.append(post_id)
            conn.execute(f"UPDATE posts SET {', '.join(sets)} WHERE post_id = ?", params)
            conn.execute("COMMIT")
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()
        self.export_queue_json()
        return self.get_post(post_id)

    def claim_next_due(
        self,
        *,
        now: datetime | None = None,
        platforms: tuple[str, ...] | None = None,
        platform: str | None = None,
    ) -> dict[str, Any] | None:
        """Atomically move the earliest due queued post to 'publishing' and return it."""
        current = to_iso(now or utc_now())
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            sql = "SELECT post_id FROM posts WHERE status = 'queued' AND scheduled_for <= ?"
            params: list[Any] = [current]
            if platform:
                sql += " AND platform = ?"
                params.append(platform)
            elif platforms:
                placeholders = ",".join("?" for _ in platforms)
                sql += f" AND platform IN ({placeholders})"
                params.extend(platforms)
            sql += " ORDER BY scheduled_for ASC, created_at ASC LIMIT 1"
            row = conn.execute(sql, params).fetchone()
            if row is None:
                conn.execute("COMMIT")
                return None
            stamp = to_iso(utc_now())
            conn.execute(
                "UPDATE posts SET status = 'publishing', updated_at = ?, error = '' WHERE post_id = ?",
                (stamp, row["post_id"]),
            )
            claimed = self._fetch(conn, row["post_id"])
            conn.execute("COMMIT")
            post = self._from_row(claimed) if claimed is not None else None
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()
        if post is not None:
            self.export_queue_json()
        return post

    def record_metrics(self, post_id: str, metrics: dict[str, Any]) -> dict[str, Any]:
        """Merge validated metrics into a post and return the updated post."""
        if not isinstance(metrics, dict) or not metrics:
            raise QueueError("invalid_metrics", "Provide at least one metric.")
        cleaned: dict[str, Any] = {}
        for key, value in metrics.items():
            if key not in ALL_METRICS:
                raise QueueError(
                    "invalid_metrics",
                    f"Unknown metric {key!r}. Allowed: {', '.join(sorted(ALL_METRICS))}.",
                )
            if value is None:
                continue
            if isinstance(value, bool):
                raise QueueError("invalid_metrics", f"{key} must be a number, not a boolean.")
            try:
                number = float(value)
            except (TypeError, ValueError) as exc:
                raise QueueError("invalid_metrics", f"{key} must be a number.") from exc
            if number < 0:
                raise QueueError("invalid_metrics", f"{key} cannot be negative.")
            if key in INT_METRICS:
                if number != int(number):
                    raise QueueError("invalid_metrics", f"{key} must be a whole number.")
                cleaned[key] = int(number)
            elif key in RATE_METRICS:
                if number > 1:
                    raise QueueError("invalid_metrics", f"{key} must be a fraction from 0 to 1 (for example 0.35 for 35%).")
                cleaned[key] = round(number, 6)
            else:
                cleaned[key] = round(number, 4)

        if not cleaned:
            raise QueueError("invalid_metrics", "No metric values were provided.")

        now = to_iso(utc_now())
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = self._fetch(conn, post_id)
            if row is None:
                raise QueueError("not_found", f"No queue post with id {post_id!r}.", {"post_id": post_id})
            current = {**DEFAULT_METRICS, **_json_load(row["metrics"], {})}
            current.update(cleaned)
            conn.execute(
                "UPDATE posts SET metrics = ?, updated_at = ? WHERE post_id = ?",
                (json.dumps(current, ensure_ascii=False), now, post_id),
            )
            conn.execute("COMMIT")
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()
        self.export_queue_json()
        return self.get_post(post_id)

    # --------------------------------------------------------------- export
    def export_queue_json(self) -> Path:
        """Rewrite queue.json from SQLite atomically."""
        conn = self._connect()
        try:
            rows = conn.execute("SELECT * FROM posts ORDER BY scheduled_for ASC, created_at ASC").fetchall()
            posts = [self._from_row(row) for row in rows]
        finally:
            conn.close()
        try:
            queue_db_label = str(self.db_path.resolve().relative_to(ROOT))
        except ValueError:
            queue_db_label = str(self.db_path)
        payload = {
            "schema_version": 1,
            "updated_at": to_iso(utc_now()),
            "queue_db": queue_db_label,
            "posts": posts,
        }
        self.json_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.json_path.with_name(self.json_path.name + ".tmp")
        tmp_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp_path, self.json_path)
        return self.json_path
