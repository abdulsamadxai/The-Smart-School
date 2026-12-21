"""End-to-end API tests against a disposable PostgreSQL database.

Run from backend/ with TEST_DATABASE_URL pointing at an EMPTY,
throwaway PostgreSQL database (never the live Supabase database):
  TEST_DATABASE_URL=postgresql+psycopg2://... python -m pytest tests -q
Without TEST_DATABASE_URL the module is skipped.
"""
import os
import sys

import pytest

_test_url = os.getenv("TEST_DATABASE_URL", "").strip()
if not _test_url:
    pytest.skip(
        "TEST_DATABASE_URL not set; API tests need a disposable PostgreSQL database",
        allow_module_level=True,
    )

# Must be set before importing the app: database.py reads DATABASE_URL
# and auth.py reads credentials at import time.
os.environ["DATABASE_URL"] = _test_url
os.environ["ADMIN_USERNAME"] = "admin"
os.environ["ADMIN_PASSWORD"] = "admin-test-pass"
os.environ["DIRECTOR_USERNAME"] = "director"
os.environ["DIRECTOR_PASSWORD"] = "director-test-pass"
os.environ.pop("ENVIRONMENT", None)

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from fastapi.testclient import TestClient  # noqa: E402
from main import app  # noqa: E402

ADMIN = ("admin", "admin-test-pass")
DIRECTOR = ("director", "director-test-pass")


def client():
    return TestClient(app)


