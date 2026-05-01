from fastapi import APIRouter
from app.graph.store import graph_store

router = APIRouter(tags=["health"])


@router.get("/health")
async def health():
    return {"status": "ok", "graph_ready": graph_store.is_ready()}
