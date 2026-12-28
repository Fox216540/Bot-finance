from datetime import date
from pathlib import Path
import os

import datetime

from sqlalchemy import (
    create_engine,
    Integer,
    String,
    Float,
    Date,
    func,
    extract,
    select,
    event,
)
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    mapped_column,
    sessionmaker,
)

# ---------- DB SETUP (SAFE FOR WSL / LINUX) ----------

DB_PATH = Path(
    os.getenv("DB_PATH", str(Path.home() / ".bot_pi" / "finance.db"))
).expanduser()
DB_DIR = DB_PATH.parent
DB_DIR.mkdir(parents=True, exist_ok=True)

engine = create_engine(
    f"sqlite:///{DB_PATH}",
    echo=False,
    future=True,
    connect_args={"timeout": 30},
)

# ---- SQLite pragmas (CRITICAL) ----

@event.listens_for(engine, "connect")
def set_sqlite_pragmas(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL;")
    cursor.execute("PRAGMA synchronous=NORMAL;")
    cursor.execute("PRAGMA foreign_keys=ON;")
    cursor.close()

SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


# ---------- MODEL ----------

class Record(Base):
    __tablename__ = "records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, index=True)

    type: Mapped[str] = mapped_column(String, nullable=False)  # profit | consum
    amount: Mapped[float] = mapped_column(Float, nullable=False)
    currency: Mapped[str] = mapped_column(String, nullable=False)

    category: Mapped[str | None] = mapped_column(String, nullable=True)
    description: Mapped[str | None] = mapped_column(String, nullable=True)

    date: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)


# ---------- INIT ----------

def init_db() -> None:
    Base.metadata.create_all(engine)


# ---------- WRITE ----------

def add_record(
    user_id: int,
    r_type: str,
    amount: float,
    currency: str,
    category: str | None,
    description: str | None,
    record_date: date | None = None,
) -> int:
    with SessionLocal() as session:
        record = Record(
            user_id=user_id,
            type=r_type,
            amount=amount,
            currency=currency.upper(),
            category=category,
            description=description,
            date=record_date or date.today(),
        )
        session.add(record)
        session.commit()
        return record.id


# ---------- READ ----------

def get_categories(user_id: int) -> list[str]:
    with SessionLocal() as session:
        stmt = (
            select(Record.category)
            .where(
                Record.user_id == user_id,
                Record.category.isnot(None),
            )
            .distinct()
        )

        result = session.execute(stmt).scalars().all()
        return [c for c in result if c is not None]


def get_by_category(user_id: int, category: str) -> list[Record]:
    with SessionLocal() as session:
        stmt = (
            select(Record)
            .where(
                Record.user_id == user_id,
                Record.category == category,
            )
            .order_by(Record.date.desc())
        )
        return list(session.scalars(stmt))


def get_records(
    user_id: int,
    year: int | None = None,
    month: int | None = None,
) -> list[Record]:
    with SessionLocal() as session:
        stmt = select(Record).where(Record.user_id == user_id)

        if year is not None:
            stmt = stmt.where(extract("year", Record.date) == year)
        if month is not None:
            stmt = stmt.where(extract("month", Record.date) == month)

        return list(session.scalars(stmt))


def get_stats(
    user_id: int,
    year: int | None = None,
    month: int | None = None,
):
    with SessionLocal() as session:
        base_stmt = select(Record).where(Record.user_id == user_id)

        if year is not None:
            base_stmt = base_stmt.where(extract("year", Record.date) == year)
        if month is not None:
            base_stmt = base_stmt.where(extract("month", Record.date) == month)

        base_sq = base_stmt.subquery()

        # ---- доходы по валютам ----
        income = session.execute(
            select(
                base_sq.c.currency,
                func.sum(base_sq.c.amount),
            )
            .where(base_sq.c.type == "profit")
            .group_by(base_sq.c.currency)
        ).all()

        # ---- расходы по валютам ----
        expense = session.execute(
            select(
                base_sq.c.currency,
                func.sum(base_sq.c.amount),
            )
            .where(base_sq.c.type == "consum")
            .group_by(base_sq.c.currency)
        ).all()

        # ---- по категориям + валюта ----
        by_category = session.execute(
            select(
                base_sq.c.category,
                base_sq.c.type,
                base_sq.c.currency,
                func.sum(base_sq.c.amount),
            )
            .where(base_sq.c.category.isnot(None))
            .group_by(
                base_sq.c.category,
                base_sq.c.type,
                base_sq.c.currency,
            )
        ).all()

    return income, expense, by_category


def update_record(
    user_id: int,
    record_id: int,
    field: str,
    value: str,
) -> bool:
    with SessionLocal() as session:
        record = session.get(Record, record_id)

        if not record or record.user_id != user_id:
            return False

        if field == "amount":
            record.amount = float(value)

        elif field == "currency":
            record.currency = value.upper()

        elif field == "category":
            record.category = value or None

        elif field == "description":
            record.description = value or None

        elif field == "date":
            record.date = datetime.strptime(value, "%d/%m/%Y").date()

        else:
            raise ValueError("Недопустимое поле")

        session.commit()
        return True

def delete_record(user_id: int, record_id: int) -> bool:
    with SessionLocal() as session:
        record = session.get(Record, record_id)

        if not record or record.user_id != user_id:
            return False

        session.delete(record)
        session.commit()
        return True