def test_full_school_flow():
    with client() as c:
        # Auth: roles, wrong password, and Director read-only operational access.
        assert c.get("/fees/me", auth=ADMIN).json() == {"role": "admin"}
        assert c.get("/fees/me", auth=DIRECTOR).json() == {"role": "director"}
        assert c.get("/fees/me", auth=("admin", "wrong")).status_code == 401
        for path in (
            "/students", "/criteria", "/dashboard/stats",
            "/fees/records?month=December%202026", "/certificates/stats",
            "/certificates/search", "/fees/daily-slips",
        ):
            assert c.get(path, auth=DIRECTOR).status_code == 200, path
        assert c.get("/director/stats", auth=ADMIN).status_code == 403

        # Criteria
        r = c.post("/criteria", auth=ADMIN, json={
            "class_name": "Grade 1", "min_age_years": 5, "max_age_years": 8,
        })
        assert r.status_code == 201, r.text
        criterion_id = r.json()["id"]
        assert c.post("/criteria", auth=ADMIN, json={
            "class_name": "Grade 1", "min_age_years": 5, "max_age_years": 8,
        }).status_code == 409
        r = c.put(f"/criteria/{criterion_id}", auth=ADMIN, json={
            "class_name": "Grade 1", "min_age_years": 5, "max_age_years": 9,
        })
        assert r.status_code == 200 and r.json()["max_age_years"] == 9

        # Director is read-only: every mutation type is Admin-only.
        assert c.post("/criteria", auth=DIRECTOR, json={
            "class_name": "Grade 2", "min_age_years": 6, "max_age_years": 10,
        }).status_code == 403
        assert c.put(f"/criteria/{criterion_id}", auth=DIRECTOR, json={
            "class_name": "Grade 1", "min_age_years": 5, "max_age_years": 10,
        }).status_code == 403
        assert c.delete(f"/criteria/{criterion_id}", auth=DIRECTOR).status_code == 403
        assert c.post("/students", auth=DIRECTOR, json={
            "name": "Director Student", "class_applied_for": "Grade 1",
            "date_of_birth": "2020-01-15",
        }).status_code == 403

        # Student pipeline: register -> test -> score -> admit -> join.
        r = c.post("/students", auth=ADMIN, json={
            "name": "Test Student",
            "class_applied_for": "Grade 1",
            "date_of_birth": "2020-01-15",
            "father_contact_number": "03000000000",
            "mother_contact_number": "",
            "parent_relation": "Father",
            "parent_name": "Test Father",
        })
        assert r.status_code == 201, r.text
        student = r.json()
        sid = student["id"]
        assert student["stage"] == "criteria_passed"

        # Duplicate registration is rejected.
        assert c.post("/students", auth=ADMIN, json={
            "name": "Test Student", "class_applied_for": "Grade 1",
            "date_of_birth": "2020-01-15",
        }).status_code == 409

        assert c.patch(f"/students/{sid}/schedule-test", auth=ADMIN, json={
            "test_date": "2026-12-20", "test_time": "10:00",
        }).status_code == 200
        assert c.patch(f"/students/{sid}/enter-score", auth=ADMIN, json={
            "score_total_obtained": 80, "score_total_possible": 100,
            "score_subjects": [{"subject": "English", "obtained": 40, "total": 50}],
        }).status_code == 200
        r = c.patch(f"/students/{sid}/decide", auth=ADMIN, json={"decision": "admitted"})
        assert r.status_code == 200 and r.json()["gr_number"]
        assert c.patch(f"/students/{sid}/confirm-joining", auth=ADMIN, json={
            "joined": True,
        }).status_code == 200

        assert c.get(f"/students/{sid}", auth=DIRECTOR).status_code == 200
        assert c.get(f"/fees/students/{sid}/arrears", params={"current_month": "December 2026"}, auth=DIRECTOR).status_code == 200
        assert c.get(f"/fees/students/{sid}/fee-history", auth=DIRECTOR).status_code == 200
        assert c.get(f"/certificates/student/{sid}/clearance", auth=DIRECTOR).status_code == 200
        for method, path, kwargs in (
            ("patch", f"/students/{sid}/schedule-test", {"json": {"test_date": "2026-12-21", "test_time": "11:00"}}),
            ("patch", f"/students/{sid}/enter-score", {"json": {"score_total_obtained": 1, "score_total_possible": 100}}),
            ("patch", f"/students/{sid}/decide", {"json": {"decision": "rejected"}}),
            ("patch", f"/students/{sid}/confirm-joining", {"json": {"joined": False}}),
            ("patch", f"/students/{sid}/save-challan", {"json": {"monthly_fee": 1}}),
            ("delete", f"/students/{sid}", {}),
            ("post", "/students/promote-all", {}),
            ("post", "/fees/initialize?month=December%202026&amount=5000", {}),
            ("post", "/fees/batch-save", {"json": [{"student_id": sid, "fee_month": "January 2027", "amount_due": 5000, "base_amount": 5000}]}),
            ("post", "/fees/daily-slips/record-print", {"json": {"slip_date": "2026-12-14", "payment_method": "Cash"}}),
            ("post", f"/certificates/student/{sid}/pay-admission?method=Cash", {}),
            ("post", f"/certificates/student/{sid}/issue", {"json": {"cert_type": "leaving"}}),
        ):
            response = getattr(c, method)(path, auth=DIRECTOR, **kwargs)
            assert response.status_code == 403, (method, path, response.text)

        detail = c.get(f"/students/{sid}", auth=ADMIN).json()
        assert len(detail["history_logs"]) >= 5

        # Admission challan saved on the student.
        r = c.patch(f"/students/{sid}/save-challan", auth=ADMIN, json={
            "monthly_fee": 5000, "scholarship_pct": 0, "sibling_discount_pct": 0,
            "orphan_discount_pct": 0, "admission_fee": 10000,
            "admission_scholarship_pct": 0, "annual_fee": 2000, "security": 3000,
            "security_scholarship_pct": 0, "other_dues": 0, "amount_paid": 15000,
        })
        assert r.status_code == 200, r.text
        # Admission total = 5000 + 10000 + 2000 + 3000 = 20000, paid 15000.
        arrears = c.get(
            f"/fees/students/{sid}/arrears",
            params={"current_month": "December 2026"}, auth=ADMIN,
        ).json()
        assert arrears["admission_arrears"] == 5000

        # Past due date is rejected; today/future is accepted.
        r = c.post("/fees/batch-save", auth=ADMIN, json=[{
            "student_id": sid, "fee_month": "November 2026",
            "amount_due": 5000, "base_amount": 5000,
            "arrears_amount": 0, "admission_amount": 0,
            "due_date": "2020-01-01",
        }])
        assert r.status_code == 422, r.text
        assert "past" in r.json()["detail"]

        # November fee unpaid, then December challan consolidates it.
        r = c.post("/fees/batch-save", auth=ADMIN, json=[{
            "student_id": sid, "fee_month": "November 2026",
            "amount_due": 5000, "base_amount": 5000,
            "arrears_amount": 0, "admission_amount": 0,
            "due_date": "2099-01-10",
        }])
        assert r.status_code == 200, r.text

        arrears = c.get(
            f"/fees/students/{sid}/arrears",
            params={"current_month": "December 2026"}, auth=ADMIN,
        ).json()
        assert arrears["monthly_arrears"] == 5000
        assert arrears["arrears_amount"] == 10000

        r = c.post("/fees/batch-save", auth=ADMIN, json=[{
            "student_id": sid, "fee_month": "December 2026",
            "amount_due": 15000, "base_amount": 5000,
            "arrears_amount": 5000, "admission_amount": 5000,
        }])
        assert r.status_code == 200, r.text

        history = c.get(f"/fees/students/{sid}/fee-history", auth=ADMIN).json()
        by_month = {h["fee_month"]: h for h in history}
        assert by_month["November 2026"]["status"] == "superseded"
        december = by_month["December 2026"]
        assert december["status"] == "unpaid"
        assert december["admission_amount"] == 5000

        # Certificate blocked while dues exist.
        assert c.post(f"/certificates/student/{sid}/issue", auth=ADMIN, json={
            "cert_type": "leaving",
        }).status_code == 409

        assert c.put(
            f"/fees/records/{december['id']}/toggle-status",
            params={"payment_method": "Cash"}, auth=DIRECTOR,
        ).status_code == 403

        # Paying without Cash/Bank is rejected; with Cash it stores.
        assert c.put(
            f"/fees/records/{december['id']}/toggle-status", auth=ADMIN
        ).status_code == 422
        r = c.put(
            f"/fees/records/{december['id']}/toggle-status",
            params={"payment_method": "Cash", "cleared_date": "2026-12-14"},
            auth=ADMIN,
        )
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "paid"
        assert r.json()["payment_method"] == "Cash"
        assert r.json()["cleared_date"] == "2026-12-14"

        # Admission balance was collected inside the challan: clearance
        # must now be zero, not charge the 5000 again.
        clearance = c.get(f"/certificates/student/{sid}/clearance", auth=DIRECTOR).json()
        assert clearance["total_arrears"] == 0, clearance
        assert c.get("/fees/records", params={"month": "December 2026"}, auth=DIRECTOR).status_code == 200

        # Daily slip totals are calculated by the server.
        r = c.post("/fees/daily-slips/record-print", auth=ADMIN, json={
            "slip_date": "2026-12-14", "payment_method": "Cash",
            "total_amount": 1, "record_count": 99,
        })
        assert r.status_code == 200, r.text
        assert r.json()["total_amount"] == 15000
        assert r.json()["record_count"] == 1

        # Director sees the same totals and slip status.
        stats = c.get(
            "/director/stats", params={"date": "2026-12-14"}, auth=DIRECTOR
        ).json()
        assert stats["daily_cash"]["total"] == 15000
        assert stats["daily_cash"]["count"] == 1
        assert stats["daily_cash"]["slip_printed"] is True
        assert stats["daily_bank"]["total"] == 0

        # Certificate now issues and persists.
        r = c.post(f"/certificates/student/{sid}/issue", auth=ADMIN, json={
            "cert_type": "both", "leaving_date": "2026-12-14",
            "leaving_reason": "Transfer", "conduct_remarks": "Good",
        })
        assert r.status_code == 200, r.text
        clearance = c.get(f"/certificates/student/{sid}/clearance", auth=ADMIN).json()
        assert clearance["certificate_issued"] == "both"
        # Total issued counts certificates: "both" is leaving + character.
        cert_stats = c.get("/certificates/stats", auth=ADMIN).json()
        assert cert_stats["leaving_issued"] >= 1
        assert cert_stats["certificates_issued"] == (
            cert_stats["leaving_issued"] + cert_stats["character_issued"]
        )

        # Dashboard, export, promote.
        dash = c.get("/dashboard/stats", auth=DIRECTOR).json()
        assert dash["total"] == 1
        assert dash["by_stage"]["admitted"] == 1

        export = c.get("/students/export/csv", auth=DIRECTOR)
        assert export.status_code == 200
        assert "Test Student" in export.text

        r = c.post("/students/promote-all", auth=ADMIN)
        assert r.status_code == 200 and r.json()["promoted"] == 1
        promoted = c.get(f"/students/{sid}", auth=ADMIN).json()
        assert promoted["class_enrolled"] == "Grade 2"


