from fastapi import APIRouter, Depends, HTTPException, Query
from sqlmodel import Session, select, SQLModel
from typing import List, Optional
from datetime import datetime, timezone, date
from zoneinfo import ZoneInfo

from database import get_session
from models import (
    FeeRecord, FeeRecordRead, Student, StageEnum, HistoryLog,
    DailySlip, DailySlipRead,
)
from auth import verify_admin, verify_credentials, verify_read_access

PAKISTAN_TZ = ZoneInfo("Asia/Karachi")


def _today_pakistan() -> str:
    return datetime.now(PAKISTAN_TZ).strftime("%Y-%m-%d")


def _normalise_method(method: Optional[str]) -> str:
    value = (method or "").strip().lower()
    if value == "cash":
        return "Cash"
    if value == "bank":
        return "Bank"
    raise HTTPException(status_code=422, detail="payment_method must be Cash or Bank")


def _validate_iso_date(value: str, field: str) -> None:
    try:
        date.fromisoformat(value)
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=422,
            detail=f"{field} must be a valid date in YYYY-MM-DD format",
        )


def _validate_due_date(value: Optional[str]) -> None:
    """Monthly challan due date must be today or in the future.

    A past due date would print a challan that is already overdue
    on the day it is issued. Optional for older clients that do
    not send it; the current frontend always does.
    """
    if value is None or not str(value).strip():
        return
    _validate_iso_date(str(value).strip(), "due_date")
    due = date.fromisoformat(str(value).strip())
    today = datetime.now(PAKISTAN_TZ).date()
    if due < today:
        raise HTTPException(
            status_code=422,
            detail="Due date cannot be in the past. Please choose today or a future date.",
        )


def paid_admission_credit(session: Session, student_id: int) -> float:
    """Admission money already collected through fee records.

    challan_amount_paid is only the amount paid on the admission
    receipt itself; later collections live in fee records (the
    admission_amount component of monthly challans, and the synthetic
    Initial Admission Balance record). Counting them here keeps the
    receipt amount exactly as entered on the profile.
    """
    records = session.exec(
        select(FeeRecord).where(
            FeeRecord.student_id == student_id,
            FeeRecord.status == "paid",
        )
    ).all()
    total = 0.0
    for r in records:
        if r.fee_month == "Initial Admission Balance":
            total += r.base_amount or 0.0
        else:
            total += r.admission_amount or 0.0
    return round(total, 2)


def admission_balance(student: Student, session: Session = None) -> float:
    """Unpaid admission-challan balance from the saved challan fields."""
    if student.challan_monthly_fee is None:
        return 0.0
    mf = student.challan_monthly_fee or 0.0
    monthly_net = max(
        0.0,
        mf
        - mf * (student.challan_scholarship_pct or 0.0) / 100
        - mf * (student.challan_sibling_discount_pct or 0.0) / 100
        - mf * (student.challan_orphan_discount_pct or 0.0) / 100,
    )
    af = student.challan_admission_fee or 0.0
    admission_net = max(
        0.0, af - af * (student.challan_admission_scholarship_pct or 0.0) / 100
    )
    sec = student.challan_security or 0.0
    security_net = max(
        0.0, sec - sec * (student.challan_security_scholarship_pct or 0.0) / 100
    )
    total = (
        monthly_net
        + admission_net
        + (student.challan_annual_fee or 0.0)
        + security_net
        + (student.challan_other_dues or 0.0)
    )
    credit = paid_admission_credit(session, student.id) if session else 0.0
    return round(max(0.0, total - (student.challan_amount_paid or 0.0) - credit), 2)


class BatchFeeRequest(SQLModel):
    student_id: int
    fee_month: str
    amount_due: float
    # Printed challan due date (YYYY-MM-DD). Validated, not stored:
    # fee records track month/status, the date lives on the printout.
    due_date: Optional[str] = None
    # Breakdown sent by the monthly challan page. Optional for older
    # clients; when omitted the whole amount is treated as base amount.
    base_amount: Optional[float] = None
    arrears_amount: Optional[float] = None
    admission_amount: Optional[float] = None


