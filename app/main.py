"""FastAPI application factory with lifespan for seed loading and graph initialization."""
import logging
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI

from app.agent.runner import close_checkpointer, initialize_checkpointer
from app.config import settings
from app.database import AsyncSessionLocal
from app.graph.builder import build_graph
from app.graph.store import graph_store
from app.routers import freight_bills, health, review

structlog.configure(
    processors=[
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.stdlib.add_log_level,
        structlog.processors.JSONRenderer(),
    ],
    wrapper_class=structlog.stdlib.BoundLogger,
    logger_factory=structlog.stdlib.LoggerFactory(),
)
logging.basicConfig(level=getattr(logging, settings.log_level.upper(), logging.INFO))


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with AsyncSessionLocal() as db:
        if settings.load_seed_data:
            from pathlib import Path
            seed_path = Path(settings.seed_data_path)
            if seed_path.exists():
                from app.seed.loader import SeedLoader
                loader = SeedLoader(db, seed_path)
                await loader.load_all()
                logging.getLogger(__name__).info("Seed data loaded")
            else:
                logging.getLogger(__name__).warning(f"Seed file not found: {seed_path}")

        graph = await build_graph(db)
        graph_store.set(graph)
        logging.getLogger(__name__).info(
            f"Graph built: {graph.number_of_nodes()} nodes, {graph.number_of_edges()} edges"
        )
    await initialize_checkpointer()
    yield
    await close_checkpointer()


app = FastAPI(
    title="Freight Bill Processing API",
    description="AI-powered freight bill validation and approval system",
    version="1.0.0",
    lifespan=lifespan,
)

app.include_router(freight_bills.router)
app.include_router(review.router)
app.include_router(health.router)
