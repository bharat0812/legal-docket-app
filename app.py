"""Quick Entry — home page of the docket app."""

from __future__ import annotations

from datetime import date

import streamlit as st

import db
from ai import polish_entry
from ui_common import page_chrome


db.init_db()
db.maybe_seed()
page_chrome("Quick Entry", "quick_entry")

st.caption(
    "Jot rough notes, get a polished narrative back, save. "
    "Press **Ctrl/Cmd+Enter** in the notes field to polish."
)

# --- session keys we use ----------------------------------------------------

ss = st.session_state
ss.setdefault("draft_polished", "")
ss.setdefault("draft_raw", "")
ss.setdefault("draft_matter_id", None)
ss.setdefault("draft_duration", 0.1)
ss.setdefault("draft_date", date.today())
ss.setdefault("draft_error", None)
ss.setdefault("show_new_matter_form", False)


# --- matter picker ----------------------------------------------------------

matters = db.list_matters(active_only=True)

if not matters:
    st.info("No matters yet. Add one to get started.")
    ss["show_new_matter_form"] = True

# Quick-pick chips for recent matters.
recent_ids = [mid for mid in db.matter_recency() if mid in {m.id for m in matters}][:5]
recent_matters = [m for m in matters if m.id in recent_ids]
recent_matters.sort(key=lambda m: recent_ids.index(m.id))

if recent_matters:
    st.markdown("**Recent matters**")
    cols = st.columns(min(len(recent_matters), 5))
    for col, m in zip(cols, recent_matters):
        with col:
            label = f"{m.client_name[:18]}\n{m.matter_name[:22]}"
            if st.button(label, key=f"chip_{m.id}", use_container_width=True):
                ss["draft_matter_id"] = m.id

# Full dropdown.
matter_options = {m.id: f"{m.client_name} / {m.matter_name}" for m in matters}
matter_ids = list(matter_options.keys())

if matter_ids:
    default_idx = (
        matter_ids.index(ss["draft_matter_id"])
        if ss["draft_matter_id"] in matter_ids
        else 0
    )
    chosen_id = st.selectbox(
        "Matter",
        options=matter_ids,
        index=default_idx,
        format_func=lambda mid: matter_options[mid],
        key="matter_select",
    )
    ss["draft_matter_id"] = chosen_id

# Inline "add a new matter".
with st.expander(
    "+ Add a new matter", expanded=ss.get("show_new_matter_form", False)
):
    with st.form("new_matter_form", clear_on_submit=True):
        c1, c2 = st.columns(2)
        nm_client = c1.text_input("Client name", placeholder="Acme Corporation")
        nm_matter = c2.text_input("Matter name", placeholder="Series B Financing")
        c3, c4 = st.columns(2)
        nm_number = c3.text_input("Matter number", placeholder="optional")
        nm_rate = c4.number_input("Default rate ($/hr)", min_value=0.0, value=0.0, step=25.0)
        if st.form_submit_button("Create matter"):
            if nm_client.strip() and nm_matter.strip():
                m = db.create_matter(nm_client, nm_matter, nm_number, nm_rate)
                ss["draft_matter_id"] = m.id
                ss["show_new_matter_form"] = False
                st.rerun()
            else:
                st.warning("Client and matter names are required.")

st.divider()


# --- entry fields -----------------------------------------------------------

c1, c2 = st.columns([1, 1])
with c1:
    entry_date = st.date_input("Date", value=ss["draft_date"], key="entry_date_input")
    ss["draft_date"] = entry_date
with c2:
    duration = st.number_input(
        "Duration (hours, in 0.1 increments)",
        min_value=0.1,
        max_value=24.0,
        value=float(ss["draft_duration"]),
        step=0.1,
        format="%.1f",
        key="duration_input",
    )
    ss["draft_duration"] = duration

raw_notes = st.text_area(
    "Rough notes",
    value=ss["draft_raw"],
    placeholder='e.g. "1.5 met w/ client re NDA, redlined sec 4"',
    height=110,
    key="raw_notes_input",
    help="Just the gist. Press Ctrl/Cmd+Enter to polish.",
)
ss["draft_raw"] = raw_notes


# --- actions ----------------------------------------------------------------

bcol1, bcol2, bcol3 = st.columns([1, 1, 2])

polish_clicked = bcol1.button(
    "Polish",
    type="primary",
    use_container_width=True,
    disabled=(not matter_ids) or (not raw_notes.strip()),
)
clear_clicked = bcol2.button("Clear", use_container_width=True)

if clear_clicked:
    for k in (
        "draft_raw",
        "draft_polished",
        "draft_error",
    ):
        ss[k] = "" if k != "draft_error" else None
    ss["draft_duration"] = 0.1
    st.rerun()

if polish_clicked and matter_ids and raw_notes.strip():
    matter = db.get_matter(ss["draft_matter_id"])
    matter_label = (
        f"{matter.client_name} / {matter.matter_name}" if matter else "Unknown"
    )
    stg = db.get_settings()
    with st.spinner("Polishing…"):
        polished, err = polish_entry(
            raw_notes=raw_notes,
            matter_label=matter_label,
            duration_hours=duration,
            provider=stg.llm_provider,
            openai_model=stg.llm_model,
            gemini_model=stg.gemini_model,
        )
    ss["draft_polished"] = polished
    ss["draft_error"] = err

# --- review pane ------------------------------------------------------------

if ss["draft_polished"]:
    st.markdown("##### Polished narrative")
    if ss["draft_error"]:
        st.warning(ss["draft_error"])
    final_text = st.text_area(
        "Edit if needed, then save",
        value=ss["draft_polished"],
        height=120,
        key="final_text_input",
    )

    rcol1, rcol2, rcol3 = st.columns([1, 1, 2])
    save_clicked = rcol1.button("Save entry", type="primary", use_container_width=True)
    discard_clicked = rcol2.button("Discard", use_container_width=True)

    if discard_clicked:
        for k in ("draft_raw", "draft_polished", "draft_error"):
            ss[k] = "" if k != "draft_error" else None
        st.rerun()

    if save_clicked:
        db.create_entry(
            matter_id=ss["draft_matter_id"],
            entry_date=ss["draft_date"],
            duration_hours=duration,
            raw_notes=ss["draft_raw"],
            polished_draft=ss["draft_polished"],
            final_text=final_text.strip() or ss["draft_polished"],
        )
        st.success("Saved.")
        for k in ("draft_raw", "draft_polished", "draft_error"):
            ss[k] = "" if k != "draft_error" else None
        ss["draft_duration"] = 0.1
        st.rerun()
