from fastapi import APIRouter, Depends, HTTPException, Query
from sqlmodel import Session, select, func, or_
from typing import List, Optional
from datetime import datetime, timezone

from database import get_session
from models import Student, FeeRecord, HistoryLog, StageEnum
from sqlmodel import SQLModel
from auth import verify_admin, verify_read_access
from routers.fees import paid_admission_credit

router = APIRouter(prefix="/certificates", tags=["Certificates"])


# ── Request / Response models ─────────────────────────────────────────────────

class CertificateIssueRequest(SQLModel):
    cert_type: str                           # "leaving" | "character" | "both"
    leaving_date: Optional[str] = None       # YYYY-MM-DD
    leaving_reason: Optional[str] = None
    conduct_remarks: Optional[str] = "Good"


class ArrearsItem(SQLModel):
    fee_month: str
    amount_due: float
    record_id: int


class ClearanceResponse(SQLModel):
    student_id: int
    name: str
    father_name: Optional[str]
    gr_number: Optional[str]
    class_applied_for: str
    class_enrolled: Optional[str]
    date_of_birth: str
    registered_at: datetime
    joined: Optional[bool]
    arrears: List[ArrearsItem]
    total_arrears: float
    certificate_issued: Optional[str]
    certificate_issued_at: Optional[datetime]
    leaving_date: Optional[str]
    leaving_reason: Optional[str]
    conduct_remarks: Optional[str]


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.get("/stats")
def get_certificate_stats(
    session: Session = Depends(get_session),
    _user: str = Depends(verify_read_access),
):
    """Returns dashboard stats for the certificates page."""
    # All eligible students: stage == admitted OR joined == True
    eligible_cond = or_(Student.stage == StageEnum.admitted, Student.joined == True)
    
    total_eligible = session.exec(select(func.count(Student.id)).where(eligible_cond)).one()

    # Certificates issued
    cert_issued = session.exec(
        select(func.count(Student.id)).where(
            eligible_cond,
            Student.certificate_issued != None
        )
    ).one()

    # Leaving issued
    leaving_issued = session.exec(
        select(func.count(Student.id)).where(
            eligible_cond,
            Student.certificate_issued.in_(["leaving", "both"])
        )
    ).one()

    # Character issued
    character_issued = session.exec(
        select(func.count(Student.id)).where(
            eligible_cond,
            Student.certificate_issued.in_(["character", "both"])
        )
    ).one()

    pending_certs = total_eligible - cert_issued
    # Total issued counts certificates, not students: a student with
    # "both" holds two certificates (leaving + character).
    total_certificates = leaving_issued + character_issued

    return {
        "total_eligible": total_eligible,
        "certificates_issued": total_certificates,
        "leaving_issued": leaving_issued,
        "character_issued": character_issued,
        "pending": pending_certs,
    }


@router.get("/search")
def search_students(
    q: Optional[str] = None,
    class_name: Optional[str] = None,
    session: Session = Depends(get_session),
    _user: str = Depends(verify_read_access),
):
    """
    Search ALL students (admitted or joined) by name, GR number or class.
    Returns lightweight list for the search-bar dropdown.
    """
    if not q and not class_name:
        return []

    all_students = session.exec(select(Student)).all()
    q_lower = q.strip().lower() if q else None

    results = []
    for s in all_students:
        is_eligible = s.stage == StageEnum.admitted or s.joined is True
        if not is_eligible:
            continue

        if class_name and s.class_applied_for != class_name and s.class_enrolled != class_name:
            continue

        if q_lower:
            name_match = q_lower in (s.name or "").lower()
            gr_match   = q_lower in (s.gr_number or "").lower()
            if not (name_match or gr_match):
                continue

        results.append({
            "id": s.id,
            "name": s.name,
            "gr_number": s.gr_number or "—",
            "class_applied_for": s.class_applied_for,
            "class_enrolled": s.class_enrolled,
            "certificate_issued": s.certificate_issued,
            "father_name": s.parent_name,
        })

    # Return up to 50 if filtering by class to ensure all students show up
    return results[:50]


