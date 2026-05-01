"""Entry points for running and resuming the agent."""
from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timezone

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.types import Command
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.graph import build_graph
from app.agent.state import AgentState
from app.config import settings
from app.models.carrier import Carrier
from app.models.freight_bill import FreightBill

logger = logging.getLogger(__name__)

_CHECKPOINT_INIT_SQL = """
CREATE TABLE IF NOT EXISTS checkpoint_migrations (
    v INTEGER PRIMARY KEY
)
"""

_checkpointer: AsyncPostgresSaver | None = None
_checkpointer_pool: AsyncConnectionPool | None = None
_checkpointer_lock = asyncio.Lock()


async def initialize_checkpointer() -> AsyncPostgresSaver:
    """Initialize the shared LangGraph checkpointer once at app startup."""
    global _checkpointer, _checkpointer_pool

    if _checkpointer is not None:
        return _checkpointer

    async with _checkpointer_lock:
        if _checkpointer is not None:
            return _checkpointer

        logger.info("Opening checkpointer connection pool...")
        pool = AsyncConnectionPool(
            conninfo=settings.sync_database_url.replace("postgresql+psycopg://", "postgresql://"),
            max_size=5,
            min_size=1,
            timeout=10,
            kwargs={"autocommit": True, "row_factory": dict_row},
            open=False,
        )
        await pool.open(wait=True, timeout=10)
        logger.info("Checkpointer pool opened successfully")

        # Work around first-run migration issues in langgraph-checkpoint-postgres
        # by ensuring the migrations table exists before setup() runs.
        async with pool.connection() as conn:
            await conn.execute(_CHECKPOINT_INIT_SQL)

        checkpointer = AsyncPostgresSaver(pool)
        timeout_seconds = settings.checkpointer_setup_timeout_seconds
        logger.info(f"Running checkpointer.setup() with timeout={timeout_seconds}s...")
        if timeout_seconds > 0:
            await asyncio.wait_for(checkpointer.setup(), timeout=timeout_seconds)
        else:
            await checkpointer.setup()
        logger.info("Checkpointer setup complete")

        _checkpointer_pool = pool
        _checkpointer = checkpointer
        return checkpointer


async def close_checkpointer() -> None:
    """Close the shared checkpointer pool on app shutdown."""
    global _checkpointer, _checkpointer_pool

    async with _checkpointer_lock:
        if _checkpointer_pool is not None:
            await _checkpointer_pool.close()
        _checkpointer = None
        _checkpointer_pool = None


async def _get_checkpointer() -> AsyncPostgresSaver:
    """Return the shared async PostgreSQL checkpointer."""
    return await initialize_checkpointer()


async def run_agent(freight_bill_external_id: str, db: AsyncSession) -> str:
    """Process a freight bill through the agent. Returns thread_id."""
    fb = await db.scalar(select(FreightBill).where(FreightBill.external_id == freight_bill_external_id))
    if not fb:
        raise ValueError(f"Freight bill {freight_bill_external_id} not found")

    thread_id = str(uuid.uuid4())
    fb.status = "processing"
    fb.langgraph_thread_id = thread_id
    await db.commit()

    bill_dict = {
        "bill_number": fb.bill_number,
        "carrier_id": str(fb.carrier_id) if fb.carrier_id else None,
        "carrier_name": fb.carrier_name_raw,
        "carrier_name_raw": fb.carrier_name_raw,
        "shipment_reference": fb.shipment_ref_raw,
        "lane": fb.lane,
        "billed_weight_kg": float(fb.billed_weight_kg) if fb.billed_weight_kg else None,
        "rate_per_kg": float(fb.rate_per_kg) if fb.rate_per_kg else None,
        "base_charge": float(fb.base_charge) if fb.base_charge else None,
        "fuel_surcharge": float(fb.fuel_surcharge) if fb.fuel_surcharge else None,
        "gst_amount": float(fb.gst_amount) if fb.gst_amount else None,
        "total_amount": float(fb.total_amount),
        "bill_date": fb.bill_date.isoformat(),
        "billing_unit": fb.billing_unit,
    }

    if fb.carrier_id:
        carrier = await db.scalar(select(Carrier).where(Carrier.id == fb.carrier_id))
        if carrier:
            bill_dict["carrier_id"] = carrier.external_id

    initial_state: AgentState = {
        "freight_bill_id": freight_bill_external_id,
        "freight_bill_db_id": str(fb.id),
        "freight_bill_raw": bill_dict,
        "validation_results": [],
        "evidence_chain": [],
        "matched_contracts": [],
        "matched_bols": [],
        "prior_billed_sum": 0.0,
        "prior_bill_ids": [],
        "requires_human_review": False,
        "human_review_reason": "",
        "llm_normalization_used": False,
        "processing_stage": "started",
    }

    checkpointer = await _get_checkpointer()
    graph_builder = build_graph(db)
    graph = graph_builder.compile(checkpointer=checkpointer)
    logger.info("Graph compiled")

    config = {"configurable": {"thread_id": thread_id}}
    logger.info(f"Starting graph execution for {freight_bill_external_id}")
    try:
        async for event in graph.astream(initial_state, config=config, stream_mode="updates"):
            for node_name in event:
                logger.info(f"Node completed: {node_name}")
        logger.info(f"Graph execution finished for {freight_bill_external_id}")
    except Exception as e:
        logger.error(f"Agent error for {freight_bill_external_id}: {e}", exc_info=True)
        # Update DB status to reflect error
        fb_fresh = await db.scalar(select(FreightBill).where(FreightBill.external_id == freight_bill_external_id))
        if fb_fresh and fb_fresh.status == "processing":
            fb_fresh.status = "flagged_for_review"
            fb_fresh.decision_reason = f"Agent error: {str(e)[:200]}"
            await db.commit()

    return thread_id


async def resume_agent(
    freight_bill_external_id: str,
    reviewer_decision: str,
    reviewer_notes: str,
    reviewer_id: str,
    db: AsyncSession,
) -> None:
    """Resume an interrupted agent after human review."""
    fb = await db.scalar(select(FreightBill).where(FreightBill.external_id == freight_bill_external_id))
    if not fb or not fb.langgraph_thread_id:
        raise ValueError(f"No pending review for {freight_bill_external_id}")

    fb.reviewer_id = reviewer_id
    fb.reviewer_decision = reviewer_decision
    fb.reviewer_notes = reviewer_notes
    fb.reviewed_at = datetime.now(timezone.utc)
    await db.commit()

    checkpointer = await _get_checkpointer()
    graph_builder = build_graph(db)
    graph = graph_builder.compile(checkpointer=checkpointer)

    config = {"configurable": {"thread_id": fb.langgraph_thread_id}}
    resume_payload = {
        "reviewer_decision": reviewer_decision,
        "reviewer_notes": reviewer_notes,
    }
    await graph.ainvoke(Command(resume=resume_payload, update=resume_payload), config=config)
