# Session Notes — Updated 2026-05-03

## What We Built / Files Touched

**Infrastructure**
- `docker-compose.yml`, `Dockerfile` — Postgres + API services
- `requirements.txt` — FastAPI, SQLAlchemy, LangGraph, NetworkX, OpenAI, rapidfuzz
- `.env.example` — env var template (uses `OPENAI_API_KEY`)
- `.env` — real secrets, gitignored
- `.gitignore` — added to prevent `.env` and `.venv` from being committed
- `alembic.ini`, `alembic/env.py`, `alembic/versions/0001_initial_schema.py` — 7-table schema with indexes
- `pytest.ini` — asyncio_mode=auto, markers for `live` and `integration` tests

**Models** (`app/models/`)
- `carrier.py`, `contract.py`, `shipment.py`, `bol.py`, `freight_bill.py`, `review_event.py`
- `freight_bill.py` also contains `BilledWeightLedger` — the table that tracks cumulative billed weight per shipment

**Seed + Graph**
- `app/seed/loader.py` — loads carriers (with aliases from JSON), contracts (one row per lane), shipments, BOLs from `seed_data_logistics.json`
- `seed_data_logistics.json` — extended with `aliases` array for all 5 carriers
- `app/graph/builder.py` — builds `nx.MultiDiGraph` from DB on startup
- `app/graph/store.py` — in-memory singleton
- `app/graph/traversal.py` — `find_contracts_for_lane`, `find_shipment_by_ref`, `find_bols_for_shipment`, etc.

**Validation Engine** (`app/validation/`)
- `rules.py` — 8 deterministic rules: `DuplicateBillRule`, `ContractDateValidityRule`, `WeightOverbillingRule`, `RateDriftRule`, `UnitTypeMismatchRule`, `FuelSurchargeRule`, `PartialDeliveryConsistencyRule`, `LaneConsistencyRule`
- `engine.py` — orchestrates rules given bill + contract + shipment context
- `scoring.py` — weighted confidence score (5 components + penalty multipliers)

**LLM** (`app/llm/`)
- `client.py` — OpenAI async client singleton (switched from Anthropic)
- `normalizer.py` — rapidfuzz first (threshold 85) against all carrier aliases, GPT-4o-mini fallback for carrier name resolution
- `explainer.py` — GPT-4o-mini generates auditor-facing explanation after every decision

**Agent** (`app/agent/`)
- `state.py` — `AgentState` TypedDict
- `nodes.py` — 11 node functions; all imports moved to top; `_json_safe()` helper added to fix date serialization bug
- `graph.py` — `StateGraph` assembly; all imports moved to top
- `runner.py` — `run_agent()` (initial run) + `resume_agent()` (post-human-review); all imports moved to top

**API** (`app/routers/`)
- `freight_bills.py` — `POST /freight-bills`, `GET /freight-bills/{id}`; imports moved to top
- `review.py` — `GET /review-queue`, `POST /review/{id}`
- `health.py` — `GET /health`
- `app/main.py` — FastAPI app, lifespan (seed load + graph build on startup)
- `app/schemas/freight_bill.py`, `app/schemas/review.py` — Pydantic models

**Tests** (`tests/`)
- `test_validation_rules.py` — 13 tests, one per rule/scenario
- `test_graph_traversal.py` — 7 tests covering ambiguous contracts, expired contracts, shipment/BOL lookup
- `test_confidence_scorer.py` — 3 tests: clean match, overbilling, unit mismatch penalty
- `test_json_safe.py` — 6 tests for `_json_safe()` date serialization helper
- `test_make_decision.py` — 7 tests for all decision threshold branches
- `test_normalizer_edge_cases.py` — 10 tests: fuzzy match, aliases, empty input, bad LLM JSON, live OpenAI call
- `test_status_mapping.py` — 7 tests verifying every decision maps to correct DB status
- `test_openai_client.py` — 2 unit + 2 live tests for OpenAI client and explainer
- `test_resume_flow.py` — 5 integration tests for human review flow (needs Docker running)

---

## Bugs Found and Fixed

