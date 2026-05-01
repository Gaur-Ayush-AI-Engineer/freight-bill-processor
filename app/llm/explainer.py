"""Generates human-readable decision explanations via OpenAI."""
from __future__ import annotations

import json

from app.llm.client import get_client


async def generate_decision_explanation(
    bill_number: str,
    carrier_name: str,
    total_amount: float,
    decision: str,
    confidence_score: float,
    confidence_breakdown: dict,
    validation_results: list[dict],
    contract_number: str | None,
    reviewer_notes: str | None,
) -> str:
    failed = [r for r in validation_results if not r.get("passed")]
    passed = [r for r in validation_results if r.get("passed")]
    failed_summary = "; ".join(f"{r['rule_name']}: {r['detail']}" for r in failed) or "None"
    passed_summary = ", ".join(r["rule_name"] for r in passed) or "None"

    prompt = (
        f"Bill: {bill_number} | Carrier: {carrier_name} | Amount: ₹{total_amount:,.2f}\n"
        f"Decision: {decision.upper()} | Confidence: {confidence_score:.0%}\n"
        f"Contract: {contract_number or 'not matched'}\n"
        f"Rules passed: {passed_summary}\n"
        f"Issues found: {failed_summary}\n"
        f"Score breakdown: {json.dumps(confidence_breakdown)}\n"
        + (f"Reviewer notes: {reviewer_notes}\n" if reviewer_notes else "")
        + "\nWrite a concise professional explanation (max 120 words) for the freight auditor. "
          "Be factual, not accusatory. Reference specific figures where relevant."
    )
    client = get_client()
    response = await client.chat.completions.create(
        model="gpt-4o-mini",
        max_tokens=300,
        messages=[
            {"role": "system", "content": "You are a freight bill auditing assistant. Write clear, professional explanations for ops teams."},
            {"role": "user", "content": prompt},
        ],
    )
    return response.choices[0].message.content.strip()