def test_batch_save_rejects_unknown_student_and_bad_components():
    with client() as c:
        assert c.post("/fees/batch-save", auth=ADMIN, json=[{
            "student_id": 999999, "fee_month": "December 2026",
            "amount_due": 100, "base_amount": 100,
        }]).status_code == 422
        students = c.get("/students", auth=ADMIN).json()
        if students:
            sid = students[0]["id"]
            assert c.post("/fees/batch-save", auth=ADMIN, json=[{
                "student_id": sid, "fee_month": "January 2027",
                "amount_due": 100, "base_amount": 50,
                "arrears_amount": 0, "admission_amount": 0,
            }]).status_code == 422


def test_admission_component_survives_second_month_roll():
    """Regression: Dec challan (base+admission) unpaid, Jan challan rolls
    it forward. Paying Jan must credit the admission balance once, so
    certificate clearance is zero without a separate admission payment."""
    with client() as c:
        r = c.post("/students", auth=ADMIN, json={
            "name": "Roll Forward Student", "class_applied_for": "Grade 1",
            "date_of_birth": "2019-06-15", "parent_relation": "Father",
            "parent_name": "Roll Father", "father_contact_number": "0300-9999999",
        })
        assert r.status_code == 201, r.text
        sid = r.json()["id"]
        c.patch(f"/students/{sid}/schedule-test", auth=ADMIN,
                json={"test_date": "2026-12-20", "test_time": "10:00"})
        c.patch(f"/students/{sid}/enter-score", auth=ADMIN, json={
            "score_total_obtained": 90, "score_total_possible": 100})
        c.patch(f"/students/{sid}/decide", auth=ADMIN, json={"decision": "admitted"})
        c.patch(f"/students/{sid}/confirm-joining", auth=ADMIN,
                json={"joined": True, "not_joined_reason": None})
        # Admission challan total 22000 (5000 monthly + 10000 admission
        # + 5000 security + 2000 annual), nothing paid yet.
        r = c.patch(f"/students/{sid}/save-challan", auth=ADMIN, json={
            "monthly_fee": 5000, "scholarship_pct": 0, "sibling_discount_pct": 0,
            "orphan_discount_pct": 0, "admission_fee": 10000,
            "admission_scholarship_pct": 0, "security": 5000,
            "security_scholarship_pct": 0, "annual_fee": 2000,
            "other_dues": 0, "amount_paid": 0})
        assert r.status_code == 200, r.text

        arrears = c.get(f"/fees/students/{sid}/arrears",
                        params={"current_month": "December 2026"}, auth=ADMIN).json()
        assert arrears["monthly_arrears"] == 0
        assert arrears["admission_arrears"] == 22000

        r = c.post("/fees/batch-save", auth=ADMIN, json=[{
            "student_id": sid, "fee_month": "December 2026",
            "amount_due": 27000, "base_amount": 5000,
            "arrears_amount": 0, "admission_amount": 22000}])
        assert r.status_code == 200, r.text

        # January arrears must keep the split: 5000 monthly + 22000 admission.
        arrears = c.get(f"/fees/students/{sid}/arrears",
                        params={"current_month": "January 2027"}, auth=ADMIN).json()
        assert arrears["monthly_arrears"] == 5000, arrears
        assert arrears["admission_arrears"] == 22000, arrears
        assert arrears["arrears_amount"] == 27000

        r = c.post("/fees/batch-save", auth=ADMIN, json=[{
            "student_id": sid, "fee_month": "January 2027",
            "amount_due": 32000, "base_amount": 5000,
            "arrears_amount": arrears["monthly_arrears"],
            "admission_amount": arrears["admission_arrears"]}])
        assert r.status_code == 200, r.text

        history = c.get(f"/fees/students/{sid}/fee-history", auth=ADMIN).json()
        by_month = {h["fee_month"]: h for h in history}
        assert by_month["December 2026"]["status"] == "superseded"
        january = by_month["January 2027"]
        assert january["admission_amount"] == 22000
        assert january["arrears_amount"] == 5000

        r = c.put(f"/fees/records/{january['id']}/toggle-status",
                  params={"payment_method": "Bank"}, auth=ADMIN)
        assert r.status_code == 200, r.text

        clearance = c.get(f"/certificates/student/{sid}/clearance", auth=ADMIN).json()
        assert clearance["total_arrears"] == 0, clearance
        # Receipt amount stays exactly as entered (0), even though the
        # admission balance was later collected via the monthly challan.
        detail = c.get(f"/students/{sid}", auth=ADMIN).json()
        assert detail["challan_amount_paid"] == 0
        # Re-confirming joining adds no duplicate history event.
        before = len(detail["history_logs"])
        assert c.patch(f"/students/{sid}/confirm-joining", auth=ADMIN,
                       json={"joined": True, "not_joined_reason": None}).status_code == 200
        after = c.get(f"/students/{sid}", auth=ADMIN).json()
        assert len(after["history_logs"]) == before


