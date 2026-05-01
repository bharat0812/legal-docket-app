"""Settings: lawyer profile, model, exports, feedback log."""

from __future__ import annotations

import json

import streamlit as st

import db
from docket import render_csv
from ui_common import page_chrome


db.init_db()
page_chrome("Settings", "settings")

settings = db.get_settings()

st.subheader("Lawyer profile")
with st.form("profile"):
    name = st.text_input("Your name", value=settings.lawyer_name)
    email = st.text_input("Your email", value=settings.lawyer_email)
    sig = st.text_area(
        "Email signature (appended to mailto body)",
        value=settings.signature,
        height=100,
    )
    if st.form_submit_button("Save profile"):
        db.update_settings(lawyer_name=name, lawyer_email=email, signature=sig)
        st.success("Saved.")
        st.rerun()

st.divider()
st.subheader("LLM (polish step)")
with st.form("model"):
    provider = st.radio(
        "Provider",
        options=["openai", "gemini"],
        index=0 if settings.llm_provider != "gemini" else 1,
        horizontal=True,
        help="Choose which API runs when you click Polish on Quick Entry. "
        "Set the matching API key in .env (see README).",
    )
    c1, c2 = st.columns(2)
    openai_m = c1.text_input(
        "OpenAI model id",
        value=settings.llm_model,
        help="e.g. gpt-4o-mini. Env override: OPENAI_MODEL.",
    )
    gemini_m = c2.text_input(
        "Gemini model id",
        value=settings.gemini_model,
        help="e.g. gemini-2.5-flash or gemini-2.5-pro. Env override: GEMINI_MODEL.",
    )
    st.caption(
        "Keys: **OPENAI_API_KEY** for OpenAI; **GEMINI_API_KEY** (or **GOOGLE_API_KEY**) "
        "for Gemini. Optional env **LLM_PROVIDER** defaults the provider if you deploy "
        "without opening Settings."
    )
    if st.form_submit_button("Save LLM settings"):
        db.update_settings(
            llm_provider=provider,
            llm_model=openai_m,
            gemini_model=gemini_m,
        )
        st.success("Saved.")
        st.rerun()

st.divider()
st.subheader("Export your data")

all_entries = db.entries_in_range(
    start=__import__("datetime").date(1970, 1, 1),
    end=__import__("datetime").date(9999, 12, 31),
)
all_matters = db.list_matters(active_only=False)

c1, c2 = st.columns(2)
c1.download_button(
    "Download all entries (CSV)",
    data=render_csv(all_entries),
    file_name="all_entries.csv",
    mime="text/csv",
    use_container_width=True,
)

bundle = {
    "matters": [m.model_dump(mode="json") for m in all_matters],
    "entries": [e.model_dump(mode="json") for e in all_entries],
    "settings": settings.model_dump(mode="json"),
}
c2.download_button(
    "Download everything (JSON)",
    data=json.dumps(bundle, indent=2, default=str),
    file_name="docket_backup.json",
    mime="application/json",
    use_container_width=True,
)

st.divider()
st.subheader("Feedback log")
events = db.list_feedback()
if not events:
    st.caption("No feedback submitted yet.")
else:
    for ev in events[:50]:
        st.markdown(
            f"**{ev.created_at.strftime('%Y-%m-%d %H:%M')}** "
            f"&nbsp;·&nbsp; *{ev.page}*"
        )
        st.write(ev.message)
        st.markdown("---")
