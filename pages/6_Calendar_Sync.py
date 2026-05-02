"""Calendar Sync — import Outlook meetings as time entries."""

from __future__ import annotations

import json
from datetime import date, datetime, timezone

import streamlit as st

import db
import outlook
from ai import polish_from_meeting
from ui_common import page_chrome


db.init_db()
page_chrome("Calendar Sync", "calendar_sync")

settings = db.get_settings()
matters = db.list_matters(active_only=True)

ss = st.session_state
ss.setdefault("cal_events", [])
ss.setdefault("cal_polished", {})  # event_id -> polished text
ss.setdefault("cal_errors", {})    # event_id -> error message
ss.setdefault("cal_device_flow", None)


# ---------------------------------------------------------------------------
# Source selector
# ---------------------------------------------------------------------------
source = st.radio(
    "Event source",
    ["Demo seed meetings", "Outlook (Microsoft 365 / personal)"],
    horizontal=True,
    help="Use 'Demo seed meetings' to test the workflow without signing in.",
)

st.divider()

# ---------------------------------------------------------------------------
# Outlook connect / status
# ---------------------------------------------------------------------------
if source == "Outlook (Microsoft 365 / personal)":
    client_id = settings.ms_client_id.strip()
    cache_path = settings.ms_token_cache_path or "./data/ms_token_cache.json"

    if not client_id:
        st.warning(
            "No Azure Client ID configured. "
            "Go to **Settings → Outlook calendar** and paste your app's Client ID. "
            "See README for the ~3-minute registration steps."
        )
        st.stop()

    signed_in = outlook.is_signed_in(client_id, cache_path)

    if signed_in:
        st.success("Connected to Outlook.")
        if st.button("Sign out", type="secondary"):
            outlook.sign_out(cache_path)
            st.rerun()
    else:
        st.info("Not connected. Click **Connect Outlook** to sign in via Microsoft.")
        if st.button("Connect Outlook", type="primary"):
            try:
                flow = outlook.start_device_flow(client_id, cache_path)
                ss["cal_device_flow"] = flow
                st.rerun()
            except Exception as exc:
                st.error(f"Could not start device flow: {exc}")

        if ss["cal_device_flow"]:
            flow = ss["cal_device_flow"]
            st.markdown(
                f"**1.** Go to **[{flow['verification_uri']}]({flow['verification_uri']})**  \n"
                f"**2.** Enter code: `{flow['user_code']}`  \n"
                f"**3.** Sign in with your Microsoft account (personal or work).  \n"
                f"**4.** Then click **Finish sign-in** below."
            )
            if st.button("Finish sign-in"):
                try:
                    with st.spinner("Waiting for Microsoft…"):
                        outlook.finish_device_flow(client_id, cache_path, flow)
                    ss["cal_device_flow"] = None
                    st.success("Signed in successfully!")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Sign-in failed: {exc}")
        st.stop()

# ---------------------------------------------------------------------------
# Date range + fetch
# ---------------------------------------------------------------------------
st.subheader("Fetch meetings")

dc1, dc2, dc3 = st.columns([1, 1, 1])
today = date.today()
fetch_start = dc1.date_input("From", value=today)
fetch_end = dc2.date_input("To", value=today)

if dc3.button("Fetch meetings", type="primary", use_container_width=True):
    if fetch_start > fetch_end:
        st.error("Start date is after end date.")
    else:
        try:
            if source == "Demo seed meetings":
                raw = outlook.load_seed_events()
                events = [
                    e for e in raw
                    if fetch_start <= e["start_dt"].date() <= fetch_end
                ]
            else:
                client_id = settings.ms_client_id.strip()
                cache_path = settings.ms_token_cache_path or "./data/ms_token_cache.json"
                with st.spinner("Fetching from Outlook…"):
                    events = outlook.fetch_events(client_id, cache_path, fetch_start, fetch_end)
            ss["cal_events"] = events
            ss["cal_polished"] = {}
            ss["cal_errors"] = {}
            st.rerun()
        except Exception as exc:
            st.error(f"Fetch failed: {exc}")

# ---------------------------------------------------------------------------
# Matter auto-match helper
# ---------------------------------------------------------------------------

def _match_matter(event: dict, matters: list) -> int | None:
    """Return the best-matching matter id, or None."""
    if not matters:
        return None
    subject_low = event["subject"].lower()
    body_low = event["body"].lower()
    attendee_text = " ".join(event["attendees"]).lower()

    best_id: int | None = None
    best_score = 0

    for m in matters:
        score = 0
        # keywords defined on the matter
        for kw in (m.calendar_keywords or "").split(","):
            kw = kw.strip().lower()
            if kw and kw in subject_low:
                score += 3
            if kw and kw in body_low:
                score += 1
            if kw and kw in attendee_text:
                score += 1
        # client name in subject
        if m.client_name.lower() in subject_low:
            score += 4
        # matter name in subject
        if m.matter_name.lower() in subject_low:
            score += 3
        if score > best_score:
            best_score = score
            best_id = m.id

    return best_id if best_score > 0 else None


