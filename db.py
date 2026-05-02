"""SQLite + SQLModel data layer for the docket app.

Single-user prototype: no user_id columns. Multi-user is a v1.2 concern.
"""

from __future__ import annotations

import os
from datetime import date, datetime
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from sqlalchemy import text
from sqlmodel import Field, SQLModel, Session, create_engine, select

load_dotenv()

DB_PATH = os.getenv("DOCKET_DB_PATH", "./data/docket.db")
Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)

_engine = create_engine(
    f"sqlite:///{DB_PATH}",
    echo=False,
    connect_args={"check_same_thread": False},
)


class Matter(SQLModel, table=True):
    __table_args__ = {"extend_existing": True}

    id: Optional[int] = Field(default=None, primary_key=True)
    client_name: str
    matter_name: str
    matter_number: str = ""
    default_rate: float = 0.0
    active: bool = True
    created_at: datetime = Field(default_factory=datetime.utcnow)

    # --- billing fields (Phase 1) ---
    billing_contact_name: str = ""
    billing_address_line1: str = ""
    billing_address_line2: str = ""
    city: str = ""
    province: str = ""
    postal_code: str = ""
    billing_email: str = ""
    matter_reference: str = ""      # appears on Re: line of the invoice
    retainer_balance: float = 0.0
    hst_percent: float = 13.0

    # --- calendar hints (Phase 2) ---
    calendar_keywords: str = ""     # comma-separated, e.g. "acme,series b"


class TimeEntry(SQLModel, table=True):
    __table_args__ = {"extend_existing": True}

    id: Optional[int] = Field(default=None, primary_key=True)
    matter_id: int = Field(foreign_key="matter.id", index=True)
    entry_date: date = Field(index=True)
    duration_hours: float

    # Captured for prompt iteration.
    raw_notes: str
    polished_draft: str = ""
    final_text: str = ""

    # 'draft' | 'finalized' | 'sent'
    status: str = "draft"

    # Optional inline thumbs up/down on the polished output.
    rating: Optional[int] = None  # 1 = up, -1 = down, None = unrated
    rating_comment: str = ""

    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)

    # --- calendar metadata (Phase 2) ---
    meeting_type: str = "none"        # telephone | virtual | in_person | none
    attendees: str = ""               # JSON-encoded list of display names
    calendar_event_id: str = ""       # Graph event id, used for deduplication

    # --- invoicing ---
    billed_invoice_id: Optional[int] = None


class FeedbackEvent(SQLModel, table=True):
    """Free-form 'Send Feedback' submissions from any page."""

    __table_args__ = {"extend_existing": True}

    id: Optional[int] = Field(default=None, primary_key=True)
    page: str
    message: str
    created_at: datetime = Field(default_factory=datetime.utcnow)


class Settings(SQLModel, table=True):
    """Singleton row (id=1) holding lawyer/firm profile + app config."""

    __table_args__ = {"extend_existing": True}

    id: Optional[int] = Field(default=1, primary_key=True)
    lawyer_name: str = ""
    lawyer_email: str = ""
    signature: str = ""
    # Which backend runs the polish step: "openai" | "gemini"
    llm_provider: str = "openai"
    # OpenAI chat model id (e.g. gpt-4o-mini).
    llm_model: str = "gpt-4o-mini"
    # Gemini model id (e.g. gemini-2.5-flash, gemini-2.5-pro).
    gemini_model: str = "gemini-2.5-flash"
    seeded: bool = False

    # --- firm / invoice profile ---
    firm_name: str = ""
    firm_address: str = ""
    firm_phone: str = ""
    firm_email: str = ""
    hst_registration_no: str = ""
    payment_terms: str = "Net 30 Days"
    interest_clause: str = (
        "Interest at the rate of 2.0% per month (24.0% per annum) will be "
        "charged on accounts outstanding beyond 30 days."
    )

    # --- banking (for payment instructions block) ---
    bank_name: str = ""
    bank_address: str = ""
    bank_transit: str = ""
    bank_institution: str = ""
    bank_account: str = ""

    # --- Outlook / MSAL (Phase 2) ---
    ms_client_id: str = ""
    # Token cache JSON path; defaults to data/ms_token_cache.json
    ms_token_cache_path: str = "./data/ms_token_cache.json"

    # internal invoice counter
    next_invoice_number: int = 1


class Invoice(SQLModel, table=True):
    """One invoice per matter per billing period."""

    __table_args__ = {"extend_existing": True}

    id: Optional[int] = Field(default=None, primary_key=True)
    invoice_no: str = ""                    # e.g. INV-0001
    matter_id: int = Field(foreign_key="matter.id", index=True)
    issue_date: date = Field(default_factory=date.today)
    period_start: date = Field(default_factory=date.today)
    period_end: date = Field(default_factory=date.today)

    fees_subtotal: float = 0.0
    disbursements: float = 0.0
    hst_amount: float = 0.0
    retainer_applied: float = 0.0
    total_due: float = 0.0

    # draft | sent | paid
    status: str = "draft"
    pdf_path: str = ""

    created_at: datetime = Field(default_factory=datetime.utcnow)


