"""LangGraph node functions for the freight bill processing agent."""
from __future__ import annotations

import logging
import uuid
from datetime import date

from langgraph.types import interrupt
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.state import AgentState
from app.graph.store import graph_store
from app.graph import traversal
from app.llm.explainer import generate_decision_explanation
from app.llm.normalizer import normalize_carrier_name
from app.models.carrier import Carrier
from app.models.contract import CarrierContract
from app.models.freight_bill import BilledWeightLedger, FreightBill
from app.models.review_event import ReviewEvent
from app.models.shipment import Shipment
from app.validation.engine import ValidationEngine
from app.validation.scoring import ConfidenceScorer

logger = logging.getLogger(__name__)

_validation_engine = ValidationEngine()
_scorer = ConfidenceScorer()


def _to_dict(vr_list) -> list[dict]:
    return [{"rule_name": r.rule_name, "passed": r.passed, "severity": r.severity,
             "detail": r.detail, "evidence": r.evidence} for r in vr_list]


def _json_safe(obj):
    """Recursively convert date/datetime objects to ISO strings for JSONB storage."""
    if isinstance(obj, dict):
        return {k: _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_json_safe(i) for i in obj]
    if isinstance(obj, (date,)):
        return obj.isoformat()
    return obj


async def normalize_carrier(state: AgentState, db: AsyncSession) -> dict:
    bill = state["freight_bill_raw"]
    raw_name = bill.get("carrier_name", "")
    carrier_external_id = bill.get("carrier_external_id")

    carriers = (await db.scalars(select(Carrier))).all()
    known = [{"canonical_name": c.canonical_name, "external_id": c.external_id,
               "aliases": c.aliases or [], "db_id": str(c.id)} for c in carriers]

    # If the external carrier code is known directly, use it.
    if carrier_external_id:
        for c in known:
            if c["external_id"] == carrier_external_id:
                return {
                    "carrier_canonical": c["canonical_name"],
                    "carrier_external_id": c["external_id"],
                    "carrier_db_id": c["db_id"],
                    "llm_normalization_used": False,
                    "known_carriers": known,
                    "processing_stage": "carrier_normalized",
                }

    matched, llm_used = await normalize_carrier_name(raw_name, known)
    if matched:
        return {
            "carrier_canonical": matched["canonical_name"],
            "carrier_external_id": matched["external_id"],
            "carrier_db_id": matched["db_id"],
            "llm_normalization_used": llm_used,
            "known_carriers": known,
            "processing_stage": "carrier_normalized",
        }

    # Unknown carrier — send to human review
    return {
        "carrier_canonical": None,
        "carrier_external_id": None,
        "carrier_db_id": None,
        "llm_normalization_used": True,
        "known_carriers": known,
        "requires_human_review": True,
        "human_review_reason": f"Unknown carrier: '{raw_name}' — no match found in system",
        "processing_stage": "carrier_unknown",
    }


async def check_duplicate(state: AgentState, db: AsyncSession) -> dict:
    bill = state["freight_bill_raw"]
    bill_number = bill.get("bill_number", "")
    carrier_db_id = state.get("carrier_db_id")
    current_external_id = state.get("freight_bill_id")

    stmt = select(FreightBill).where(
        FreightBill.bill_number == bill_number,
        FreightBill.status.notin_(["rejected"]),
    )
    if carrier_db_id:
        stmt = stmt.where(FreightBill.carrier_id == uuid.UUID(carrier_db_id))
    if current_external_id:
        stmt = stmt.where(FreightBill.external_id != current_external_id)

    dupes = (await db.scalars(stmt)).all()
    if dupes:
        ids = [str(d.id) for d in dupes]
        return {
            "decision": "reject",
            "decision_reason": f"Duplicate bill: '{bill_number}' already submitted as {ids[0]}",
            "processing_stage": "duplicate_detected",
            "validation_results": _to_dict([]),
            "prior_bill_ids": ids,
        }
    return {"prior_bill_ids": [], "processing_stage": "duplicate_checked"}


