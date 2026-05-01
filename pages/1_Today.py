"""Today's entries — review, edit, rate, delete."""

from __future__ import annotations

from datetime import date

import streamlit as st

import db
from ui_common import page_chrome


db.init_db()
page_chrome("Today's Entries", "today")

picked = st.date_input("Date", value=date.today())
entries = db.entries_for_date(picked)

if not entries:
    st.info("No entries for this date yet. Add one on the Quick Entry page.")
    st.stop()

total = round(sum(e.duration_hours for e in entries), 2)
st.markdown(f"**Total for {picked.strftime('%b %d, %Y')}: `{total:.2f}` hrs**")
st.divider()

for e in entries:
    m = db.get_matter(e.matter_id)
    matter_label = (
        f"{m.client_name} / {m.matter_name}" if m else f"(matter #{e.matter_id})"
    )

    with st.container(border=True):
        head = st.columns([4, 1, 1])
        head[0].markdown(f"**{matter_label}**")
        head[1].markdown(f"`{e.duration_hours:.2f}` hrs")
        head[2].markdown(f"`{e.status}`")

        edited = st.text_area(
            "Narrative",
            value=e.final_text or e.polished_draft or e.raw_notes,
            key=f"narr_{e.id}",
            height=80,
            label_visibility="collapsed",
        )

        with st.expander("Raw notes & polished draft (for prompt tuning)"):
            st.markdown("**Raw:**")
            st.code(e.raw_notes or "(none)", language="text")
            st.markdown("**LLM draft:**")
            st.code(e.polished_draft or "(none)", language="text")

        ctrl = st.columns([1, 1, 1, 1, 3])
        if ctrl[0].button("Save", key=f"save_{e.id}"):
            db.update_entry(e.id, final_text=edited.strip())
            st.success("Saved.")
            st.rerun()
        if ctrl[1].button(
            "Up" if e.rating != 1 else "Up*",
            key=f"up_{e.id}",
            help="Mark this polish as good (improves prompt later)",
        ):
            db.update_entry(e.id, rating=1)
            st.rerun()
        if ctrl[2].button(
            "Down" if e.rating != -1 else "Down*",
            key=f"down_{e.id}",
            help="Mark this polish as bad",
        ):
            db.update_entry(e.id, rating=-1)
            st.rerun()
        if ctrl[3].button("Delete", key=f"del_{e.id}"):
            db.delete_entry(e.id)
            st.rerun()