# --- engine helpers ---------------------------------------------------------


def _add_column_if_missing(conn, table: str, col: str, col_def: str) -> None:
    rows = conn.execute(text(f"PRAGMA table_info({table})")).fetchall()
    existing = {r[1] for r in rows}
    if col not in existing:
        conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {col_def}"))


def _migrate_all_columns() -> None:
    """Non-destructive ALTER TABLE migrations for every table."""
    with _engine.begin() as conn:
        # --- settings ---
        s = "settings"
        _add_column_if_missing(conn, s, "llm_provider", "VARCHAR NOT NULL DEFAULT 'openai'")
        _add_column_if_missing(conn, s, "gemini_model", "VARCHAR DEFAULT 'gemini-2.5-flash'")
        _add_column_if_missing(conn, s, "firm_name", "VARCHAR DEFAULT ''")
        _add_column_if_missing(conn, s, "firm_address", "VARCHAR DEFAULT ''")
        _add_column_if_missing(conn, s, "firm_phone", "VARCHAR DEFAULT ''")
        _add_column_if_missing(conn, s, "firm_email", "VARCHAR DEFAULT ''")
        _add_column_if_missing(conn, s, "hst_registration_no", "VARCHAR DEFAULT ''")
        _add_column_if_missing(conn, s, "payment_terms", "VARCHAR DEFAULT 'Net 30 Days'")
        _add_column_if_missing(
            conn, s, "interest_clause",
            "VARCHAR DEFAULT 'Interest at the rate of 2.0% per month (24.0% per annum) "
            "will be charged on accounts outstanding beyond 30 days.'",
        )
        _add_column_if_missing(conn, s, "bank_name", "VARCHAR DEFAULT ''")
        _add_column_if_missing(conn, s, "bank_address", "VARCHAR DEFAULT ''")
        _add_column_if_missing(conn, s, "bank_transit", "VARCHAR DEFAULT ''")
        _add_column_if_missing(conn, s, "bank_institution", "VARCHAR DEFAULT ''")
        _add_column_if_missing(conn, s, "bank_account", "VARCHAR DEFAULT ''")
        _add_column_if_missing(conn, s, "ms_client_id", "VARCHAR DEFAULT ''")
        _add_column_if_missing(conn, s, "ms_token_cache_path",
                               "VARCHAR DEFAULT './data/ms_token_cache.json'")
        _add_column_if_missing(conn, s, "next_invoice_number", "INTEGER DEFAULT 1")

        # --- matter ---
        m = "matter"
        _add_column_if_missing(conn, m, "billing_contact_name", "VARCHAR DEFAULT ''")
        _add_column_if_missing(conn, m, "billing_address_line1", "VARCHAR DEFAULT ''")
        _add_column_if_missing(conn, m, "billing_address_line2", "VARCHAR DEFAULT ''")
        _add_column_if_missing(conn, m, "city", "VARCHAR DEFAULT ''")
        _add_column_if_missing(conn, m, "province", "VARCHAR DEFAULT ''")
        _add_column_if_missing(conn, m, "postal_code", "VARCHAR DEFAULT ''")
        _add_column_if_missing(conn, m, "billing_email", "VARCHAR DEFAULT ''")
        _add_column_if_missing(conn, m, "matter_reference", "VARCHAR DEFAULT ''")
        _add_column_if_missing(conn, m, "retainer_balance", "FLOAT DEFAULT 0.0")
        _add_column_if_missing(conn, m, "hst_percent", "FLOAT DEFAULT 13.0")
        _add_column_if_missing(conn, m, "calendar_keywords", "VARCHAR DEFAULT ''")

        # --- timeentry ---
        t = "timeentry"
        _add_column_if_missing(conn, t, "meeting_type", "VARCHAR DEFAULT 'none'")
        _add_column_if_missing(conn, t, "attendees", "VARCHAR DEFAULT ''")
        _add_column_if_missing(conn, t, "calendar_event_id", "VARCHAR DEFAULT ''")
        _add_column_if_missing(conn, t, "billed_invoice_id", "INTEGER DEFAULT NULL")


def _migrate_deprecated_gemini_model() -> None:
    """Gemini 2.0 IDs are not available to new API keys; persist 2.5 default."""
    with session() as s:
        st = s.get(Settings, 1)
        if st is None:
            return
        raw = (st.gemini_model or "").strip()
        low = raw.lower().removeprefix("models/")
        if not low or low.startswith("gemini-2.0"):
            st.gemini_model = "gemini-2.5-flash"
            s.add(st)
            s.commit()