| Bug | Where | Fix |
|-----|-------|-----|
| `datetime.date` not JSON serializable when saving to JSONB | `nodes.py → persist_decision` | Added `_json_safe()` helper that recursively converts date objects to ISO strings |
| Lazy imports scattered inside functions | `nodes.py`, `graph.py`, `runner.py`, `freight_bills.py` | Moved all imports to top of each file |
| LLM client was using Anthropic | `llm/client.py`, `llm/normalizer.py`, `llm/explainer.py` | Switched to OpenAI `AsyncOpenAI`, `gpt-4o-mini`, updated response parsing |
| Carrier aliases not loaded from seed data | `seed/loader.py` | Fixed to read `aliases` array from JSON; seed data extended with real-world aliases for all 5 carriers |
| Integration tests failing on second run | `test_resume_flow.py` | Used `uuid.uuid4().hex[:8]` suffix for bill IDs so each run uses fresh unique IDs |
| `interrupt_before=["human_review_interrupt"]` prevented node from running | `runner.py` | Removed `interrupt_before` — the `interrupt()` call inside the node itself handles the pause; `human_review_pending` status was never being set in DB |
| `Command(resume=...)` didn't update agent state | `runner.py → resume_agent` | Changed to `Command(resume=payload, update=payload)` so `reviewer_decision` and `reviewer_notes` are merged into state before `process_human_decision` runs |
| Code changes not reflected without rebuild | `docker-compose.yml` | Added `./app:/app/app` volume mount so uvicorn `--reload` picks up local file changes instantly |
| Checkpointer pool hanging silently | `runner.py → _get_checkpointer` | Added `timeout=10` and `min_size=1` to pool; added logging around setup steps to surface errors |
| `carrier_name_raw` redundant key in `bill_dict` | `runner.py` | Removed duplicate `carrier_name_raw` key — only `carrier_name` needed in agent state |
| `carrier_name_raw` column name inconsistent | `models/freight_bill.py`, `schemas/freight_bill.py`, `routers/freight_bills.py`, `routers/review.py`, `alembic/versions/0001_initial_schema.py` | Renamed to `carrier_name` across all files and DB schema |
| `escalate` decision left bills in dead end — never visible in review queue | `nodes.py`, `graph.py`, `edges.py`, `state.py` | Removed `escalate` decision entirely — unknown carrier and no-contract cases now set `requires_human_review = True` and go through normal human review queue |

---

## Decisions Made and Why

| Decision | Why |
|----------|-----|
| One DB row per lane within a contract | Multi-lane contracts need separate graph nodes per lane. Simpler than a `rate_card` join table at this scale. |
| NetworkX over Neo4j | No extra infrastructure. Fast enough for hundreds of nodes. |
| `billed_weight_ledger` table | Only reliable way to detect over-billing across multiple bills for the same shipment. |
| Validation is 100% deterministic | LLMs are non-deterministic and expensive. Rule-based checks are fast and auditable. |
| Carrier matching: aliases → fuzzy → LLM → human review | Aliases catch most name variations without any API call. LLM is last resort. Unknown carrier goes to human review queue. |
| Agent as FastAPI background task | Keeps POST endpoint non-blocking. Trade-off: in-flight runs don't survive restarts. |
| PostgreSQL as LangGraph checkpointer | Same infra, no Redis. Enables real pause/resume pattern. |
| Switched from Anthropic to OpenAI | User has OpenAI credits; GPT-4o-mini is cheaper for simple tasks like carrier matching and explanation generation. |

---

## How to Run

```bash
# Start everything
docker compose up --build

# API docs
open http://localhost:8000/docs

# Run unit tests (no Docker needed)
pytest tests/ -m "not live and not integration" -v

# Run live OpenAI tests
pytest tests/ -m live -v

# Run integration tests (needs Docker running)
pytest tests/ -m integration -v

# Run all tests
pytest tests/ -v
```

---

## What's Incomplete / Pending

- **Contract disambiguation heuristic** — currently always interrupts when multiple contracts overlap. Should prefer the contract referenced by the shipment's own `contract_id`, then fall back to human
- **Graph hot-reload** — graph is built once on startup. `POST /admin/rebuild-graph` endpoint is missing
- **Task queue** — agent background tasks don't survive server restarts. Needs Celery or Cloud Tasks for production
- **Git init + GitHub push** — not done yet

---

## Next Steps

1. Add contract disambiguation heuristic in `select_contract` node
2. Add `POST /admin/rebuild-graph` endpoint
3. Git init the project, push to GitHub
4. Write submission email paragraph
