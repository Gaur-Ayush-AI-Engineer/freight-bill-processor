"""GET /review-queue, POST /review/{id}"""
import logging
from datetime import timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.runner import resume_agent
from app.database import get_db
from app.models.freight_bill import FreightBill
from app.models.review_event import ReviewEvent
from app.schemas.freight_bill import FreightBillResponse
from app.schemas.review import ReviewDecision, ReviewQueueItem

router = APIRouter(tags=["review"])
logger = logging.getLogger(__name__)


@router.get("/review-queue", response_model=list[ReviewQueueItem])
async def get_review_queue(db: AsyncSession = Depends(get_db)):
    bills = (await db.scalars(
        select(FreightBill)
        .where(FreightBill.status == "human_review_pending")
        .order_by(FreightBill.created_at)
    )).all()

    return [
        ReviewQueueItem(
            freight_bill_id=str(fb.id),
            external_id=fb.external_id,
            bill_number=fb.bill_number,
            carrier_name=fb.carrier_name_raw,
            total_amount=float(fb.total_amount),
            lane=fb.lane,
            confidence_score=float(fb.confidence_score) if fb.confidence_score else None,
            decision_reason=fb.decision_reason,
            enqueued_at=fb.created_at.isoformat(),
        )
        for fb in bills
    ]


@router.post("/review/{freight_bill_id}", response_model=FreightBillResponse)
async def submit_review(
    freight_bill_id: str,
    payload: ReviewDecision,
    db: AsyncSession = Depends(get_db),
):
    fb = await db.scalar(select(FreightBill).where(FreightBill.external_id == freight_bill_id))
    if not fb:
        raise HTTPException(404, detail=f"Freight bill {freight_bill_id} not found")
    if fb.status != "human_review_pending":
        raise HTTPException(400, detail=f"Bill is not pending review (status: {fb.status})")

    try:
        await resume_agent(
            freight_bill_external_id=freight_bill_id,
            reviewer_decision=payload.decision,
            reviewer_notes=payload.notes or "",
            reviewer_id=payload.reviewer_id,
            db=db,
        )
    except Exception as e:
        logger.error(f"Resume agent failed for {freight_bill_id}: {e}", exc_info=True)
        raise HTTPException(500, detail=str(e))

    await db.refresh(fb)
    return fb
