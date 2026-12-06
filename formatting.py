from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


FIELD_LABELS = {
    "username": "Username",
    "country": "Country",
    "mu": "Military unit",
    "military_rank": "Military rank",
    "level": "Level",
    "prestige_level": "Prestige level",
    "estimated_wealth": "Estimated wealth",
    "damages_count": "Damage count",
    "user_wealth_rank": "Wealth rank",
    "user_damages_rank": "Damage rank",
    "is_active": "Active status",
}


def getv(obj: Any, *path: str, default: Any = None) -> Any:
    cur = obj
    for key in path:
        if cur is None:
            return default
        if isinstance(cur, dict):
            cur = cur.get(key)
        else:
            cur = getattr(cur, key, None)
    return default if cur is None else cur


def model_dict(obj: Any) -> dict[str, Any]:
    if hasattr(obj, "model_dump"):
        return obj.model_dump(mode="json", by_alias=True, exclude_none=True)
    if isinstance(obj, dict):
        return obj
    if hasattr(obj, "__dict__"):
        return dict(obj.__dict__)
    return {"value": str(obj)}


def player_observation(player: Any) -> dict[str, Any]:
    """Stable, intentionally small fields used for change monitoring."""
    fields = {
        "username": getv(player, "username"),
        "country": getv(player, "country"),
        "mu": getv(player, "mu"),
        "military_rank": getv(player, "military_rank"),
        "level": getv(player, "leveling", "level"),
        "prestige_level": getv(player, "leveling", "prestige_level"),
        "estimated_wealth": getv(player, "stats", "estimated_wealth"),
        "damages_count": getv(player, "stats", "damages_count"),
        "user_wealth_rank": getv(player, "rankings", "user_wealth", "rank"),
        "user_damages_rank": getv(player, "rankings", "user_damages", "rank"),
        "is_active": getv(player, "is_active"),
    }
    return {key: value for key, value in fields.items() if value is not None}


def number(value: Any) -> str:
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, (int, float)):
        return f"{value:,.2f}" if isinstance(value, float) else f"{value:,}"
    return str(value)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