# ---------------------------------------------------------------------------
# Event cards
# ---------------------------------------------------------------------------
events: list = ss.get("cal_events", [])

if not events:
    st.info("No meetings loaded yet. Pick a date range and click **Fetch meetings**.")
    st.stop()

matter_options = {m.id: f"{m.client_name} / {m.matter_name}" for m in matters}
matter_ids = list(matter_options.keys())

type_labels = {
    "telephone": "📞 Telephone",
    "virtual": "💻 Virtual",
    "in_person": "🏢 In-person",
    "none": "—",
}

st.markdown(f"**{len(events)} meeting{'s' if len(events)!=1 else ''} found**")
st.divider()

for ev in events:
    event_id = ev["id"]
    already_imported = db.calendar_event_exists(event_id) and not event_id.startswith("seed_")
    start_dt: datetime = ev["start_dt"]

    with st.container(border=True):
        # Header row
        hc1, hc2, hc3 = st.columns([4, 1.5, 1.5])
        hc1.markdown(f"**{ev['subject']}**")
        hc2.markdown(type_labels.get(ev["meeting_type"], "—"))
        hc3.markdown(start_dt.strftime("%b %d, %Y %H:%M"))

        # Editable matter + duration
        sc1, sc2 = st.columns([3, 1])
        auto_match_id = _match_matter(ev, matters)
        default_idx = (
            matter_ids.index(auto_match_id)
            if auto_match_id and auto_match_id in matter_ids
            else 0
        )
        chosen_matter_id = sc1.selectbox(
            "Matter",
            options=matter_ids if matter_ids else [None],
            index=default_idx,
            format_func=lambda mid: matter_options.get(mid, "— select —"),
            key=f"matter_{event_id}",
            label_visibility="collapsed",
        )
        duration = sc2.number_input(
            "hrs",
            min_value=0.1,
            max_value=24.0,
            value=float(ev["duration_hours"]),
            step=0.1,
            format="%.1f",
            key=f"dur_{event_id}",
            label_visibility="collapsed",
        )

        # Attendees
        if ev["attendees"]:
            st.caption("Attendees: " + ", ".join(ev["attendees"]))

        # Transparency: what the LLM will receive
        matter_label = matter_options.get(chosen_matter_id, "Unknown") if chosen_matter_id else "Unknown"
        with st.expander("What gets sent to the LLM"):
            payload_lines = [
                f"**Matter:** {matter_label}",
                f"**Meeting type:** {ev['meeting_type']}",
                f"**Subject:** {ev['subject']}",
                f"**Attendees:** {', '.join(ev['attendees']) or '(none)'}",
            ]
            if ev["body"]:
                payload_lines.append(f"**Body preview:** {ev['body'][:200]}…")
            for line in payload_lines:
                st.markdown(line)

        # Extra notes
        extra = st.text_input(
            "Additional notes (optional)",
            placeholder="Add context not in the calendar event…",
            key=f"notes_{event_id}",
        )

        # Polish / narrative
        polish_col, import_col, _ = st.columns([1, 1, 2])

        if polish_col.button("Polish", key=f"polish_{event_id}", disabled=not matter_ids):
            stg = db.get_settings()
            with st.spinner("Polishing…"):
                polished, err = polish_from_meeting(
                    subject=ev["subject"],
                    body=ev["body"],
                    attendees=ev["attendees"],
                    meeting_type=ev["meeting_type"],
                    duration_hours=duration,
                    matter_label=matter_label,
                    extra_notes=extra,
                    provider=stg.llm_provider,
                    openai_model=stg.llm_model,
                    gemini_model=stg.gemini_model,
                )
            ss["cal_polished"][event_id] = polished
            ss["cal_errors"][event_id] = err
            st.rerun()

        polished_text = ss["cal_polished"].get(event_id, "")
        err_msg = ss["cal_errors"].get(event_id)

        if err_msg:
            st.warning(err_msg)

        final_text = st.text_area(
            "Narrative (edit if needed, then Import)",
            value=polished_text,
            height=80,
            key=f"narr_{event_id}",
            placeholder="Click Polish to generate, or type directly…",
        )

        if already_imported:
            st.caption("✓ Already imported")
        else:
            if import_col.button(
                "Import",
                key=f"import_{event_id}",
                type="primary",
                disabled=not matter_ids or not chosen_matter_id,
            ):
                narrative = final_text.strip() or polished_text or ev["subject"]
                db.create_entry(
                    matter_id=chosen_matter_id,
                    entry_date=start_dt.date(),
                    duration_hours=round(duration, 2),
                    raw_notes=f"[Calendar] {ev['subject']}",
                    polished_draft=polished_text,
                    final_text=narrative,
                    meeting_type=ev["meeting_type"],
                    attendees=json.dumps(ev["attendees"]),
                    calendar_event_id=event_id,
                )
                # Mark as imported in session so the button disables on rerun
                st.success(f"Imported to **{matter_label}**.")
                st.rerun()
