"""Matters CRUD."""

from __future__ import annotations

import streamlit as st

import db
from ui_common import page_chrome


db.init_db()
page_chrome("Matters", "matters")

with st.expander("+ Add a matter", expanded=False):
    with st.form("add_matter", clear_on_submit=True):
        c1, c2 = st.columns(2)
        client = c1.text_input("Client name")
        matter = c2.text_input("Matter name")
        c3, c4 = st.columns(2)
        number = c3.text_input("Matter number")
        rate = c4.number_input("Default rate ($/hr)", min_value=0.0, value=0.0, step=25.0)
        if st.form_submit_button("Create"):
            if client.strip() and matter.strip():
                db.create_matter(client, matter, number, rate)
                st.success("Created.")
                st.rerun()
            else:
                st.warning("Client and matter names are required.")

st.divider()

show_inactive = st.checkbox("Show archived matters")
matters = db.list_matters(active_only=not show_inactive)

if not matters:
    st.info("No matters yet.")
    st.stop()

for m in matters:
    with st.container(border=True):
        head = st.columns([4, 1])
        head[0].markdown(
            f"**{m.client_name} / {m.matter_name}**"
            + (f" &nbsp;·&nbsp; `{m.matter_number}`" if m.matter_number else "")
        )
        head[1].markdown(
            f"<span style='color:{'#0a8' if m.active else '#888'}'>"
            f"{'active' if m.active else 'archived'}</span>",
            unsafe_allow_html=True,
        )

        with st.expander("Edit"):
            with st.form(f"edit_{m.id}"):
                c1, c2 = st.columns(2)
                new_client = c1.text_input("Client name", value=m.client_name)
                new_matter = c2.text_input("Matter name", value=m.matter_name)
                c3, c4 = st.columns(2)
                new_number = c3.text_input("Matter number", value=m.matter_number)
                new_rate = c4.number_input(
                    "Default rate ($/hr)",
                    min_value=0.0,
                    value=float(m.default_rate),
                    step=25.0,
                )
                ec1, ec2, ec3 = st.columns([1, 1, 2])
                save = ec1.form_submit_button("Save")
                arch = ec2.form_submit_button(
                    "Restore" if not m.active else "Archive"
                )
                if save:
                    db.update_matter(
                        m.id,
                        client_name=new_client,
                        matter_name=new_matter,
                        matter_number=new_number,
                        default_rate=new_rate,
                    )
                    st.success("Saved.")
                    st.rerun()
                if arch:
                    db.update_matter(m.id, active=not m.active)
                    st.rerun()