async def resolve_entities(state: AgentState, db: AsyncSession) -> dict:
    bill = state["freight_bill_raw"]
    carrier_ext_id = state.get("carrier_external_id")
    lane_code = bill.get("lane", "")
    bill_date_raw = bill.get("bill_date")
    bill_date = date.fromisoformat(bill_date_raw) if isinstance(bill_date_raw, str) else bill_date_raw

    g = graph_store.get()

    contracts = traversal.find_contracts_for_lane(g, carrier_ext_id, lane_code, bill_date) if carrier_ext_id else []

    shipment = None
    bols = []
    prior_billed_sum = 0.0
    if bill.get("shipment_reference"):
        shipment = traversal.find_shipment_by_ref(g, bill["shipment_reference"])
        if shipment:
            bols = traversal.find_bols_for_shipment(g, bill["shipment_reference"])
            result = await db.scalar(
                select(func.coalesce(func.sum(BilledWeightLedger.weight_kg), 0))
                .where(BilledWeightLedger.shipment_id == text(f"'{shipment['db_id']}'::uuid"))
            )
            prior_billed_sum = float(result or 0)

    return {
        "matched_contracts": contracts,
        "matched_shipment": shipment,
        "matched_bols": bols,
        "prior_billed_sum": prior_billed_sum,
        "processing_stage": "entities_resolved",
    }


async def select_contract(state: AgentState) -> dict:
    contracts = state.get("matched_contracts", [])
    bill = state["freight_bill_raw"]
    lane_code = bill.get("lane", "")

    if len(contracts) == 0:
        g = graph_store.get()
        carrier_ext_id = state.get("carrier_external_id")
        all_contracts = traversal.find_all_contracts_for_carrier(g, carrier_ext_id or "", lane_code)
        if all_contracts:
            return {
                "decision": "dispute",
                "decision_reason": f"No active contract found for carrier on lane {lane_code} — {len(all_contracts)} expired contract(s) found",
                "evidence_chain": [{"type": "expired_contracts", "contracts": all_contracts}],
                "processing_stage": "no_active_contract",
            }
        return {
            "requires_human_review": True,
            "human_review_reason": f"No contract found for carrier on lane {lane_code}",
            "evidence_chain": [],
            "processing_stage": "no_contract",
        }

    if len(contracts) == 1:
        return {
            "selected_contract": contracts[0],
            "requires_human_review": False,
            "processing_stage": "contract_selected",
        }

    # Multiple overlapping contracts
    return {
        "selected_contract": None,
        "requires_human_review": True,
        "human_review_reason": f"Multiple overlapping contracts ({len(contracts)}) found for {lane_code} on bill date — human must select applicable contract",
        "evidence_chain": [{"type": "overlapping_contracts", "candidates": contracts}],
        "processing_stage": "ambiguous_contracts",
    }


async def run_validation(state: AgentState, db: AsyncSession) -> dict:
    bill = state["freight_bill_raw"]
    contract = state.get("selected_contract")
    shipment = state.get("matched_shipment")
    prior_bill_ids = state.get("prior_bill_ids", [])
    prior_billed_sum = state.get("prior_billed_sum", 0.0)

    results = _validation_engine.run(bill, contract, shipment, prior_bill_ids, prior_billed_sum)
    return {
        "validation_results": _to_dict(results),
        "processing_stage": "validation_complete",
    }


