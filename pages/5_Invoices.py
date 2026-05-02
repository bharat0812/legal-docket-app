"""Invoices — generate, preview, and download PDF invoices per matter."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import streamlit as st

import db
from invoice_pdf import render_invoice_pdf, save_invoice_pdf
from ui_common import page_chrome


db.init_db()
page_chrome("Invoices", "invoices")

settings = db.get_settings()
matters = db.list_matters(active_only=True)

if not matters:
    st.info("No active matters. Add one on the Matters page first.")
    st.stop()

# ---------------------------------------------------------------------------
# Matter + date-range picker
# ---------------------------------------------------------------------------
st.subheader("New invoice")

col_m, col_r = st.columns([2, 2])
matter_options = {m.id: f"{m.client_name} / {m.matter_name}" for m in matters}
chosen_id = col_m.selectbox(
    "Matter",
    options=list(matter_options.keys()),
    format_func=lambda mid: matter_options[mid],
)

preset = col_r.radio(
    "Period",
    ["This month", "Last month", "Today", "Custom"],
    horizontal=True,
)

today = date.today()
if preset == "Today":
    start, end = today, today
elif preset == "This month":
    start = today.replace(day=1)
    end = today
elif preset == "Last month":
    first_this = today.replace(day=1)
    end = first_this - timedelta(days=1)
    start = end.replace(day=1)
else:
    dc1, dc2 = st.columns(2)
    start = dc1.date_input("Start date", value=today.replace(day=1))
    end = dc2.date_input("End date", value=today)

if start > end:
    st.error("Start date is after end date.")
    st.stop()

matter = db.get_matter(chosen_id)
entries = [
    e for e in db.entries_in_range(start, end, matter_id=chosen_id)
    if e.billed_invoice_id is None
]

if not entries:
    st.info("No unbilled entries for this matter in the selected period.")
else:
    # -----------------------------------------------------------------------
    # Preview line items
    # -----------------------------------------------------------------------
    st.markdown(f"**{len(entries)} unbilled entr{'y' if len(entries)==1 else 'ies'}** · "
                f"{start.strftime('%b %d')} – {end.strftime('%b %d, %Y')}")

    rate = matter.default_rate
    rows = []
    fees_total = 0.0
    for e in entries:
        amt = round(e.duration_hours * rate, 2)
        fees_total += amt
        rows.append({
            "Date": e.entry_date.strftime("%b %d, %Y"),
            "Description": (e.final_text or e.polished_draft or e.raw_notes)[:120],
            "Hours": f"{e.duration_hours:.2f}",
            "Rate": f"${rate:,.2f}",
            "Amount": f"${amt:,.2f}",
        })

    st.dataframe(rows, use_container_width=True, hide_index=True)

    hst_pct = matter.hst_percent / 100
    hst_amt = round(fees_total * hst_pct, 2)
    retainer = float(matter.retainer_balance)
    total_due = round(fees_total + hst_amt - retainer, 2)

    # Totals summary
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Fees", f"${fees_total:,.2f}")
    c2.metric(f"HST ({matter.hst_percent:.0f}%)", f"${hst_amt:,.2f}")
    c3.metric("Retainer credit", f"${retainer:,.2f}")
    c4.metric("Total Due", f"${total_due:,.2f}")

    # Warn if firm profile is sparse
    if not settings.firm_name:
        st.warning(
            "Firm details not set. Go to **Settings → Firm & invoice details** "
            "to fill in your firm name, address, and banking info before generating."
        )

    st.divider()

    # -----------------------------------------------------------------------
    # Generate button
    # -----------------------------------------------------------------------
    if st.button("Generate PDF invoice", type="primary", use_container_width=False):
        # Create invoice row first (allocates invoice number)
        inv = db.create_invoice(
            matter_id=chosen_id,
            period_start=start,
            period_end=end,
            fees_subtotal=fees_total,
            disbursements=0.0,
            hst_amount=hst_amt,
            retainer_applied=retainer,
            total_due=total_due,
        )

        # Render PDF
        with st.spinner("Generating PDF…"):
            pdf_bytes = render_invoice_pdf(inv, matter, entries, settings)

        # Save to disk
        pdf_path = Path(f"./data/invoices/{inv.invoice_no}.pdf")
        pdf_path.parent.mkdir(parents=True, exist_ok=True)
        pdf_path.write_bytes(pdf_bytes)

        # Update invoice with path
        db.update_invoice(inv.id, pdf_path=str(pdf_path))

        # Mark all entries as billed
        for e in entries:
            db.update_entry(e.id, billed_invoice_id=inv.id, status="finalized")

        # Reduce retainer balance on the matter
        if retainer > 0:
            new_retainer = max(0.0, round(retainer - total_due + fees_total + hst_amt, 2))
            db.update_matter(chosen_id, retainer_balance=new_retainer)

        st.success(f"Invoice **{inv.invoice_no}** generated.")
        st.download_button(
            f"Download {inv.invoice_no}.pdf",
            data=pdf_bytes,
            file_name=f"{inv.invoice_no}.pdf",
            mime="application/pdf",
            type="primary",
            use_container_width=True,
        )

st.divider()

# ---------------------------------------------------------------------------
# Invoice history
# ---------------------------------------------------------------------------
st.subheader("Invoice history")

all_invoices = db.list_invoices()
if not all_invoices:
    st.caption("No invoices generated yet.")
else:
    matter_map = {m.id: f"{m.client_name} / {m.matter_name}" for m in db.list_matters(active_only=False)}
    for inv in all_invoices:
        with st.container(border=True):
            hc1, hc2, hc3, hc4 = st.columns([2, 2, 1, 1])
            hc1.markdown(f"**{inv.invoice_no}**  ·  {matter_map.get(inv.matter_id, '—')}")
            hc2.markdown(
                f"{inv.period_start.strftime('%b %d')} – "
                f"{inv.period_end.strftime('%b %d, %Y')}"
            )
            hc3.markdown(f"**${inv.total_due:,.2f}**")
            status_color = {"draft": "#aaa", "sent": "#0a8", "paid": "#07a"}.get(inv.status, "#aaa")
            hc4.markdown(
                f"<span style='color:{status_color}'>{inv.status}</span>",
                unsafe_allow_html=True,
            )

            col_a, col_b, col_c, _ = st.columns([1, 1, 1, 3])
            if inv.pdf_path and Path(inv.pdf_path).exists():
                col_a.download_button(
                    "Download PDF",
                    data=Path(inv.pdf_path).read_bytes(),
                    file_name=f"{inv.invoice_no}.pdf",
                    mime="application/pdf",
                    key=f"dl_{inv.id}",
                    use_container_width=True,
                )
            if inv.status == "draft":
                if col_b.button("Mark sent", key=f"sent_{inv.id}", use_container_width=True):
                    db.update_invoice(inv.id, status="sent")
                    st.rerun()
            elif inv.status == "sent":
                if col_b.button("Mark paid", key=f"paid_{inv.id}", use_container_width=True):
                    db.update_invoice(inv.id, status="paid")
                    st.rerun()
            if col_c.button("Regenerate PDF", key=f"regen_{inv.id}", use_container_width=True):
                m_obj = db.get_matter(inv.matter_id)
                inv_entries = [
                    e for e in db.entries_in_range(inv.period_start, inv.period_end, inv.matter_id)
                    if e.billed_invoice_id == inv.id
                ]
                if m_obj and inv_entries:
                    pdf_bytes = render_invoice_pdf(inv, m_obj, inv_entries, settings)
                    regen_path = Path(f"./data/invoices/{inv.invoice_no}.pdf")
                    regen_path.parent.mkdir(parents=True, exist_ok=True)
                    regen_path.write_bytes(pdf_bytes)
                    db.update_invoice(inv.id, pdf_path=str(regen_path))
                    st.success(f"Regenerated {inv.invoice_no}.")
                    st.rerun()
