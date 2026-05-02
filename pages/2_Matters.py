"""Matters CRUD — including billing and calendar-sync details."""

from __future__ import annotations

import streamlit as st

import db
from ui_common import page_chrome


db.init_db()
page_chrome("Matters", "matters")

# ---------------------------------------------------------------------------
# Add a new matter
# ---------------------------------------------------------------------------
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

# ---------------------------------------------------------------------------
# Matter list
# ---------------------------------------------------------------------------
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
                # ---- core fields ----
                st.markdown("**Matter details**")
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

                st.divider()

                # ---- billing fields ----
                st.markdown("**Billing / invoice details**")
                new_ref = st.text_input(
                    "Matter reference (Re: line on invoice)",
                    value=m.matter_reference,
                    placeholder="Short description of the matter",
                )
                bc1, bc2 = st.columns(2)
                new_contact = bc1.text_input(
                    "Billing contact name",
                    value=m.billing_contact_name,
                    placeholder="Contact name and title",
                )
                new_billing_email = bc2.text_input(
                    "Billing email",
                    value=m.billing_email,
                    placeholder="billing contact email",
                )
                new_addr1 = st.text_input(
                    "Address line 1",
                    value=m.billing_address_line1,
                    placeholder="Street address",
                )
                new_addr2 = st.text_input(
                    "Address line 2",
                    value=m.billing_address_line2,
                    placeholder="Firm / organization name (optional)",
                )
                ba1, ba2, ba3 = st.columns(3)
                new_city = ba1.text_input("City", value=m.city, placeholder="City")
                new_province = ba2.text_input("Province", value=m.province, placeholder="ON")
                new_postal = ba3.text_input("Postal code", value=m.postal_code, placeholder="Postal code")

                hc1, hc2 = st.columns(2)
                new_hst = hc1.number_input(
                    "HST %",
                    min_value=0.0,
                    max_value=20.0,
                    value=float(m.hst_percent),
                    step=0.5,
                    help="Ontario HST = 13%. Adjust for other provinces.",
                )
                new_retainer = hc2.number_input(
                    "Retainer balance ($)",
                    min_value=0.0,
                    value=float(m.retainer_balance),
                    step=100.0,
                    help="Applied as a credit to Total Due on invoices.",
                )

                st.divider()

                # ---- calendar sync hints ----
                st.markdown("**Calendar sync**")
                new_keywords = st.text_input(
                    "Calendar keywords (comma-separated)",
                    value=m.calendar_keywords,
                    placeholder="acme,series b,term sheet",
                    help="Used to auto-match calendar events to this matter.",
                )

                ec1, ec2, _ = st.columns([1, 1, 2])
                save = ec1.form_submit_button("Save", type="primary")
                arch = ec2.form_submit_button("Restore" if not m.active else "Archive")

                if save:
                    db.update_matter(
                        m.id,
                        client_name=new_client,
                        matter_name=new_matter,
                        matter_number=new_number,
                        default_rate=new_rate,
                        matter_reference=new_ref,
                        billing_contact_name=new_contact,
                        billing_email=new_billing_email,
                        billing_address_line1=new_addr1,
                        billing_address_line2=new_addr2,
                        city=new_city,
                        province=new_province,
                        postal_code=new_postal,
                        hst_percent=new_hst,
                        retainer_balance=new_retainer,
                        calendar_keywords=new_keywords,
                    )
                    st.success("Saved.")
                    st.rerun()
                if arch:
                    db.update_matter(m.id, active=not m.active)
                    st.rerun()