async def compute_confidence(state: AgentState) -> dict:
    bill = state["freight_bill_raw"]
    contract = state.get("selected_contract")
    shipment = state.get("matched_shipment")
    bols = state.get("matched_bols", [])
    v_results = state.get("validation_results", [])

    bill_date_raw = bill.get("bill_date")
    bill_date = date.fromisoformat(bill_date_raw) if isinstance(bill_date_raw, str) else bill_date_raw #if bill date is a string convert it into python date
    bill_date_in_window = False
    if contract:
        vf, vt = contract.get("valid_from"), contract.get("valid_to")
        if vf and vt:
            bill_date_in_window = vf <= bill_date <= vt

    score, breakdown = _scorer.compute(
        validation_results=v_results,
        matched_contract=contract,
        matched_shipment=shipment,
        matched_bol=bols[0] if bols else None,
        carrier_found=bool(state.get("carrier_external_id")),
        llm_normalization_used=state.get("llm_normalization_used", False),
        billed_weight=float(bill.get("billed_weight_kg") or 0),
        shipment_weight=float(shipment["total_weight_kg"]) if shipment else None,
        billed_rate=float(bill.get("rate_per_kg") or 0) or None,
        contracted_rate=float(contract.get("base_rate") or 0) or None if contract else None,
        bill_date_in_window=bill_date_in_window,
        prior_duplicate_count=len(state.get("prior_bill_ids", [])),
    )
    return {
        "confidence_score": score,
        "confidence_breakdown": breakdown,
        "processing_stage": "confidence_computed",
    }


async def make_decision(state: AgentState) -> dict:
    if state.get("decision"):
        return {}

    v_results = state.get("validation_results", [])
    score = state.get("confidence_score", 0.0)

    blockers = [r for r in v_results if not r["passed"] and r["severity"] == "blocker"]
    warnings = [r for r in v_results if not r["passed"] and r["severity"] == "warning"]

    if blockers:
        return {
            "decision": "dispute",
            "decision_reason": f"Blocked by: {'; '.join(r['detail'] for r in blockers)}",
            "processing_stage": "decision_dispute",
        }

    if state.get("requires_human_review"):
        return {
            "requires_human_review": True,
            "human_review_reason": state.get("human_review_reason") or f"Confidence {score:.0%} — manual review required",
            "processing_stage": "decision_human_review",
        }

    if score >= 0.85 and not warnings:
        return {
            "decision": "auto_approve",
            "decision_reason": f"All checks passed, confidence {score:.0%}",
            "processing_stage": "decision_approve",
        }

    if warnings:
        return {
            "requires_human_review": True,
            "human_review_reason": f"Confidence {score:.0%} with {len(warnings)} warning(s) — manual review required",
            "processing_stage": "decision_human_review",
        }

    if score >= 0.60:
        return {
            "requires_human_review": True,
            "human_review_reason": f"Confidence {score:.0%} below auto-approval threshold — manual review required",
            "processing_stage": "decision_human_review",
        }

    return {
        "requires_human_review": True,
        "human_review_reason": f"Confidence too low ({score:.0%}) — manual review required",
        "processing_stage": "decision_human_review",
    }


async def generate_explanation(state: AgentState) -> dict:
    bill = state["freight_bill_raw"]
    contract = state.get("selected_contract")
    try:
        explanation = await generate_decision_explanation(
            bill_number=bill.get("bill_number", ""),
            carrier_name=state.get("carrier_canonical") or bill.get("carrier_name", ""),
            total_amount=float(bill.get("total_amount", 0)),
            decision=state.get("decision", "unknown"),
            confidence_score=state.get("confidence_score", 0.0),
            confidence_breakdown=state.get("confidence_breakdown", {}),
            validation_results=state.get("validation_results", []),
            contract_number=contract.get("contract_number") if contract else None,
            reviewer_notes=state.get("reviewer_notes"),
        )
    except Exception as e:
        logger.warning(f"LLM explanation failed: {e}")
        explanation = state.get("decision_reason", "")
    return {"llm_explanation": explanation, "processing_stage": "explanation_generated"}


