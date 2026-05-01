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


class TimeEntry(SQLModel, table=True):
    __table_args__ = {"extend_existing": True}

    id: Optional[int] = Field(default=None, primary_key=True)
    matter_id: int = Field(foreign_key="matter.id", index=True)
    entry_date: date = Field(index=True)
    duration_hours: float

    # Captured for prompt iteration. raw_notes = what the lawyer typed,
    # polished_draft = what the LLM produced first, final_text = what was
    # saved (post any manual edit). The diff between draft and final is the
    # most valuable signal we have for tuning conventions.md.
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


class FeedbackEvent(SQLModel, table=True):
    """Free-form 'Send Feedback' submissions from any page."""

    __table_args__ = {"extend_existing": True}

    id: Optional[int] = Field(default=None, primary_key=True)
    page: str
    message: str
    created_at: datetime = Field(default_factory=datetime.utcnow)


class Settings(SQLModel, table=True):
    """Singleton row (id=1) holding lawyer profile + app config."""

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
    seeded: bool = False  # Have we already inserted seed data?


# --- engine helpers ---------------------------------------------------------


def _migrate_settings_columns() -> None:
    """SQLite: add new Settings columns on existing DBs (no destructive migration)."""
    with _engine.begin() as conn:
        rows = conn.execute(text("PRAGMA table_info(settings)")).fetchall()
        colnames = {r[1] for r in rows}
        if "llm_provider" not in colnames:
            conn.execute(
                text(
                    "ALTER TABLE settings ADD COLUMN llm_provider VARCHAR NOT NULL DEFAULT 'openai'"
                )
            )
        if "gemini_model" not in colnames:
            conn.execute(
                text(
                    "ALTER TABLE settings ADD COLUMN gemini_model VARCHAR DEFAULT 'gemini-2.5-flash'"
                )
            )


def _migrate_deprecated_gemini_model() -> None:
    """Gemini 2.0 IDs are not available to new API keys; persist 2.5 default."""
    with session() as s:
        st = s.get(Settings, 1)
        if st is None:
            return
        raw = (st.gemini_model or "").strip()
        low = raw.lower().removeprefix("models/")
        if not low:
            st.gemini_model = "gemini-2.5-flash"
            s.add(st)
            s.commit()
            return
        if low.startswith("gemini-2.0"):
            st.gemini_model = "gemini-2.5-flash"
            s.add(st)
            s.commit()


def init_db() -> None:
    SQLModel.metadata.create_all(_engine)
    _migrate_settings_columns()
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
        # Soft-delete: keep history of associated entries by deactivating.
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
) -> TimeEntry:
    with session() as s:
        e = TimeEntry(
            matter_id=matter_id,
            entry_date=entry_date,
            duration_hours=round(duration_hours, 2),
            raw_notes=raw_notes,
            polished_draft=polished_draft,
            final_text=final_text,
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
    """Insert 3 sample matters + 5 example entries on first run.

    Idempotent: only runs if Settings.seeded is False AND no matters exist yet.
    Preserves the user's actual data on subsequent starts.
    """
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
