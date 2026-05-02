"""LLM polish layer: rough notes -> formal billable narrative.

Supports OpenAI Chat Completions and Google Gemini (Developer API).
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

CONVENTIONS_PATH = Path(__file__).parent / "conventions.md"


def _load_conventions() -> str:
    try:
        return CONVENTIONS_PATH.read_text(encoding="utf-8")
    except OSError:
        return ""


def _build_user_prompt(
    matter_label: str,
    duration_hours: float,
    raw_notes: str,
) -> str:
    return (
        f"Matter: {matter_label}\n"
        f"Duration: {duration_hours:.2f} hours\n"
        f"Raw notes: {raw_notes.strip()}\n\n"
        "Output the polished narrative only."
    )


def _normalize_output(text: str) -> str:
    return text.strip().strip('"').strip("'")


def _normalize_gemini_model_id(model: str) -> str:
    """Map retired gemini-2.0-* IDs and strip accidental ``models/`` prefix."""
    m = (model or "").strip()
    if not m:
        return "gemini-2.5-flash"
    if m.lower().startswith("models/"):
        m = m[7:]
    low = m.lower()
    if low.startswith("gemini-2.0"):
        return "gemini-2.5-flash"
    return m


def _polish_openai(
    raw_notes: str,
    matter_label: str,
    duration_hours: float,
    model: str,
) -> tuple[str, str | None]:
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        return raw_notes, "OPENAI_API_KEY not set — saved raw notes as-is."

    try:
        from openai import OpenAI
    except ImportError:
        return raw_notes, "openai package not installed."

    try:
        client = OpenAI(api_key=api_key)
        resp = client.chat.completions.create(
            model=model,
            temperature=0.2,
            max_tokens=300,
            messages=[
                {"role": "system", "content": _load_conventions()},
                {
                    "role": "user",
                    "content": _build_user_prompt(
                        matter_label, duration_hours, raw_notes
                    ),
                },
            ],
        )
        text = _normalize_output(resp.choices[0].message.content or "")
        if not text:
            return raw_notes, "LLM returned empty output — kept raw notes."
        return text, None
    except Exception as exc:  # noqa: BLE001
        return raw_notes, f"OpenAI call failed ({exc.__class__.__name__}): {exc}"


def _extract_genai_text(resp) -> tuple[str, str | None]:
    """Extract text from a google-genai response."""
    try:
        t = (resp.text or "").strip()
        if t:
            return _normalize_output(t), None
    except (ValueError, AttributeError):
        pass
    cands = getattr(resp, "candidates", None) or []
    if not cands:
        return "", "Gemini returned no candidates."
    c0 = cands[0]
    fr = getattr(c0, "finish_reason", None)
    parts: list[str] = []
    content = getattr(c0, "content", None)
    if content and getattr(content, "parts", None):
        for p in content.parts:
            if getattr(p, "text", None):
                parts.append(p.text)
    if parts:
        return _normalize_output("".join(parts)), None
    return "", f"Gemini produced no text (finish_reason={fr!r})."


def _polish_gemini(
    raw_notes: str,
    matter_label: str,
    duration_hours: float,
    model: str,
) -> tuple[str, str | None]:
    # Google AI Studio uses GEMINI_API_KEY; some docs use GOOGLE_API_KEY.
    api_key = (
        os.getenv("GEMINI_API_KEY", "").strip()
        or os.getenv("GOOGLE_API_KEY", "").strip()
    )
    if not api_key:
        return (
            raw_notes,
            "GEMINI_API_KEY (or GOOGLE_API_KEY) not set — saved raw notes as-is.",
        )

    try:
        from google import genai
        from google.genai import types
    except ImportError:
        return raw_notes, "google-genai package not installed (pip install google-genai)."

    model = _normalize_gemini_model_id(model)
    try:
        client = genai.Client(api_key=api_key)
        user_content = _build_user_prompt(matter_label, duration_hours, raw_notes)
        resp = client.models.generate_content(
            model=model,
            contents=user_content,
            config=types.GenerateContentConfig(
                system_instruction=_load_conventions(),
                temperature=0.2,
                max_output_tokens=300,
            ),
        )
        text, err = _extract_genai_text(resp)
        if err:
            return raw_notes, err
        if not text:
            return raw_notes, "Gemini returned empty output — kept raw notes."
        return text, None
    except Exception as exc:  # noqa: BLE001
        return raw_notes, f"Gemini call failed ({exc.__class__.__name__}): {exc}"


def polish_from_meeting(
    subject: str,
    body: str,
    attendees: list[str],
    meeting_type: str,
    duration_hours: float,
    matter_label: str,
    *,
    extra_notes: str = "",
    provider: str | None = None,
    openai_model: str | None = None,
    gemini_model: str | None = None,
) -> tuple[str, str | None]:
    """Polish a time-entry narrative from a calendar event.

    Builds a richer prompt than polish_entry: meeting type, attendees, and
    the event subject/body are all passed so the LLM can produce a precise
    legal billing narrative without any hand-typing.

    *extra_notes* allows the lawyer to add supplementary context.
    """
    # Map meeting_type to billing phrase
    type_phrase = {
        "telephone": "Telephone call",
        "virtual": "Conference via video conference",
        "in_person": "Conference",
    }.get(meeting_type, "Conference")

    attendees_str = "; ".join(attendees) if attendees else "(attendees not available)"

    raw_notes = (
        f"[Meeting type: {type_phrase}]\n"
        f"[Attendees: {attendees_str}]\n"
        f"[Subject: {subject}]\n"
    )
    if body:
        raw_notes += f"[Meeting notes/body: {body[:400]}]\n"
    if extra_notes.strip():
        raw_notes += f"[Additional lawyer notes: {extra_notes.strip()}]\n"

    return polish_entry(
        raw_notes=raw_notes,
        matter_label=matter_label,
        duration_hours=duration_hours,
        provider=provider,
        openai_model=openai_model,
        gemini_model=gemini_model,
    )


def polish_entry(
    raw_notes: str,
    matter_label: str,
    duration_hours: float,
    *,
    provider: str | None = None,
    openai_model: str | None = None,
    gemini_model: str | None = None,
) -> tuple[str, str | None]:
    """Convert raw notes into a polished narrative.

    Returns (polished_text, error_message). On any failure we fall back to the
    raw notes themselves so the lawyer is never blocked from saving an entry.

    *provider*: ``"openai"`` or ``"gemini"``. Defaults to ``LLM_PROVIDER`` env
    (``openai``), then OpenAI.

    *openai_model* / *gemini_model*: override model ids; otherwise ``OPENAI_MODEL`` /
    ``GEMINI_MODEL`` env, or built-in defaults.
    """
    raw_notes = (raw_notes or "").strip()
    if not raw_notes:
        return "", "Empty notes."

    prov = (provider or os.getenv("LLM_PROVIDER", "openai") or "openai").strip().lower()
    if prov not in ("openai", "gemini"):
        return raw_notes, f"Unknown LLM_PROVIDER {prov!r} — use openai or gemini."

    if prov == "openai":
        m = openai_model or os.getenv("OPENAI_MODEL", "gpt-4o-mini")
        return _polish_openai(raw_notes, matter_label, duration_hours, m)

    m = gemini_model or os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    return _polish_gemini(raw_notes, matter_label, duration_hours, m)
