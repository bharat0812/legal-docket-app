"""Generate a docket: pick a date range, preview, copy / mailto / CSV."""

from __future__ import annotations

import urllib.parse
from datetime import date, timedelta

import streamlit as st

import db
from docket import build_docket, render_csv, render_html, render_text
from ui_common import page_chrome


db.init_db()
page_chrome("Generate Docket", "generate_docket")

settings = db.get_settings()

# --- range picker -----------------------------------------------------------

preset = st.radio(
    "Range",
    options=["Today", "Yesterday", "This week", "Last 7 days", "Custom"],
    horizontal=True,
)

today = date.today()
if preset == "Today":
    start, end = today, today
elif preset == "Yesterday":
    y = today - timedelta(days=1)
    start, end = y, y
elif preset == "This week":
    start = today - timedelta(days=today.weekday())  # Monday
    end = today
elif preset == "Last 7 days":
    start, end = today - timedelta(days=6), today
else:
    c1, c2 = st.columns(2)
    start = c1.date_input("Start", value=today)
    end = c2.date_input("End", value=today)

if start > end:
    st.error("Start date is after end date.")
    st.stop()

# --- matter filter ----------------------------------------------------------

matters = db.list_matters(active_only=False)
matter_filter = st.selectbox(
    "Filter by matter (optional)",
    options=[None] + [m.id for m in matters],
    format_func=lambda mid: "All matters"
    if mid is None
    else next(
        (f"{m.client_name} / {m.matter_name}" for m in matters if m.id == mid),
        "?",
    ),
)

entries = db.entries_in_range(start, end, matter_id=matter_filter)
if not entries:
    st.info("No entries in this range.")
    st.stop()

docket = build_docket(
    entries=entries,
    lawyer_name=settings.lawyer_name or "",
    start_date=start,
    end_date=end,
)

# --- preview ----------------------------------------------------------------

tab_text, tab_html = st.tabs(["Plain text", "HTML preview"])
text_body = render_text(docket)
html_body = render_html(docket)

with tab_text:
    st.code(text_body, language="text")
with tab_html:
    st.components.v1.html(html_body, height=500, scrolling=True)

# --- send / export ----------------------------------------------------------

st.divider()
st.markdown("##### Send / export")

acol1, acol2, acol3, acol4 = st.columns(4)

# Mailto link.
recipient = st.session_state.get("docket_to", "")
recipient = acol1.text_input(
    "Email to",
    value=recipient,
    placeholder="billing@firm.com",
    key="docket_to",
    label_visibility="collapsed",
)

if recipient.strip():
    body_for_mail = text_body
    if settings.signature:
        body_for_mail = body_for_mail + "\n\n" + settings.signature
    mailto = (
        f"mailto:{urllib.parse.quote(recipient)}"
        f"?subject={urllib.parse.quote(docket.title)}"
        f"&body={urllib.parse.quote(body_for_mail)}"
    )
    acol2.link_button("Open in mail", mailto, use_container_width=True)
else:
    acol2.button("Open in mail", disabled=True, use_container_width=True)

acol3.download_button(
    "Download CSV",
    data=render_csv(entries),
    file_name=f"docket_{start.isoformat()}_{end.isoformat()}.csv",
    mime="text/csv",
    use_container_width=True,
)

acol4.download_button(
    "Download HTML",
    data=html_body,
    file_name=f"docket_{start.isoformat()}_{end.isoformat()}.html",
    mime="text/html",
    use_container_width=True,
)

st.caption(
    f"Total: **{docket.total_hours:.2f} hrs** across "
    f"**{len(docket.groups)}** matter(s) and "
    f"**{sum(len(g.entries) for g in docket.groups)}** entries."
)