def init_db() -> None:
    SQLModel.metadata.create_all(_engine)
    _migrate_all_columns()
    with Session(_engine) as s:
        if s.get(Settings, 1) is None:
            s.add(Settings(id=1))
            s.commit()
    _migrate_deprecated_gemini_model()


def session() -> Session:
    return Session(_engine)


# --- Matter CRUD ------------------------------------------------------------


def list_matters(active_only: bool = True) -> list[Matter]:
    with session() as s:
        stmt = select(Matter)
        if active_only:
            stmt = stmt.where(Matter.active == True)  # noqa: E712
        stmt = stmt.order_by(Matter.client_name, Matter.matter_name)
        return list(s.exec(stmt).all())


def get_matter(matter_id: int) -> Optional[Matter]:
    with session() as s:
        return s.get(Matter, matter_id)


def create_matter(
    client_name: str,
    matter_name: str,
    matter_number: str = "",
    default_rate: float = 0.0,
) -> Matter:
    with session() as s:
        m = Matter(
            client_name=client_name.strip(),
            matter_name=matter_name.strip(),
            matter_number=matter_number.strip(),
            default_rate=default_rate,
        )
        s.add(m)
        s.commit()
        s.refresh(m)
        return m


def update_matter(matter_id: int, **fields) -> Optional[Matter]:
    with session() as s:
        m = s.get(Matter, matter_id)
        if m is None:
            return None
        for k, v in fields.items():
            if hasattr(m, k):
                setattr(m, k, v)
        s.add(m)
        s.commit()
        s.refresh(m)
        return m


def delete_matter(matter_id: int) -> bool:
    with session() as s:
        m = s.get(Matter, matter_id)
        if m is None:
            return False
        m.active = False
        s.add(m)
        s.commit()
        return True


def matter_recency() -> list[int]:
    """Return matter ids ordered by most recently used (for quick-pick chips)."""
    with session() as s:
        stmt = (
            select(TimeEntry.matter_id)
            .order_by(TimeEntry.created_at.desc())
            .limit(50)
        )
        seen: list[int] = []
        for mid in s.exec(stmt).all():
            if mid not in seen:
                seen.append(mid)
        return seen


# --- TimeEntry CRUD ---------------------------------------------------------


def create_entry(
    matter_id: int,
    entry_date: date,
    duration_hours: float,
    raw_notes: str,
    polished_draft: str,
    final_text: str,
    meeting_type: str = "none",
    attendees: str = "",
    calendar_event_id: str = "",
) -> TimeEntry:
    with session() as s:
        e = TimeEntry(
            matter_id=matter_id,
            entry_date=entry_date,
            duration_hours=round(duration_hours, 2),
            raw_notes=raw_notes,
            polished_draft=polished_draft,
            final_text=final_text,
            meeting_type=meeting_type,
            attendees=attendees,
            calendar_event_id=calendar_event_id,
        )
        s.add(e)
        s.commit()
        s.refresh(e)
        return e


def update_entry(entry_id: int, **fields) -> Optional[TimeEntry]:
    with session() as s:
        e = s.get(TimeEntry, entry_id)
        if e is None:
            return None
        for k, v in fields.items():
            if hasattr(e, k):
                setattr(e, k, v)
        e.updated_at = datetime.utcnow()
        s.add(e)
        s.commit()
        s.refresh(e)
        return e


def delete_entry(entry_id: int) -> bool:
    with session() as s:
        e = s.get(TimeEntry, entry_id)
        if e is None:
            return False
        s.delete(e)
        s.commit()
        return True


def entries_for_date(d: date) -> list[TimeEntry]:
    with session() as s:
        stmt = (
            select(TimeEntry)
            .where(TimeEntry.entry_date == d)
            .order_by(TimeEntry.created_at)
        )
        return list(s.exec(stmt).all())


def entries_in_range(
    start: date, end: date, matter_id: Optional[int] = None
) -> list[TimeEntry]:
    with session() as s:
        stmt = select(TimeEntry).where(
            TimeEntry.entry_date >= start, TimeEntry.entry_date <= end
        )
        if matter_id is not None:
            stmt = stmt.where(TimeEntry.matter_id == matter_id)
        stmt = stmt.order_by(TimeEntry.entry_date, TimeEntry.created_at)
        return list(s.exec(stmt).all())


def calendar_event_exists(event_id: str) -> bool:
    """Return True if a TimeEntry with this calendar_event_id already exists."""
    if not event_id:
        return False
    with session() as s:
        stmt = select(TimeEntry).where(TimeEntry.calendar_event_id == event_id)
        return s.exec(stmt).first() is not None