@router.get("/student/{student_id}/clearance", response_model=ClearanceResponse)
def get_clearance(
    student_id: int,
    session: Session = Depends(get_session),
    _user: str = Depends(verify_read_access),
):
    """
    Returns the student's details plus any unpaid fee arrears.
    """
    student = session.get(Student, student_id)
    if not student:
        raise HTTPException(status_code=404, detail="Student not found")

    unpaid = session.exec(
        select(FeeRecord).where(
            FeeRecord.student_id == student_id,
            FeeRecord.status == "unpaid"
        ).order_by(FeeRecord.id)
    ).all()

    arrears_list = [
        ArrearsItem(
            fee_month=r.fee_month,
            amount_due=r.amount_due,
            record_id=r.id
        )
        for r in unpaid
    ]

    # Admission balance: the one-off admission/annual/security fees minus
    # what was already paid. Without this item the clearance page shows
    # "Clearance Granted" while admission fees are still unpaid, and the
    # pay-admission button (which only renders for record_id 0) never appears.
    if student.challan_monthly_fee is not None:
        mf = student.challan_monthly_fee or 0.0
        sw = mf * (student.challan_scholarship_pct or 0.0) / 100
        sib = mf * (student.challan_sibling_discount_pct or 0.0) / 100
        orp = mf * (student.challan_orphan_discount_pct or 0.0) / 100
        mf_net = max(0.0, mf - sw - sib - orp)

        af = student.challan_admission_fee or 0.0
        asw = af * (student.challan_admission_scholarship_pct or 0.0) / 100
        af_net = max(0.0, af - asw)

        sec = student.challan_security or 0.0
        sec_sw = sec * (student.challan_security_scholarship_pct or 0.0) / 100
        sec_net = max(0.0, sec - sec_sw)

        total_fee = mf_net + af_net + (student.challan_annual_fee or 0.0) + sec_net + (student.challan_other_dues or 0.0)
        paid = (student.challan_amount_paid or 0.0) + paid_admission_credit(session, student.id)
        # Admission money already rolled into an unpaid monthly challan
        # is included in that record above; do not charge it twice.
        rolled = sum(r.admission_amount or 0.0 for r in unpaid)
        admission_arrears = round(max(0.0, total_fee - paid - rolled), 2)
        if admission_arrears > 0:
            arrears_list.append(ArrearsItem(
                fee_month="Initial Admission Balance",
                amount_due=admission_arrears,
                record_id=0
            ))

    total_arrears = round(sum(a.amount_due for a in arrears_list), 2)

    return ClearanceResponse(
        student_id=student.id,
        name=student.name,
        father_name=student.parent_name,
        gr_number=student.gr_number,
        class_applied_for=student.class_applied_for,
        class_enrolled=student.class_enrolled,
        date_of_birth=student.date_of_birth,
        registered_at=student.registered_at,
        joined=student.joined,
        arrears=arrears_list,
        total_arrears=total_arrears,
        certificate_issued=student.certificate_issued,
        certificate_issued_at=student.certificate_issued_at,
        leaving_date=student.leaving_date,
        leaving_reason=student.leaving_reason,
        conduct_remarks=student.conduct_remarks,
    )