async def human_review_interrupt(state: AgentState, db: AsyncSession) -> dict:
    fb_external_id = state.get("freight_bill_id")
    bill = state["freight_bill_raw"]

    # Persist status to DB before interrupting
    fb = await db.scalar(select(FreightBill).where(FreightBill.external_id == fb_external_id))
    if fb:
        fb.status = "human_review_pending"
        fb.confidence_score = state.get("confidence_score")
        fb.decision_reason = state.get("llm_explanation") or state.get("human_review_reason")
        db.add(ReviewEvent(
            freight_bill_id=fb.id,
            event_type="enqueued",
            actor="system",
            payload={"reason": state.get("human_review_reason"), "confidence": state.get("confidence_score")},
        ))
        await db.commit()

    interrupt({
        "freight_bill_id": fb_external_id,
        "bill_number": bill.get("bill_number"),
        "reason": state.get("human_review_reason"),
        "confidence_score": state.get("confidence_score"),
        "candidate_contracts": state.get("matched_contracts", []),
        "validation_results": state.get("validation_results", []),
        "evidence_chain": state.get("evidence_chain", []),
    })
    return {"processing_stage": "awaiting_human_review"}


async def process_human_decision(state: AgentState, db: AsyncSession) -> dict:
    reviewer_decision = state.get("reviewer_decision", "")
    reviewer_notes = state.get("reviewer_notes", "")
    fb_external_id = state.get("freight_bill_id")

    decision_map = {
        "approve": "auto_approve",
        "auto_approve": "auto_approve",
        "dispute": "dispute",
        "flag": "flag_for_review",
        "flag_for_review": "flag_for_review",
        "reject": "reject",
    }
    final_decision = decision_map.get(reviewer_decision.lower(), "flag_for_review")

    fb = await db.scalar(select(FreightBill).where(FreightBill.external_id == fb_external_id))
    if fb:
        db.add(ReviewEvent(
            freight_bill_id=fb.id,
            event_type="reviewed",
            actor="reviewer",
            payload={"decision": reviewer_decision, "notes": reviewer_notes},
        ))
        await db.flush()

    return {
        "decision": final_decision,
        "decision_reason": f"Human reviewer decision: {reviewer_decision}. Notes: {reviewer_notes}",
        "processing_stage": "human_decision_processed",
    }


async def persist_decision(state: AgentState, db: AsyncSession) -> dict:
    fb_external_id = state.get("freight_bill_id")
    fb = await db.scalar(select(FreightBill).where(FreightBill.external_id == fb_external_id))
    if not fb:
        return {"processing_stage": "persist_skipped"}

    decision = state.get("decision")
    status_map = {
        "auto_approve": "auto_approved",
        "flag_for_review": "flagged_for_review",
        "dispute": "disputed",
        "reject": "rejected",
    }
    fb.status = status_map.get(decision, "flagged_for_review")
    fb.decision = decision
    fb.confidence_score = state.get("confidence_score")
    fb.decision_reason = state.get("llm_explanation") or state.get("decision_reason")
    fb.evidence_chain = _json_safe({
        "validation_results": state.get("validation_results", []),
        "confidence_breakdown": state.get("confidence_breakdown", {}),
        "matched_contract": state.get("selected_contract"),
        "matched_shipment": state.get("matched_shipment"),
        "evidence_chain": state.get("evidence_chain", []),
    })

    contract = state.get("selected_contract")
    if contract:
        ct = await db.scalar(select(CarrierContract).where(CarrierContract.contract_number == contract["contract_number"]))
        if ct:
            fb.contract_id = ct.id

    shipment = state.get("matched_shipment")
    if decision in ("auto_approve",) and shipment and fb.billed_weight_kg:
        shp = await db.scalar(select(Shipment).where(Shipment.shipment_ref == shipment.get("shipment_ref")))
        if shp:
            fb.shipment_id = shp.id
            db.add(BilledWeightLedger(
                shipment_id=shp.id,
                freight_bill_id=fb.id,
                weight_kg=fb.billed_weight_kg,
            ))

    await db.commit()
    return {"processing_stage": "decision_persisted"}
