"""Shared Streamlit UI helpers: beta banner + feedback widget."""

from __future__ import annotations

import streamlit as st

import db


def beta_banner() -> None:
    st.markdown(
        """
        <div style="background:#fff7e6;border:1px solid #f0c36d;
                    padding:8px 12px;border-radius:6px;font-size:0.9em;
                    margin-bottom:1em;">
        <b>Prototype.</b> Testing functionality &mdash; suggest using
        non-sensitive matter info while we iterate. Your edits and ratings
        are stored locally and used to improve the polish step.
        </div>
        """,
        unsafe_allow_html=True,
    )


def feedback_widget(page_name: str) -> None:
    """Sidebar 'Send Feedback' panel. Stored to FeedbackEvent table."""
    with st.sidebar:
        st.markdown("---")
        st.markdown("**Send feedback**")
        with st.form(f"feedback_form_{page_name}", clear_on_submit=True):
            msg = st.text_area(
                "What's working, what's broken, what's missing?",
                key=f"fb_msg_{page_name}",
                height=100,
                label_visibility="collapsed",
                placeholder="Anything goes — bugs, ideas, gripes…",
            )
            sent = st.form_submit_button("Send")
            if sent and msg.strip():
                db.add_feedback(page=page_name, message=msg.strip())
                st.success("Thanks — sent.")


def page_chrome(title: str, page_name: str) -> None:
    """Run at the top of every page: banner + page title + sidebar feedback."""
    st.set_page_config(page_title=f"Docket — {title}", page_icon=":briefcase:")
    beta_banner()
    st.title(title)
    feedback_widget(page_name)
