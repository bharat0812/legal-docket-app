"""Settings: lawyer/firm profile, LLM, Outlook, exports, feedback log."""

from __future__ import annotations

import json
from datetime import date

import streamlit as st

import db
from docket import render_csv
from ui_common import page_chrome


db.init_db()
page_chrome("Settings", "settings")

settings = db.get_settings()

# ---------------------------------------------------------------------------
# 1. Lawyer profile
# ---------------------------------------------------------------------------
st.subheader("Lawyer profile")
with st.form("profile"):
    name = st.text_input("Your name", value=settings.lawyer_name)
    email = st.text_input("Your email", value=settings.lawyer_email)
    sig = st.text_area(
        "Email signature (appended to mailto body)",
        value=settings.signature,
        height=80,
    )
    if st.form_submit_button("Save profile"):
        db.update_settings(lawyer_name=name, lawyer_email=email, signature=sig)
        st.success("Saved.")
        st.rerun()

st.divider()

# ---------------------------------------------------------------------------
# 2. Firm / invoice profile
# ---------------------------------------------------------------------------
st.subheader("Firm & invoice details")
st.caption("Used on all generated PDF invoices.")

with st.form("firm_profile"):
    c1, c2 = st.columns(2)
    firm_name = c1.text_input("Firm name", value=settings.firm_name,
                               placeholder="Your firm's full legal name")
    firm_phone = c2.text_input("Phone", value=settings.firm_phone,
                                placeholder="Firm phone number")
    firm_address = st.text_input("Address", value=settings.firm_address,
                                  placeholder="Street address, City, Province, Postal code")
    firm_email = st.text_input("Firm email", value=settings.firm_email,
                                placeholder="Firm billing email")

    st.markdown("**HST & payment**")
    c3, c4 = st.columns(2)
    hst_no = c3.text_input("HST Registration No.", value=settings.hst_registration_no,
                             placeholder="Your HST registration number")
    payment_terms = c4.text_input("Payment terms", value=settings.payment_terms,
                                   placeholder="Net 30 Days")
    interest_clause = st.text_area(
        "Interest clause",
        value=settings.interest_clause,
        height=70,
        placeholder="Interest at the rate of 2.0% per month…",
    )

    st.markdown("**Banking (for payment instructions block)**")
    bc1, bc2 = st.columns(2)
    bank_name = bc1.text_input("Bank name", value=settings.bank_name, placeholder="Bank name")
    bank_address = bc2.text_input("Bank address", value=settings.bank_address,
                                   placeholder="Branch address")
    bc3, bc4, bc5 = st.columns(3)
    bank_transit = bc3.text_input("Transit No.", value=settings.bank_transit, placeholder="Transit No.")
    bank_institution = bc4.text_input("Institution No.", value=settings.bank_institution,
                                       placeholder="Institution No.")
    bank_account = bc5.text_input("Account No.", value=settings.bank_account,
                                   placeholder="Account No.")

    if st.form_submit_button("Save firm details"):
        db.update_settings(
            firm_name=firm_name,
            firm_address=firm_address,
            firm_phone=firm_phone,
            firm_email=firm_email,
            hst_registration_no=hst_no,
            payment_terms=payment_terms,
            interest_clause=interest_clause,
            bank_name=bank_name,
            bank_address=bank_address,
            bank_transit=bank_transit,
            bank_institution=bank_institution,
            bank_account=bank_account,
        )
        st.success("Saved.")
        st.rerun()

st.divider()

# ---------------------------------------------------------------------------
# 3. LLM (polish step)
# ---------------------------------------------------------------------------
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

# ---------------------------------------------------------------------------
# 4. Outlook / MSAL (Phase 2 — just the client ID for now)
# ---------------------------------------------------------------------------
st.subheader("Outlook calendar (Microsoft 365 / personal)")
st.caption(
    "Provide your Azure app **Client ID** to enable calendar sync. "
    "See README for registration steps (takes ~3 minutes)."
)
with st.form("outlook"):
    ms_client_id = st.text_input(
        "Azure app Client ID",
        value=settings.ms_client_id,
        type="password",
        placeholder="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx",
        help="No client secret needed — device code flow only.",
    )
    if st.form_submit_button("Save Outlook settings"):
        db.update_settings(ms_client_id=ms_client_id.strip())
        st.success("Saved.")
        st.rerun()

st.divider()

# ---------------------------------------------------------------------------
# 5. Export your data
# ---------------------------------------------------------------------------
st.subheader("Export your data")

all_entries = db.entries_in_range(
    start=date(1970, 1, 1),
    end=date(9999, 12, 31),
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

# ---------------------------------------------------------------------------
# 6. Feedback log
# ---------------------------------------------------------------------------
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
