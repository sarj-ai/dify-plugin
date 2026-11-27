"""Validate the public call-read schemas before any request is made."""

from datetime import datetime
from typing import Any
from uuid import UUID

READ_TOOLS = frozenset({"listCalls", "getCall", "getCallTranscript", "getCallAnalysis"})
CALL_STATUSES = (
    "queued",
    "in_progress",
    "transferring",
    "transferred",
    "completed",
    "timeout",
    "user_rejected",
    "max_duration_reached",
    "failed",
    "ringing",
    "voicemail",
    "dialing",
    "cancelled",
    "expired",
    "scheduled",
)
LIST_FIELDS = frozenset(
    {
        "scenario_id",
        "status",
        "created_from",
        "created_to",
        "limit",
        "cursor",
        "organization_id",
    }
)


class SarjError(Exception):
    """An intentionally safe message containing no remote response or credential."""


def api_key(value: Any) -> str:
    if (
        not isinstance(value, str)
        or not value
        or len(value) > 8192
        or any(ord(char) < 33 or ord(char) > 126 for char in value)
        or value.lower().startswith("bearer")
    ):
        raise SarjError("Enter the raw Sarj API key without a Bearer prefix or whitespace.")
    return value


def _uuid(value: Any, field: str) -> str:
    if not isinstance(value, str) or len(value) != 36:
        raise SarjError(f"{field} must be a UUID.")
    try:
        parsed = str(UUID(value))
    except (ValueError, AttributeError):
        raise SarjError(f"{field} must be a UUID.") from None
    if parsed != value.lower():
        raise SarjError(f"{field} must be a UUID.")
    return parsed


def _date(value: Any, field: str) -> tuple[str, datetime]:
    if not isinstance(value, str) or len(value) > 64 or "T" not in value:
        raise SarjError(f"{field} must be an ISO 8601 datetime with a timezone.")
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError
    except ValueError:
        raise SarjError(f"{field} must be an ISO 8601 datetime with a timezone.") from None
    return value, parsed


def validate_inputs(tool: str, parameters: dict[str, Any]) -> dict[str, Any]:
    if tool not in READ_TOOLS:
        raise SarjError("This plugin supports only its four documented call-read tools.")
    if not isinstance(parameters, dict):
        raise SarjError("Tool parameters must be an object.")
    allowed = LIST_FIELDS if tool == "listCalls" else frozenset({"call_id"})
    if set(parameters) - allowed:
        raise SarjError("Unsupported tool parameter.")
    if tool != "listCalls":
        return {"call_id": _uuid(parameters.get("call_id"), "call_id")}

    result: dict[str, Any] = {}
    for field in ("scenario_id", "organization_id"):
        if parameters.get(field) not in (None, ""):
            result[field] = _uuid(parameters[field], field)
    status = parameters.get("status")
    if status not in (None, ""):
        if not isinstance(status, str) or status not in CALL_STATUSES:
            raise SarjError("status must be one of the documented call statuses.")
        result["status"] = status
    dates = {}
    for field in ("created_from", "created_to"):
        if parameters.get(field) not in (None, ""):
            result[field], dates[field] = _date(parameters[field], field)
    if dates.get("created_from") and dates.get("created_to"):
        if dates["created_from"] >= dates["created_to"]:
            raise SarjError("created_from must be earlier than created_to.")
    limit = parameters.get("limit", 20)
    if type(limit) is not int or not 1 <= limit <= 100:
        raise SarjError("limit must be an integer between 1 and 100.")
    result["limit"] = limit
    cursor = parameters.get("cursor")
    if cursor not in (None, ""):
        if (
            not isinstance(cursor, str)
            or len(cursor) > 128
            or any(ord(char) < 32 or ord(char) == 127 for char in cursor)
        ):
            raise SarjError("cursor must be a string of at most 128 characters without controls.")
        result["cursor"] = cursor
    return result
