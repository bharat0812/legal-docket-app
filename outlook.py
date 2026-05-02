"""Microsoft Graph calendar integration.

Supports:
  - Device-code sign-in (personal outlook.com OR M365 work accounts)
  - Fetching events from /me/calendarView
  - Token caching so the user only signs in once
  - Demo seed events (no Outlook account required for testing)
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# MSAL + requests are optional until the user actually clicks Connect
# ---------------------------------------------------------------------------
try:
    import msal
    import requests as _requests
    _MSAL_AVAILABLE = True
except ImportError:
    _MSAL_AVAILABLE = False

# Graph endpoint
_GRAPH_BASE = "https://graph.microsoft.com/v1.0"

# Works for both personal (outlook.com) and work/school (M365) accounts
_AUTHORITY = "https://login.microsoftonline.com/common"

_SCOPES = ["Calendars.Read", "User.Read"]


# ---------------------------------------------------------------------------
# Token cache helpers
# ---------------------------------------------------------------------------

def _token_cache(cache_path: str) -> "msal.SerializableTokenCache":
    cache = msal.SerializableTokenCache()
    p = Path(cache_path)
    if p.exists():
        cache.deserialize(p.read_text(encoding="utf-8"))
    return cache


def _save_cache(cache: "msal.SerializableTokenCache", cache_path: str) -> None:
    if cache.has_state_changed:
        Path(cache_path).parent.mkdir(parents=True, exist_ok=True)
        Path(cache_path).write_text(cache.serialize(), encoding="utf-8")


def _make_app(client_id: str, cache_path: str) -> "msal.PublicClientApplication":
    cache = _token_cache(cache_path)
    return msal.PublicClientApplication(
        client_id=client_id,
        authority=_AUTHORITY,
        token_cache=cache,
    )


# ---------------------------------------------------------------------------
# Sign-in (device code flow)
# ---------------------------------------------------------------------------

def start_device_flow(client_id: str, cache_path: str) -> dict:
    """Start a device-code flow and return the flow dict (contains user_code, verification_uri).

    The caller is responsible for showing user_code + verification_uri to the user,
    then calling finish_device_flow() to complete sign-in.
    """
    if not _MSAL_AVAILABLE:
        raise RuntimeError("msal package is not installed.")
    app = _make_app(client_id, cache_path)
    flow = app.initiate_device_flow(scopes=_SCOPES)
    if "user_code" not in flow:
        raise RuntimeError(f"Device flow failed: {flow.get('error_description', flow)}")
    return flow


def finish_device_flow(
    client_id: str,
    cache_path: str,
    flow: dict,
) -> dict:
    """Block until the user completes sign-in; return the token result dict."""
    app = _make_app(client_id, cache_path)
    result = app.acquire_token_by_device_flow(flow)
    if "access_token" not in result:
        raise RuntimeError(
            f"Sign-in failed: {result.get('error_description', result.get('error', result))}"
        )
    _save_cache(app.token_cache, cache_path)
    return result


def get_token_silent(client_id: str, cache_path: str) -> str | None:
    """Return a valid access token from cache, or None if not signed in / expired."""
    if not _MSAL_AVAILABLE:
        return None
    app = _make_app(client_id, cache_path)
    accounts = app.get_accounts()
    if not accounts:
        return None
    result = app.acquire_token_silent(scopes=_SCOPES, account=accounts[0])
    if result and "access_token" in result:
        _save_cache(app.token_cache, cache_path)
        return result["access_token"]
    return None


def sign_out(cache_path: str) -> None:
    """Delete the cached token file."""
    p = Path(cache_path)
    if p.exists():
        p.unlink()


def is_signed_in(client_id: str, cache_path: str) -> bool:
    return get_token_silent(client_id, cache_path) is not None


# ---------------------------------------------------------------------------
# Graph event fetcher
# ---------------------------------------------------------------------------

def _iso(dt: date | datetime) -> str:
    if isinstance(dt, datetime):
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    return f"{dt.isoformat()}T00:00:00"


def fetch_events(
    client_id: str,
    cache_path: str,
    start: date,
    end: date,
) -> list[dict]:
    """Fetch calendar events from Graph /me/calendarView and return normalised dicts.

    Each dict contains:
        id, subject, body, start_dt (datetime), end_dt (datetime),
        duration_hours (float, rounded to 0.1), attendees (list[str]),
        online_meeting_url (str|None), location (str), meeting_type (str)
    """
    token = get_token_silent(client_id, cache_path)
    if token is None:
        raise RuntimeError("Not signed in to Outlook.")

    # end date is exclusive in Graph; add 1 day so we get the full end date
    end_plus = end + timedelta(days=1)
    url = (
        f"{_GRAPH_BASE}/me/calendarView"
        f"?startDateTime={_iso(start)}&endDateTime={_iso(end_plus)}"
        f"&$select=id,subject,bodyPreview,body,start,end,attendees,"
        f"onlineMeeting,location,isAllDay"
        f"&$top=100&$orderby=start/dateTime"
    )
    headers = {"Authorization": f"Bearer {token}", "Prefer": 'outlook.timezone="UTC"'}
    resp = _requests.get(url, headers=headers, timeout=15)
    resp.raise_for_status()
    raw_events: list[dict[str, Any]] = resp.json().get("value", [])

    return [_normalise_event(e) for e in raw_events if not e.get("isAllDay")]


def _normalise_event(raw: dict) -> dict:
    start_str = raw.get("start", {}).get("dateTime", "")
    end_str = raw.get("end", {}).get("dateTime", "")
    start_dt = _parse_dt(start_str)
    end_dt = _parse_dt(end_str)
    duration_hours = round(max((end_dt - start_dt).total_seconds() / 3600, 0.1), 1)

    attendees = [
        a.get("emailAddress", {}).get("name", "")
        for a in raw.get("attendees", [])
        if a.get("emailAddress", {}).get("name")
    ]

    body = raw.get("body", {}).get("content", "") or raw.get("bodyPreview", "")
    body = re.sub(r"<[^>]+>", " ", body)  # strip HTML tags
    body = re.sub(r"\s+", " ", body).strip()

    online_url = (raw.get("onlineMeeting") or {}).get("joinUrl")
    location = (raw.get("location") or {}).get("displayName", "")

    meeting_type = _detect_meeting_type(raw.get("subject", ""), online_url, location)

    return {
        "id": raw.get("id", ""),
        "subject": raw.get("subject", "(No subject)"),
        "body": body[:600],
        "start_dt": start_dt,
        "end_dt": end_dt,
        "duration_hours": duration_hours,
        "attendees": attendees,
        "online_meeting_url": online_url,
        "location": location,
        "meeting_type": meeting_type,
    }


def _parse_dt(s: str) -> datetime:
    try:
        return datetime.fromisoformat(s.rstrip("Z")).replace(tzinfo=timezone.utc)
    except (ValueError, AttributeError):
        return datetime.now(timezone.utc)


def _detect_meeting_type(subject: str, online_url: str | None, location: str) -> str:
    if online_url:
        return "virtual"
    low = subject.lower()
    if any(w in low for w in ["call", "phone", "telephone", "tc ", "t/c"]):
        return "telephone"
    loc_low = (location or "").lower()
    if any(w in loc_low for w in ["teams", "zoom", "webex", "meet", "virtual", "online"]):
        return "virtual"
    return "in_person"


# ---------------------------------------------------------------------------
# Demo seed events (no Outlook account required)
# ---------------------------------------------------------------------------

def load_seed_events() -> list[dict]:
    """Return 6 realistic fake meetings for UI testing."""
    today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)

    def _event(
        day_offset: int,
        hour: int,
        duration_h: float,
        subject: str,
        attendees: list[str],
        body: str,
        online_url: str | None = None,
        location: str = "",
    ) -> dict:
        start_dt = today + timedelta(days=day_offset, hours=hour)
        end_dt = start_dt + timedelta(hours=duration_h)
        return {
            "id": f"seed_{day_offset}_{hour}",
            "subject": subject,
            "body": body,
            "start_dt": start_dt,
            "end_dt": end_dt,
            "duration_hours": duration_h,
            "attendees": attendees,
            "online_meeting_url": online_url,
            "location": location,
            "meeting_type": _detect_meeting_type(subject, online_url, location),
        }

    return [
        _event(
            0, 9, 1.5,
            "Introductory call re Series B term sheet",
            ["JL — Acme Corporation", "SF — Acme Corporation"],
            "Discuss draft term sheet; review liquidation preference and anti-dilution provisions.",
            online_url=None,
        ),
        _event(
            0, 14, 0.5,
            "T/C with opposing counsel re APA closing date",
            ["Max Spearn (Miller Thomson)"],
            "Scheduling call to confirm proposed closing date and outstanding conditions.",
        ),
        _event(
            -1, 10, 2.0,
            "Virtual review — Series B financing documents",
            ["JL — Acme Corporation", "Client CFO"],
            "Review and mark up draft subscription agreement and investor rights agreement.",
            online_url="https://teams.microsoft.com/l/meetup-join/demo",
        ),
        _event(
            -1, 15, 0.3,
            "Emails re due diligence checklist",
            ["NewCo Holdings team"],
            "Follow-up emails regarding outstanding due diligence items for asset purchase.",
        ),
        _event(
            -2, 11, 1.0,
            "Board meeting — fiduciary duty briefing",
            ["Board of Directors, XYZ Industries"],
            "Presentation on director fiduciary duties in anticipated change-of-control transaction.",
            location="XYZ Industries HQ, 100 King St W",
        ),
        _event(
            -2, 16, 0.8,
            "Phone call — retainer and billing update",
            ["Ahmad Adam"],
            "Client update call covering retainer balance, outstanding invoices, and upcoming work.",
        ),
    ]
