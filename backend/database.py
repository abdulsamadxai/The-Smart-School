from sqlmodel import create_engine, Session, SQLModel
import os
from dotenv import load_dotenv

load_dotenv()

# Supabase PostgreSQL is the only supported database. There is no local
# file database fallback: if DATABASE_URL is missing or points anywhere
# else, the backend refuses to start instead of silently saving records
# somewhere other than Supabase.
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
if not DATABASE_URL:
    raise RuntimeError(
        "DATABASE_URL is required. Set it to the Supabase PostgreSQL "
        "connection string (see backend/.env.example)."
    )
# Some hosts still provide the legacy postgres:// scheme, which
# SQLAlchemy 2 no longer accepts.
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = "postgresql://" + DATABASE_URL[len("postgres://"):]
if not DATABASE_URL.startswith(("postgresql://", "postgresql+psycopg2://")):
    raise RuntimeError(
        "DATABASE_URL must be a Supabase PostgreSQL connection string "
        "starting with postgresql:// (see backend/.env.example)."
    )

# pool_pre_ping avoids handing out connections dropped by the Supabase
# pooler while the free-tier backend was asleep.
engine = create_engine(
    DATABASE_URL,
    echo=False,
    pool_pre_ping=True,
    pool_recycle=1800,
)

# Columns added after the first release. create_all() only creates missing
# tables, never alters existing ones, so an older database is missing these
# and the app crashed with "no such column" / NOT NULL errors. This backfill
# runs on every boot and is idempotent on Supabase PostgreSQL.
BACKFILL_COLUMNS = {
    "students": {
        "registered_at": "TIMESTAMP",
        "stage": "VARCHAR",
        "class_enrolled": "VARCHAR",
        "age_at_registration": "DOUBLE PRECISION",
        "criteria_note": "VARCHAR",
        "test_date": "VARCHAR",
        "test_time": "VARCHAR",
        "score_total_obtained": "DOUBLE PRECISION",
        "score_total_possible": "DOUBLE PRECISION",
        "score_subjects_json": "TEXT",
        "decision": "VARCHAR",
        "decision_at": "TIMESTAMP",
        "gr_number": "VARCHAR",
        "joined": "BOOLEAN",
        "not_joined_reason": "VARCHAR",
        "challan_monthly_fee": "DOUBLE PRECISION",
        "challan_scholarship_pct": "DOUBLE PRECISION",
        "challan_sibling_discount_pct": "DOUBLE PRECISION",
        "challan_orphan_discount_pct": "DOUBLE PRECISION",
        "challan_admission_fee": "DOUBLE PRECISION",
        "challan_admission_scholarship_pct": "DOUBLE PRECISION",
        "challan_annual_fee": "DOUBLE PRECISION",
        "challan_security": "DOUBLE PRECISION",
        "challan_security_scholarship_pct": "DOUBLE PRECISION",
        "challan_other_dues": "DOUBLE PRECISION",
        "challan_amount_paid": "DOUBLE PRECISION",
        "certificate_issued": "VARCHAR",
        "certificate_issued_at": "TIMESTAMP",
        "leaving_date": "VARCHAR",
        "leaving_reason": "VARCHAR",
        "conduct_remarks": "VARCHAR",
    },
    "fee_records": {
        "payment_method": "VARCHAR",
        "cleared_date": "VARCHAR",
        "invoice_id": "VARCHAR",
        "cleared_at": "TIMESTAMP",
        "base_amount": "DOUBLE PRECISION DEFAULT 0",
        "arrears_amount": "DOUBLE PRECISION DEFAULT 0",
        "admission_amount": "DOUBLE PRECISION DEFAULT 0",
    },
    "daily_slips": {
        "slip_date": "VARCHAR",
        "payment_method": "VARCHAR",
        "total_amount": "DOUBLE PRECISION DEFAULT 0",
        "record_count": "INTEGER DEFAULT 0",
        "printed_by": "VARCHAR",
        "printed_at": "TIMESTAMP",
    },
}