class RecordDailySlipRequest(SQLModel):
    slip_date: str
    payment_method: str
    # Accepted for compatibility, but the stored totals are recalculated
    # from paid fee records so a stale browser tab cannot save wrong sums.
    total_amount: float = 0.0
    record_count: int = 0


router = APIRouter(prefix="/fees", tags=["Fees"])


@router.get("/me", response_model=dict)
def get_my_role(role: str = Depends(verify_credentials)):
    """Returns the role of the currently authenticated user."""
    return {"role": role}


@router.get("/records", response_model=List[FeeRecordRead])
def read_fee_records(
    month: Optional[str] = None,
    class_name: Optional[str] = None,
    cleared_date: Optional[str] = None,
    include_superseded: bool = False,
    session: Session = Depends(get_session),
    _user: str = Depends(verify_read_access),
):
    # month is optional so the daily Cash/Bank report can fetch every
    # record cleared today, whichever fee month it belongs to.
    statement = select(FeeRecord)
    if not include_superseded:
        # Superseded rows were rolled into a later challan. Showing
        # them as normal invoices double-counts totals and offers
        # payment actions the toggle endpoint rightly rejects.
        statement = statement.where(FeeRecord.status != "superseded")
    if month:
        statement = statement.where(FeeRecord.fee_month == month)
    if cleared_date:
        _validate_iso_date(cleared_date, "cleared_date")
        statement = statement.where(
            FeeRecord.cleared_date == cleared_date,
            FeeRecord.status == "paid",
        )
    records = session.exec(statement).all()
    if class_name:
        records = [
            r for r in records
            if r.student and (
                r.student.class_enrolled == class_name
                or r.student.class_applied_for == class_name
            )
        ]
    return records


@router.post("/initialize", response_model=dict)
def initialize_fees_for_month(
    month: str,
    amount: float,
    session: Session = Depends(get_session),
    _user: str = Depends(verify_admin),
):
    if not month.strip():
        raise HTTPException(status_code=422, detail="month is required")
    if amount < 0:
        raise HTTPException(status_code=422, detail="amount cannot be negative")
    amount = round(amount, 2)
    students = session.exec(
        select(Student).where(Student.stage == StageEnum.admitted)
    ).all()
    if not students:
        return {"message": f"Initialized fees for 0 students for month {month}.", "created": 0}

    student_ids = [s.id for s in students]
    existing = session.exec(
        select(FeeRecord).where(
            FeeRecord.student_id.in_(student_ids),
            FeeRecord.fee_month == month,
        )
    ).all()
    existing_ids = {r.student_id for r in existing}

    created = 0
    for student in students:
        if student.id in existing_ids:
            continue
        session.add(FeeRecord(
            student_id=student.id,
            fee_month=month,
            amount_due=amount,
            base_amount=amount,
            status="unpaid",
        ))
        session.add(HistoryLog(
            student_id=student.id,
            event_text=f"Fee of Rs.{amount} generated for {month}.",
        ))
        created += 1
    session.commit()
    return {
        "message": f"Initialized fees for {created} students for month {month}.",
        "created": created,
    }


