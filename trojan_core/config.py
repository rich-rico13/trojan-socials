"""Environment and path configuration.

All secrets stay in the environment or in a local ``.env`` file.
Nothing in this package hardcodes credentials.
"""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

try:
    from dotenv import load_dotenv

    # Real environment variables win over values in .env.
    load_dotenv(ROOT / ".env", override=False)
except ImportError:  # pragma: no cover - dotenv is in requirements.txt
    pass


def env_str(name: str, default: str = "") -> str:
    value = os.getenv(name)
    if value is None or not value.strip():
        return default
    return value.strip()


def env_int(name: str, default: int, *, minimum: int | None = None) -> int:
    raw = env_str(name)
    if not raw:
        value = default
    else:
        try:
            value = int(raw)
        except ValueError as exc:
            raise ValueError(f"{name} must be an integer, got {raw!r}") from exc
    if minimum is not None and value < minimum:
        raise ValueError(f"{name} must be >= {minimum}, got {value}")
    return value


def env_float(name: str, default: float, *, minimum: float | None = None) -> float:
    raw = env_str(name)
    if not raw:
        value = default
    else:
        try:
            value = float(raw)
        except ValueError as exc:
            raise ValueError(f"{name} must be a number, got {raw!r}") from exc
    if minimum is not None and value < minimum:
        raise ValueError(f"{name} must be >= {minimum}, got {value}")
    return value


def env_bool(name: str, default: bool = False) -> bool:
    raw = env_str(name)
    if not raw:
        return default
    return raw.lower() in {"1", "true", "yes", "on"}


def _path_from_env(name: str, default_relative: str) -> Path:
    raw = env_str(name)
    if not raw:
        return ROOT / default_relative
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = ROOT / path
    return path


def queue_db_path() -> Path:
    return _path_from_env("TROJAN_QUEUE_DB", "queue.db")


def queue_json_path() -> Path:
    return _path_from_env("TROJAN_QUEUE_JSON", "queue.json")


def blog_output_dir() -> Path:
    return _path_from_env("BLOG_OUTPUT_DIR", "published/blog")


def cooldown_range() -> tuple[int, int]:
    """Randomized per-platform gap in minutes: (minimum, maximum)."""
    minimum = env_int("TROJAN_COOLDOWN_MIN_MINUTES", 90, minimum=0)
    maximum = env_int("TROJAN_COOLDOWN_MAX_MINUTES", 240, minimum=minimum)
    return minimum, maximum


def global_min_gap_minutes() -> int:
    """Minimum gap between posts on different platforms. Prevents bursts."""
    return env_int("TROJAN_GLOBAL_MIN_GAP_MINUTES", 15, minimum=0)


def ig_min_followers() -> int:
    """Conservative follower floor for Trial Reels. Below it, use a regular Reel."""
    return env_int("IG_TRIAL_MIN_FOLLOWERS", 1000, minimum=0)


def ig_fallback_on_error() -> bool:
    """If Meta refuses a trial container, retry once as a regular Reel."""
    return env_bool("IG_TRIAL_FALLBACK_ON_ERROR", True)