@router.post("/student/{student_id}/pay-admission")
def pay_admission_balance(
    student_id: int,
    method: str = Query(..., description="'Cash' or 'Bank'"),
    session: Session = Depends(get_session),
    _user: str = Depends(verify_admin),
):
    """
    Pays off any remaining 'Initial Admission Balance'.
    Creates a formal FeeRecord so it shows up on the Daily
    Cash/Bank Sheets.
    """
    if method.strip().lower() not in ("cash", "bank"):
        raise HTTPException(status_code=422, detail="method must be Cash or Bank")
    method = method.strip().title()
    student = session.get(Student, student_id)
    if not student:
        raise HTTPException(status_code=404, detail="Student not found")

    # Calculate current admission missing balance
    admission_arrears = 0.0
    if student.challan_monthly_fee is not None:
        mf = student.challan_monthly_fee or 0.0
        sw = mf * (student.challan_scholarship_pct or 0.0) / 100
        sib = mf * (student.challan_sibling_discount_pct or 0.0) / 100
        orp = mf * (student.challan_orphan_discount_pct or 0.0) / 100
        mf_net = max(0.0, mf - sw - sib - orp)

        af = student.challan_admission_fee or 0.0
        asw = af * (student.challan_admission_scholarship_pct or 0.0) / 100
        af_net = max(0.0, af - asw)

        sec = student.challan_security or 0.0
        sec_sw = sec * (student.challan_security_scholarship_pct or 0.0) / 100
        sec_net = max(0.0, sec - sec_sw)

        total_fee = mf_net + af_net + (student.challan_annual_fee or 0.0) + sec_net + (student.challan_other_dues or 0.0)
        paid = (student.challan_amount_paid or 0.0) + paid_admission_credit(session, student.id)
        # Admission money already rolled into an unpaid monthly challan
        # is collected through that challan, not here.
        unpaid = session.exec(
            select(FeeRecord).where(
                FeeRecord.student_id == student.id,
                FeeRecord.status == "unpaid",
            )
        ).all()
        rolled = sum(r.admission_amount or 0.0 for r in unpaid)
        admission_arrears = round(max(0.0, total_fee - paid - rolled), 2)

    if admission_arrears <= 0:
        return {"message": "No admission arrears left to pay"}

    # The payment is recorded as a fee record below; the receipt
    # amount (challan_amount_paid) stays exactly as entered.

    # Create/update the synthetic FeeRecord so it appears on Daily
    # Sheets. The student+month unique constraint means a second
    # admission payment must update this row, not insert a duplicate.
    from zoneinfo import ZoneInfo
    now = datetime.now(timezone.utc)
    cleared_date = datetime.now(ZoneInfo("Asia/Karachi")).strftime("%Y-%m-%d")
    fee_rec = session.exec(
        select(FeeRecord).where(
            FeeRecord.student_id == student.id,
            FeeRecord.fee_month == "Initial Admission Balance",
        )
    ).first()
    if fee_rec:
        fee_rec.amount_due = round(fee_rec.amount_due + admission_arrears, 2)
        fee_rec.base_amount = round((fee_rec.base_amount or 0.0) + admission_arrears, 2)
        fee_rec.status = "paid"
        fee_rec.payment_method = method
        fee_rec.cleared_at = now
        fee_rec.cleared_date = cleared_date
        fee_rec.invoice_id = f"ADM-CLR-{student.id}-{int(now.timestamp())}"
    else:
        fee_rec = FeeRecord(
            student_id=student.id,
            fee_month="Initial Admission Balance",
            amount_due=admission_arrears,
            base_amount=admission_arrears,
            status="paid",
            payment_method=method,
            cleared_at=now,
            cleared_date=cleared_date,
            invoice_id=f"ADM-CLR-{student.id}-{int(now.timestamp())}",
        )
    session.add(fee_rec)

    # Add History Log
    log = HistoryLog(
        student_id=student.id,
        event_text=f"Initial Admission Balance of Rs. {admission_arrears} paid via {method} during Clearance."
    )
    session.add(log)
    session.add(student)
    session.commit()

    return {"message": f"Admission balance of Rs. {admission_arrears} cleared via {method}"}


@router.post("/student/{student_id}/issue")
def issue_certificate(
    student_id: int,
    body: CertificateIssueRequest,
    session: Session = Depends(get_session),
    _user: str = Depends(verify_admin),
):
    """
    Marks certificate(s) as issued on the student record.
    """
    student = session.get(Student, student_id)
    if not student:
        raise HTTPException(status_code=404, detail="Student not found")

    if not (student.stage == StageEnum.admitted or student.joined is True):
        raise HTTPException(status_code=409, detail="Student is not eligible for a certificate yet")
    # Server-side clearance check: the UI lock alone is not protection.
    clearance = get_clearance(student_id, session=session, _user=_user)
    if clearance.total_arrears > 0:
        raise HTTPException(
            status_code=409,
            detail=f"Certificate cannot be issued until dues of Rs.{clearance.total_arrears:,.2f} are cleared",
        )
    if body.leaving_date:
        try:
            datetime.strptime(body.leaving_date, "%Y-%m-%d")
        except ValueError:
            raise HTTPException(status_code=422, detail="leaving_date must be YYYY-MM-DD")

    # Validate cert_type
    allowed_cert_types = ("leaving", "character", "both")
    if body.cert_type not in allowed_cert_types:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid cert_type '{body.cert_type}'. Must be one of: {allowed_cert_types}"
        )

    # Merge with existing type
    existing = student.certificate_issued
    if existing and existing != body.cert_type:
        student.certificate_issued = "both"
    else:
        student.certificate_issued = body.cert_type

    student.certificate_issued_at = datetime.now(timezone.utc)
    if body.leaving_date:
        student.leaving_date = body.leaving_date
    if body.leaving_reason:
        student.leaving_reason = body.leaving_reason
    if body.conduct_remarks:
        student.conduct_remarks = body.conduct_remarks

    session.add(student)

    log = HistoryLog(
        student_id=student_id,
        event_text=f"{body.cert_type.title()} certificate issued on {datetime.now(timezone.utc).strftime('%Y-%m-%d')}."
    )
    session.add(log)
    session.commit()
    session.refresh(student)

    return {
        "message": f"{body.cert_type.title()} certificate issued successfully.",
        "certificate_issued": student.certificate_issued,
        "certificate_issued_at": student.certificate_issued_at
    }