@router.post("/batch-save")
def batch_save_fee_records(
    records: List[BatchFeeRequest],
    session: Session = Depends(get_session),
    _user: str = Depends(verify_admin),
):
    """Save monthly challans without double-counting arrears.

    The printed challan total includes previous arrears and any admission
    balance. Those older unpaid monthly records are marked "superseded"
    once rolled into the new challan, so next month's arrears and the
    certificate clearance count the money once, in the newest record.
    """
    if not records:
        return {"message": "Batch saved successfully.", "updated": 0, "created": 0, "skipped_paid": 0, "skipped_superseded": 0}

    # Last row wins if a browser retry sends a student twice.
    deduped = {(r.student_id, r.fee_month.strip()): r for r in records}
    records = list(deduped.values())

    student_ids = list({r.student_id for r in records})
    students = {
        s.id: s
        for s in session.exec(select(Student).where(Student.id.in_(student_ids))).all()
    }
    missing = sorted(set(student_ids) - set(students))
    if missing:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown student_id(s): {', '.join(str(i) for i in missing)}",
        )

    for req in records:
        req.fee_month = req.fee_month.strip()
        if not req.fee_month:
            raise HTTPException(status_code=422, detail="fee_month is required")
        _validate_due_date(req.due_date)
        for field in ("amount_due", "base_amount", "arrears_amount", "admission_amount"):
            value = getattr(req, field)
            if value is not None and value < 0:
                raise HTTPException(status_code=422, detail=f"{field} cannot be negative")
        req.amount_due = round(req.amount_due, 2)
        req.base_amount = round(
            req.amount_due if req.base_amount is None else req.base_amount, 2
        )
        req.arrears_amount = round(req.arrears_amount or 0.0, 2)
        req.admission_amount = round(req.admission_amount or 0.0, 2)
        component_total = round(
            req.base_amount + req.arrears_amount + req.admission_amount, 2
        )
        if abs(component_total - req.amount_due) > 0.01:
            raise HTTPException(
                status_code=422,
                detail="amount_due must equal base_amount + arrears_amount + admission_amount",
            )

    existing_records = session.exec(
        select(FeeRecord).where(
            FeeRecord.student_id.in_(student_ids),
            FeeRecord.fee_month.in_([r.fee_month for r in records]),
        )
    ).all()
    existing_map = {(r.student_id, r.fee_month): r for r in existing_records}

    created = updated = skipped_paid = skipped_superseded = 0
    for req in records:
        existing = existing_map.get((req.student_id, req.fee_month))
        if existing and existing.status == "paid":
            skipped_paid += 1
            continue
        if existing and existing.status == "superseded":
            # This month was already rolled into a later challan.
            # Reviving it would charge the same money twice.
            skipped_superseded += 1
            continue

        if existing:
            record = existing
            record.amount_due = req.amount_due
            record.base_amount = req.base_amount
            record.arrears_amount = req.arrears_amount
            record.admission_amount = req.admission_amount
            record.status = "unpaid"
            updated += 1
        else:
            record = FeeRecord(
                student_id=req.student_id,
                fee_month=req.fee_month,
                amount_due=req.amount_due,
                base_amount=req.base_amount,
                arrears_amount=req.arrears_amount,
                admission_amount=req.admission_amount,
                status="unpaid",
            )
            created += 1
            session.add(HistoryLog(
                student_id=req.student_id,
                event_text=f"Batch generated `{req.fee_month}` challan for Rs.{req.amount_due:,.2f}.",
            ))
        session.add(record)

        # Older unpaid monthly records are now represented inside this
        # challan's arrears_amount. Supersede them so they are not
        # charged again. The synthetic admission-balance record is kept
        # separate because admission_amount tracks that component.
        if req.arrears_amount > 0 or req.admission_amount > 0:
            older = session.exec(
                select(FeeRecord).where(
                    FeeRecord.student_id == req.student_id,
                    FeeRecord.status == "unpaid",
                    FeeRecord.fee_month != req.fee_month,
                    FeeRecord.fee_month != "Initial Admission Balance",
                )
            ).all()
            for old in older:
                if old is not record:
                    old.status = "superseded"
                    session.add(old)

    session.commit()
    return {
        "message": f"Saved {created} new records, updated {updated} existing.",
        "created": created,
        "updated": updated,
        "skipped_paid": skipped_paid,
        "skipped_superseded": skipped_superseded,
    }


@router.put("/records/{record_id}/toggle-status", response_model=FeeRecordRead)
def toggle_fee_status(
    record_id: int,
    payment_method: Optional[str] = Query(None, description="'Cash' or 'Bank'"),
    cleared_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    session: Session = Depends(get_session),
    _user: str = Depends(verify_admin),
):
    record = session.get(FeeRecord, record_id)
    if not record:
        raise HTTPException(status_code=404, detail="Fee record not found")
    if record.status == "superseded":
        raise HTTPException(
            status_code=409,
            detail="This fee was rolled into a later challan and cannot be marked paid separately",
        )
    if cleared_date is not None:
        _validate_iso_date(cleared_date, "cleared_date")

    student = session.get(Student, record.student_id)
    if record.status == "unpaid":
        method = _normalise_method(payment_method)
        now = datetime.now(timezone.utc)
        record.status = "paid"
        record.cleared_at = now
        record.payment_method = method
        record.cleared_date = cleared_date or _today_pakistan()
        action = f"PAID ({method})"
        # Admission money collected inside a monthly challan reduces
        # the admission balance via paid_admission_credit(); the
        # receipt amount (challan_amount_paid) stays as entered.
    else:
        record.status = "unpaid"
        record.cleared_at = None
        record.payment_method = None
        record.cleared_date = None
        action = "UNPAID"

    session.add(HistoryLog(
        student_id=record.student_id,
        event_text=f"Fee for {record.fee_month} marked as {action}.",
    ))
    session.add(record)
    session.commit()
    session.refresh(record)
    return record