# Indexes/unique constraints create_all() cannot add to tables that
# already exist. Each statement is idempotent. Unique indexes are only
# created when existing data has no duplicates; duplicates are reported
# in the log instead of silently deleting or merging school records.
INDEX_STATEMENTS = [
    "CREATE INDEX IF NOT EXISTS ix_students_stage ON students (stage)",
    "CREATE INDEX IF NOT EXISTS ix_students_class_applied_for ON students (class_applied_for)",
    "CREATE INDEX IF NOT EXISTS ix_fee_records_student_id ON fee_records (student_id)",
    "CREATE INDEX IF NOT EXISTS ix_fee_records_fee_month ON fee_records (fee_month)",
    "CREATE INDEX IF NOT EXISTS ix_fee_records_status ON fee_records (status)",
    "CREATE INDEX IF NOT EXISTS ix_fee_records_cleared_date ON fee_records (cleared_date)",
    "CREATE INDEX IF NOT EXISTS ix_history_logs_student_id ON history_logs (student_id)",
    "CREATE INDEX IF NOT EXISTS ix_daily_slips_slip_date ON daily_slips (slip_date)",
    "CREATE INDEX IF NOT EXISTS ix_daily_slips_payment_method ON daily_slips (payment_method)",
]
UNIQUE_INDEX_STATEMENTS = [
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_student_gr_number ON students (gr_number)",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_fee_student_month ON fee_records (student_id, fee_month)",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_daily_slip_date_method ON daily_slips (slip_date, payment_method)",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_criteria_class_name ON criteria_settings (class_name)",
]
EXPECTED_TABLES = {
    "students",
    "fee_records",
    "history_logs",
    "criteria_settings",
    "daily_slips",
}



def _backfill_columns():
    """Add any missing columns from BACKFILL_COLUMNS to existing tables."""
    try:
        from sqlalchemy import inspect, text

        inspector = inspect(engine)
        existing_tables = set(inspector.get_table_names())
        with engine.begin() as conn:
            for table, columns in BACKFILL_COLUMNS.items():
                if table not in existing_tables:
                    continue
                present = {c["name"] for c in inspector.get_columns(table)}
                for column, coltype in columns.items():
                    if column not in present:
                        conn.execute(
                            text(f"ALTER TABLE {table} ADD COLUMN {column} {coltype}")
                        )
                        print(f"Migration: added {table}.{column}")
    except Exception as e:
        # The app still boots if a migration step fails; the error is
        # printed so it is visible in the server log.
        print(f"Migration notice: {e}")



def _ensure_indexes():
    from sqlalchemy import inspect, text

    tables = set(inspect(engine).get_table_names())
    with engine.begin() as conn:
        for statement in INDEX_STATEMENTS:
            table = statement.split(" ON ")[1].split(" ")[0]
            if table in tables:
                conn.execute(text(statement))
    for statement in UNIQUE_INDEX_STATEMENTS:
        table = statement.split(" ON ")[1].split(" ")[0]
        if table not in tables:
            continue
        try:
            with engine.begin() as conn:
                conn.execute(text(statement))
        except Exception as e:
            # Duplicate legacy rows must be cleaned by a person; booting
            # with a loud log is safer than deleting financial records.
            print(f"Migration notice: could not create unique index on {table}: {e}")


def create_db_and_tables():
    # Import models explicitly. Previously table creation depended on a
    # router having imported models first; if that import order changed,
    # create_all() would silently create nothing. This is also how an
    # older deployed database can be missing daily_slips: the running
    # code predated that model, and no migration created it afterwards.
    import models  # noqa: F401

    SQLModel.metadata.create_all(engine)
    _backfill_columns()
    _ensure_indexes()

    from sqlalchemy import inspect

    tables = set(inspect(engine).get_table_names())
    missing = EXPECTED_TABLES - tables
    if missing:
        raise RuntimeError(
            "Database schema is incomplete; missing tables: "
            + ", ".join(sorted(missing))
        )


def get_session():
    with Session(engine) as session:
        yield session