def test_superseded_hidden_and_cleanup_paths():
    """Live Admin regressions: superseded December record must not appear
    as an actionable unpaid invoice, regenerating it must not revive it,
    and delete criteria / delete student cleanup must work."""
    with client() as c:
        # Criteria delete cleanup.
        r = c.post("/criteria", auth=ADMIN, json={
            "class_name": "Delete Me Class", "min_age_years": 5, "max_age_years": 8,
        })
        assert r.status_code == 201, r.text
        cid = r.json()["id"]
        assert c.delete(f"/criteria/{cid}", auth=ADMIN).status_code == 204
        assert all(x["id"] != cid for x in c.get("/criteria", auth=ADMIN).json())

        # Student with Dec Rs.100 rolled into Jan, Jan paid.
        r = c.post("/students", auth=ADMIN, json={
            "name": "Cleanup Student", "class_applied_for": "Grade 1",
            "date_of_birth": "2019-01-15", "parent_relation": "Father",
            "parent_name": "Cleanup Father", "father_contact_number": "0300-1111111",
        })
        assert r.status_code == 201, r.text
        sid = r.json()["id"]
        c.patch(f"/students/{sid}/schedule-test", auth=ADMIN,
                json={"test_date": "2026-12-20", "test_time": "10:00"})
        c.patch(f"/students/{sid}/enter-score", auth=ADMIN, json={
            "score_total_obtained": 80, "score_total_possible": 100})
        c.patch(f"/students/{sid}/decide", auth=ADMIN, json={"decision": "admitted"})
        c.patch(f"/students/{sid}/confirm-joining", auth=ADMIN,
                json={"joined": True, "not_joined_reason": None})
        assert c.post("/fees/batch-save", auth=ADMIN, json=[{
            "student_id": sid, "fee_month": "December 2026",
            "amount_due": 100, "base_amount": 100,
            "arrears_amount": 0, "admission_amount": 0}]).status_code == 200
        assert c.post("/fees/batch-save", auth=ADMIN, json=[{
            "student_id": sid, "fee_month": "January 2027",
            "amount_due": 200, "base_amount": 100,
            "arrears_amount": 100, "admission_amount": 0}]).status_code == 200

        # December list excludes the superseded row by default.
        dec = c.get("/fees/records", params={"month": "December 2026"}, auth=ADMIN).json()
        assert all(x["student_id"] != sid for x in dec), dec
        dec_all = c.get("/fees/records", params={
            "month": "December 2026", "include_superseded": True}, auth=ADMIN).json()
        mine = [x for x in dec_all if x["student_id"] == sid]
        assert len(mine) == 1 and mine[0]["status"] == "superseded"
        # Toggle on superseded is a clear 409, not a generic failure.
        r = c.put(f"/fees/records/{mine[0]['id']}/toggle-status",
                  params={"payment_method": "Cash"}, auth=ADMIN)
        assert r.status_code == 409
        assert "later challan" in r.json()["detail"]
        # Regenerating December must not revive the superseded row.
        r = c.post("/fees/batch-save", auth=ADMIN, json=[{
            "student_id": sid, "fee_month": "December 2026",
            "amount_due": 100, "base_amount": 100,
            "arrears_amount": 0, "admission_amount": 0}])
        assert r.status_code == 200 and r.json()["skipped_superseded"] == 1, r.text

        jan = [x for x in c.get("/fees/records", params={"month": "January 2027"}, auth=ADMIN).json()
               if x["student_id"] == sid][0]
        assert c.put(f"/fees/records/{jan['id']}/toggle-status",
                     params={"payment_method": "Cash"}, auth=ADMIN).status_code == 200

        # Delete student cascades fee records and history.
        assert c.delete(f"/students/{sid}", auth=ADMIN).status_code == 200
        assert c.get(f"/students/{sid}", auth=ADMIN).status_code == 404
        assert c.get(f"/fees/students/{sid}/fee-history", auth=ADMIN).status_code == 404
        remaining = c.get("/fees/records", params={"include_superseded": True}, auth=ADMIN).json()
        assert all(x["student_id"] != sid for x in remaining)