@router.post("/daily-slips/record-print", response_model=DailySlipRead)
def record_daily_slip_print(
    req: RecordDailySlipRequest,
    session: Session = Depends(get_session),
    role: str = Depends(verify_admin),
):
    """Record a printed daily Cash/Bank slip with server-calculated totals."""
    _validate_iso_date(req.slip_date, "slip_date")
    method = _normalise_method(req.payment_method)

    paid = session.exec(
        select(FeeRecord).where(
            FeeRecord.status == "paid",
            FeeRecord.cleared_date == req.slip_date,
            FeeRecord.payment_method == method,
        )
    ).all()
    total = round(sum(r.amount_due for r in paid), 2)

    existing = session.exec(
        select(DailySlip).where(
            DailySlip.slip_date == req.slip_date,
            DailySlip.payment_method == method,
        )
    ).first()
    now = datetime.now(timezone.utc)
    if existing:
        existing.total_amount = total
        existing.record_count = len(paid)
        existing.printed_by = role
        existing.printed_at = now
        slip = existing
    else:
        slip = DailySlip(
            slip_date=req.slip_date,
            payment_method=method,
            total_amount=total,
            record_count=len(paid),
            printed_by=role,
            printed_at=now,
        )
    session.add(slip)
    session.commit()
    session.refresh(slip)
    return slip


@router.get("/daily-slips", response_model=List[DailySlipRead])
def get_daily_slips(
    date: Optional[str] = None,
    session: Session = Depends(get_session),
    _user: str = Depends(verify_read_access),
):
    if date:
        _validate_iso_date(date, "date")
    statement = select(DailySlip)
    if date:
        statement = statement.where(DailySlip.slip_date == date)
    return session.exec(statement.order_by(DailySlip.printed_at.desc())).all()


@router.get("/students/{student_id}/arrears", response_model=dict)
def get_student_arrears(
    student_id: int,
    current_month: str,
    session: Session = Depends(get_session),
    _user: str = Depends(verify_read_access),
):
    """Arrears to print on the current month challan, counted once."""
    student = session.get(Student, student_id)
    if not student:
        raise HTTPException(status_code=404, detail="Student not found")

    records = session.exec(
        select(FeeRecord).where(
            FeeRecord.student_id == student_id,
            FeeRecord.status == "unpaid",
            FeeRecord.fee_month != current_month,
            FeeRecord.fee_month != "Initial Admission Balance",
        )
    ).all()
    # Split old records into their monthly and admission components.
    # Counting the full amount_due as monthly arrears would move the
    # admission component into arrears_amount on the next challan, so
    # paying that challan would not credit the admission balance and
    # certificate clearance would charge the admission money again.
    rolled_admission = round(sum(r.admission_amount or 0.0 for r in records), 2)
    monthly_arrears = round(
        sum(r.amount_due - (r.admission_amount or 0.0) for r in records), 2
    )
    admission_arrears = round(
        max(0.0, admission_balance(student, session)), 2
    )

    return {
        "student_id": student.id,
        "arrears_amount": round(monthly_arrears + admission_arrears, 2),
        "monthly_arrears": monthly_arrears,
        "admission_arrears": admission_arrears,
        "months_pending": [r.fee_month for r in records],
    }


@router.get("/students/{student_id}/fee-history", response_model=List[FeeRecordRead])
def get_student_fee_history(
    student_id: int,
    session: Session = Depends(get_session),
    _user: str = Depends(verify_read_access),
):
    student = session.get(Student, student_id)
    if not student:
        raise HTTPException(status_code=404, detail="Student not found")
    return session.exec(
        select(FeeRecord)
        .where(FeeRecord.student_id == student_id)
        .order_by(FeeRecord.id)
    ).all()
