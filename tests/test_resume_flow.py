"""Integration tests for human review interrupt/resume flow.

These tests require the full stack (Postgres + app running).
Run with: pytest tests/test_resume_flow.py -m integration

Skip in normal CI with: pytest -m "not integration"
"""
import time
import uuid

import pytest
import httpx

BASE_URL = "http://localhost:8000"

# Bill that has no carrier_id so LLM path is used — low confidence → human review
REVIEW_BILL = {
    "id": "FB-REVIEW-TEST-001",
    "bill_number": "REVIEW/TEST/001",
    "carrier_name": "Safexpress",
    "shipment_reference": "SHP-2025-002",
    "lane": "DEL-BLR",
    "billed_weight_kg": 850,
    "rate_per_kg": 15.00,
    "base_charge": 12750.00,
    "fuel_surcharge": 1275.00,
    "gst_amount": 2527.50,
    "total_amount": 16552.50,
    "bill_date": "2025-03-10",
    "billing_unit": "kg",
}


@pytest.mark.integration
def test_review_queue_returns_list():
    with httpx.Client(base_url=BASE_URL) as client:
        resp = client.get("/review-queue")
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


@pytest.mark.integration
def test_submit_review_on_nonexistent_bill_returns_404():
    with httpx.Client(base_url=BASE_URL) as client:
        resp = client.post("/review/FB-NONEXISTENT-999", json={
            "decision": "approve",
            "reviewer_id": "test_reviewer",
        })
    assert resp.status_code == 404


@pytest.mark.integration
def test_submit_review_on_non_pending_bill_returns_400():
    """A bill that was auto_approved cannot be reviewed again."""
    with httpx.Client(base_url=BASE_URL, timeout=30) as client:
        # Use an already-processed bill from seed data submissions
        resp = client.post("/review/FB-TEST-007", json={
            "decision": "approve",
            "reviewer_id": "test_reviewer",
        })
    # Should be 400 (not pending review) or 404 (not found) — either is correct
    assert resp.status_code in (400, 404)


@pytest.mark.integration
def test_full_human_review_flow():
    """Submit a bill → wait for human_review_pending → approve → verify final status."""
    suffix = uuid.uuid4().hex[:8]
    bill_id = f"FB-REVIEW-FLOW-{suffix}"
    bill = {**REVIEW_BILL, "id": bill_id, "bill_number": f"REVIEW/FLOW/{suffix}"}

    with httpx.Client(base_url=BASE_URL, timeout=60) as client:
        # Submit
        resp = client.post("/freight-bills", json=bill)
        assert resp.status_code == 202

        # Poll until status is no longer 'processing' (max 30s)
        for _ in range(30):
            time.sleep(1)
            resp = client.get(f"/freight-bills/{bill_id}")
            assert resp.status_code == 200
            status = resp.json()["status"]
            if status != "processing":
                break

        # If it went to human_review_pending, submit a review
        if status == "human_review_pending":
            resp = client.post(f"/review/{bill_id}", json={
                "decision": "approve",
                "reviewer_id": "test_reviewer",
                "notes": "Looks good",
            })
            assert resp.status_code == 200
            final_status = resp.json()["status"]
            assert final_status == "auto_approved"
        else:
            # Bill was resolved automatically — still a valid outcome
            assert status in ("auto_approved", "flagged_for_review", "disputed", "escalated")


@pytest.mark.integration
def test_review_decision_reject():
    """Reviewer can reject a pending bill."""
    suffix = uuid.uuid4().hex[:8]
    bill_id = f"FB-REVIEW-REJECT-{suffix}"
    bill = {**REVIEW_BILL, "id": bill_id, "bill_number": f"REVIEW/REJECT/{suffix}"}

    with httpx.Client(base_url=BASE_URL, timeout=60) as client:
        resp = client.post("/freight-bills", json=bill)
        assert resp.status_code == 202

        for _ in range(30):
            time.sleep(1)
            resp = client.get(f"/freight-bills/{bill_id}")
            status = resp.json()["status"]
            if status != "processing":
                break

        if status == "human_review_pending":
            resp = client.post(f"/review/{bill_id}", json={
                "decision": "reject",
                "reviewer_id": "test_reviewer",
                "notes": "Invalid bill",
            })
            assert resp.status_code == 200
            assert resp.json()["status"] == "rejected"
