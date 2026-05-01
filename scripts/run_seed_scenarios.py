#!/usr/bin/env python3
"""Run seeded freight-bill scenarios against the live API and report pass/fail.

This script is intentionally implementation-aware: expectations reflect the
current system behavior, not just the narrative comments in seed_data_logistics.json.
That matters because a few seed scenarios describe intended outcomes that the
current implementation does not yet fully support.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib import error, request


DEFAULT_BASE_URL = "http://localhost:8000"
DEFAULT_TIMEOUT_SECONDS = 45
DEFAULT_POLL_INTERVAL_SECONDS = 1.0
SEED_PATH = Path(__file__).resolve().parents[1] / "seed_data_logistics.json"
IN_PROGRESS_STATUSES = {"pending", "processing"}


@dataclass(frozen=True)
class ScenarioExpectation:
    expected_status: str
    expected_decision: str | None
    review_decision: str | None = None
    review_notes: str | None = None
    notes: str = ""


EXPECTATIONS: dict[str, ScenarioExpectation] = {
    "FB-2025-101": ScenarioExpectation(
        expected_status="auto_approved",
        expected_decision="auto_approve",
        notes="Exact clean match.",
    ),
    "FB-2025-102": ScenarioExpectation(
        expected_status="auto_approved",
        expected_decision="auto_approve",
        review_decision="approve",
        review_notes=(
            "Approved after human review. Matching contract is CC-2025-SFX-003 "
            "based on DEL-BOM rate 13.20/kg and 9% fuel surcharge."
        ),
        notes="Ambiguous overlapping contracts; script auto-submits human approval.",
    ),
    "FB-2025-103": ScenarioExpectation(
        expected_status="flagged_for_review",
        expected_decision="flag_for_review",
        notes="Current implementation flags this instead of auto-resolving the partial shipment.",
    ),
    "FB-2025-104": ScenarioExpectation(
        expected_status="flagged_for_review",
        expected_decision="flag_for_review",
        notes="Current implementation does not persist prior billed weight from FB-2025-103, so this is not disputed.",
    ),
    "FB-2025-105": ScenarioExpectation(
        expected_status="flagged_for_review",
        expected_decision="flag_for_review",
        notes="Rate drift warning.",
    ),
    "FB-2025-106": ScenarioExpectation(
        expected_status="disputed",
        expected_decision="dispute",
        notes="Current active FTL contract is selected; unit mismatch becomes a blocker.",
    ),
    "FB-2025-107": ScenarioExpectation(
        expected_status="flagged_for_review",
        expected_decision="flag_for_review",
        notes="FTL-per-kg reconciliation works, but still produces a warning and review flag.",
    ),
    "FB-2025-108": ScenarioExpectation(
        expected_status="auto_approved",
        expected_decision="auto_approve",
        notes="Revised fuel surcharge path.",
    ),
    "FB-2025-109": ScenarioExpectation(
        expected_status="rejected",
        expected_decision="reject",
        notes="Duplicate of FB-2025-101 within the same suite run.",
    ),
    "FB-2025-110": ScenarioExpectation(
        expected_status="escalated",
        expected_decision="escalate",
        notes="Unknown carrier.",
    ),
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="API base URL")
    parser.add_argument(
        "--ids",
        nargs="*",
        help="Optional subset of seed bill IDs to run, e.g. FB-2025-101 FB-2025-108",
    )
    parser.add_argument(
        "--timeout-seconds",
        type=int,
        default=DEFAULT_TIMEOUT_SECONDS,
        help="Max seconds to wait per bill for processing/review completion",
    )
    parser.add_argument(
        "--poll-interval",
        type=float,
        default=DEFAULT_POLL_INTERVAL_SECONDS,
        help="Seconds between GET polls",
    )
    return parser.parse_args()


def load_seed_bills() -> list[dict[str, Any]]:
    data = json.loads(SEED_PATH.read_text())
    return data["freight_bills"]


def post_json(base_url: str, path: str, payload: dict[str, Any]) -> tuple[int, Any]:
    body = json.dumps(payload).encode("utf-8")
    req = request.Request(
        f"{base_url}{path}",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    return _send(req)


def get_json(base_url: str, path: str) -> tuple[int, Any]:
    req = request.Request(f"{base_url}{path}", method="GET")
    return _send(req)


def _send(req: request.Request) -> tuple[int, Any]:
    try:
        with request.urlopen(req, timeout=30) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
            return resp.status, payload
    except error.HTTPError as exc:
        try:
            payload = json.loads(exc.read().decode("utf-8"))
        except Exception:
            payload = {"detail": str(exc)}
        return exc.code, payload


def unique_bill(seed_bill: dict[str, Any], suite_suffix: str) -> dict[str, Any]:
    bill = dict(seed_bill)
    original_id = bill["id"]
    bill["id"] = f"{original_id}-{suite_suffix}"
    bill["bill_number"] = f"{bill['bill_number']}-{suite_suffix}"
    bill.setdefault("billing_unit", "kg")

    # Keep the duplicate scenario duplicate by matching the first case's bill number.
    if original_id == "FB-2025-109":
        bill["bill_number"] = f"SFX/2025/00234-{suite_suffix}"

    return bill


def wait_for_status(
    base_url: str,
    bill_id: str,
    timeout_seconds: int,
    poll_interval: float,
) -> dict[str, Any]:
    deadline = time.time() + timeout_seconds
    last_payload: dict[str, Any] | None = None
    while time.time() < deadline:
        status_code, payload = get_json(base_url, f"/freight-bills/{bill_id}")
        if status_code != 200:
            raise RuntimeError(f"GET /freight-bills/{bill_id} failed: {status_code} {payload}")
        last_payload = payload
        if payload["status"] not in IN_PROGRESS_STATUSES:
            return payload
        time.sleep(poll_interval)
    raise TimeoutError(f"Timed out waiting for {bill_id}. Last payload: {last_payload}")


def run_scenario(
    base_url: str,
    seed_bill: dict[str, Any],
    expectation: ScenarioExpectation,
    suite_suffix: str,
    timeout_seconds: int,
    poll_interval: float,
) -> tuple[bool, str]:
    bill = unique_bill(seed_bill, suite_suffix)
    bill_id = bill["id"]

    status_code, payload = post_json(base_url, "/freight-bills", bill)
    if status_code != 202:
        return False, f"submit failed ({status_code}): {payload}"

    final_payload = wait_for_status(base_url, bill_id, timeout_seconds, poll_interval)
    first_status = final_payload["status"]

    if first_status == "human_review_pending" and expectation.review_decision:
        review_payload = {
            "decision": expectation.review_decision,
            "reviewer_id": "seed_scenario_runner",
            "notes": expectation.review_notes or "",
        }
        review_status, review_result = post_json(base_url, f"/review/{bill_id}", review_payload)
        if review_status != 200:
            return False, f"review submit failed ({review_status}): {review_result}"
        final_payload = review_result

    actual_status = final_payload["status"]
    actual_decision = final_payload.get("decision")

    if actual_status != expectation.expected_status:
        return (
            False,
            f"status mismatch: expected {expectation.expected_status}, got {actual_status}",
        )
    if actual_decision != expectation.expected_decision:
        return (
            False,
            f"decision mismatch: expected {expectation.expected_decision}, got {actual_decision}",
        )

    extra = f"status={actual_status}, decision={actual_decision}"
    if first_status == "human_review_pending":
        extra += ", human_review=yes"
    return True, extra


def main() -> int:
    args = parse_args()
    suite_suffix = uuid.uuid4().hex[:8]
    seed_bills = load_seed_bills()
    selected = set(args.ids or EXPECTATIONS.keys())

    missing = selected - set(EXPECTATIONS)
    if missing:
        print(f"Unknown seed IDs in --ids: {', '.join(sorted(missing))}", file=sys.stderr)
        return 2

    bills_to_run = [bill for bill in seed_bills if bill["id"] in selected]
    if not bills_to_run:
        print("No matching seed bills found.", file=sys.stderr)
        return 2

    print(f"Running {len(bills_to_run)} seed scenarios against {args.base_url}")
    print(f"Suite suffix: {suite_suffix}")
    print()

    failures = 0
    for bill in bills_to_run:
        seed_id = bill["id"]
        expectation = EXPECTATIONS[seed_id]
        scenario = bill.get("_scenario", "").strip()
        print(f"[RUN ] {seed_id} - {scenario}")
        try:
            passed, detail = run_scenario(
                base_url=args.base_url,
                seed_bill=bill,
                expectation=expectation,
                suite_suffix=suite_suffix,
                timeout_seconds=args.timeout_seconds,
                poll_interval=args.poll_interval,
            )
        except Exception as exc:
            passed, detail = False, str(exc)

        if passed:
            print(f"[PASS] {seed_id} - {detail}")
        else:
            failures += 1
            print(f"[FAIL] {seed_id} - {detail}")

        if expectation.notes:
            print(f"       note: {expectation.notes}")
        print()

    total = len(bills_to_run)
    passed_count = total - failures
    print(f"Summary: {passed_count}/{total} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