# --- Invoice CRUD -----------------------------------------------------------


def next_invoice_no() -> str:
    """Allocate and return the next invoice number string (e.g. INV-0003)."""
    st = get_settings()
    n = st.next_invoice_number or 1
    update_settings(next_invoice_number=n + 1)
    return f"INV-{n:04d}"


def create_invoice(
    matter_id: int,
    period_start: date,
    period_end: date,
    fees_subtotal: float,
    disbursements: float,
    hst_amount: float,
    retainer_applied: float,
    total_due: float,
    pdf_path: str = "",
) -> Invoice:
    with session() as s:
        inv = Invoice(
            invoice_no=next_invoice_no(),
            matter_id=matter_id,
            issue_date=date.today(),
            period_start=period_start,
            period_end=period_end,
            fees_subtotal=round(fees_subtotal, 2),
            disbursements=round(disbursements, 2),
            hst_amount=round(hst_amount, 2),
            retainer_applied=round(retainer_applied, 2),
            total_due=round(total_due, 2),
            pdf_path=pdf_path,
        )
        s.add(inv)
        s.commit()
        s.refresh(inv)
        return inv


def update_invoice(invoice_id: int, **fields) -> Optional[Invoice]:
    with session() as s:
        inv = s.get(Invoice, invoice_id)
        if inv is None:
            return None
        for k, v in fields.items():
            if hasattr(inv, k):
                setattr(inv, k, v)
        s.add(inv)
        s.commit()
        s.refresh(inv)
        return inv


def get_invoice(invoice_id: int) -> Optional[Invoice]:
    with session() as s:
        return s.get(Invoice, invoice_id)


def list_invoices(matter_id: Optional[int] = None) -> list[Invoice]:
    with session() as s:
        stmt = select(Invoice).order_by(Invoice.created_at.desc())
        if matter_id is not None:
            stmt = stmt.where(Invoice.matter_id == matter_id)
        return list(s.exec(stmt).all())


# --- Feedback ---------------------------------------------------------------


def add_feedback(page: str, message: str) -> None:
    with session() as s:
        s.add(FeedbackEvent(page=page, message=message))
        s.commit()


def list_feedback() -> list[FeedbackEvent]:
    with session() as s:
        stmt = select(FeedbackEvent).order_by(FeedbackEvent.created_at.desc())
        return list(s.exec(stmt).all())


# --- Settings ---------------------------------------------------------------


def get_settings() -> Settings:
    with session() as s:
        st = s.get(Settings, 1)
        if st is None:
            st = Settings(id=1)
            s.add(st)
            s.commit()
            s.refresh(st)
        return st


def update_settings(**fields) -> Settings:
    with session() as s:
        st = s.get(Settings, 1)
        if st is None:
            st = Settings(id=1)
        for k, v in fields.items():
            if hasattr(st, k):
                setattr(st, k, v)
        s.add(st)
        s.commit()
        s.refresh(st)
        return st


# --- Seed data --------------------------------------------------------------


def maybe_seed() -> None:
    """Insert 3 sample matters + 5 example entries on first run."""
    st = get_settings()
    if st.seeded:
        return
    if list_matters(active_only=False):
        update_settings(seeded=True)
        return

    matters = [
        create_matter("Acme Corporation", "Series B Financing", "24-1042", 850.0),
        create_matter("NewCo Holdings", "Asset Purchase Agreement", "24-1108", 850.0),
        create_matter("XYZ Industries", "Board Advisory", "24-0987", 850.0),
    ]
    today = date.today()
    samples = [
        (
            matters[0].id,
            1.5,
            "1.5 met w client re term sheet, redlined liquidation pref",
            "Conference with client regarding term sheet revisions; review and revise liquidation preference language.",
        ),
        (
            matters[0].id,
            0.3,
            "0.3 tc opp counsel re closing date",
            "Telephone call with opposing counsel regarding closing date.",
        ),
        (
            matters[1].id,
            2.2,
            "2.2 reviewed APA, drafted comments on reps and warranties",
            "Review and analyze asset purchase agreement; draft comments on representations and warranties.",
        ),
        (
            matters[1].id,
            0.4,
            "0.4 emails w client re due diligence requests",
            "Correspond with client via email regarding due diligence requests.",
        ),
        (
            matters[2].id,
            0.8,
            "0.8 research del law re director fid duties in change of control",
            "Research Delaware law regarding director fiduciary duties in change-of-control transactions.",
        ),
    ]
    for mid, hrs, raw, polished in samples:
        create_entry(
            matter_id=mid,
            entry_date=today,
            duration_hours=hrs,
            raw_notes=raw,
            polished_draft=polished,
            final_text=polished,
        )

    update_settings(seeded=True)
