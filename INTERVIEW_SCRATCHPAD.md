# Interview Scratchpad — Freight Bill Processor
# Created: 2026-05-03

---

## What This System Does (One Line)

An AI agent that receives freight carrier invoices, validates them against contracts and delivery records, and auto-approves, disputes, or sends them for human review — with a full audit trail.

---

## Tech Stack

- **FastAPI** — REST API
- **PostgreSQL** — main DB + LangGraph checkpointer
- **SQLAlchemy** — ORM (async)
- **LangGraph** — agent orchestration with pause/resume
- **NetworkX** — in-memory graph for carrier/contract/shipment lookups
- **OpenAI GPT-4o-mini** — carrier name normalization + decision explanation
- **rapidfuzz** — fuzzy string matching for carrier aliases
- **Alembic** — DB migrations
- **Docker** — containerized Postgres + API

---

## DB Tables (7 total)

| Table | What it stores |
|---|---|
| `carriers` | Carrier records with aliases |
| `carrier_contracts` | One row per lane per contract |
| `shipments` | Delivery orders with expected weight |
| `bills_of_lading` | Actual delivery proof with received weight |
| `freight_bills` | Incoming invoices + agent decisions |
| `billed_weight_ledger` | Running sum of approved weight per shipment |
| `review_events` | Immutable audit log of every state change |

**Key design:** Every row in every table has an auto-generated UUID as primary key (`id`). Human-readable IDs like `CAR001`, `SHP-2025-002` are stored as `external_id` separately. Tables link to each other via UUIDs (foreign keys), not human IDs.

---

## Seed Data vs Freight Bills

The seed loader (`app/seed/loader.py`) loads on startup:
- ✅ carriers, contracts, shipments, BOLs

It does NOT load:
- ❌ freight_bills — these are submitted via `POST /freight-bills` one by one

So `freight_bills` table is empty at startup. Bills in `seed_data_logistics.json` are test inputs, not pre-loaded data.

---

## Agent Flow (11 nodes in order)

```
POST /freight-bills
    ↓
run_agent() [background task]
    ↓
normalize_carrier  → who sent this bill?
    ↓
check_duplicate    → seen this bill number before?
    ↓
resolve_entities   → find contract, shipment, BOL from graph + prior billed weight from DB
    ↓
select_contract    → which contract applies?
    ↓
run_validation     → 8 deterministic rules
    ↓
compute_confidence → score 0-1
    ↓
make_decision      → auto_approve / flag_for_review / dispute / reject
    ↓
generate_explanation → GPT writes auditor summary
    ↓
[if human needed] human_review_interrupt → PAUSE
    ↓
[after human] process_human_decision
    ↓
generate_explanation (again)
    ↓
persist_decision   → save final status, link contract+shipment, write ledger entry
    ↓
END
```

---

## Node by Node — What Each Does

### normalize_carrier
- Answers: who sent this bill?
- Tries in order: direct carrier_id match → rapidfuzz aliases (threshold 85) → GPT-4o-mini → human review
- Output added to state: `carrier_canonical`, `carrier_external_id`, `carrier_db_id`, `llm_normalization_used`
- `carrier_db_id` used by check_duplicate, `carrier_external_id` used by graph traversal

### check_duplicate
- Answers: have we seen this bill number from this carrier before?
- Query: `bill_number + carrier_id + status != rejected + id != current bill`
- Two separate duplicate checks exist:
  - API level: same `freight_bill_id` → 400 error instantly
  - Agent level: same `bill_number + carrier` but different ID → reject
- Output: `prior_bill_ids` (empty or list of dupe IDs)

### resolve_entities
- Answers: what shipment, BOL, contracts are linked to this bill?
- Contracts + shipment + BOL → NetworkX graph (in-memory, fast)
- Prior billed weight → DB query on `billed_weight_ledger` (needs live data)
- Output: `matched_contracts`, `matched_shipment`, `matched_bols`, `prior_billed_sum`

### select_contract
- Answers: which contract applies?
- 0 contracts + expired exist → `dispute`
- 0 contracts + nothing → `human review`
- 1 contract → clean pick, proceed
- 2+ contracts → ambiguous → `human review`

### run_validation
- Runs all 8 rules, passes bill + contract + shipment + prior data
- Each rule returns: `rule_name`, `passed`, `severity`, `detail`, `evidence`
- Severity: `blocker` (definitive wrong) → `warning` (suspicious) → `info` (pass)

### compute_confidence
- 5 weighted components:
  - Entity match 35% (carrier+contract+shipment+BOL found)
  - Rate accuracy 25% (billed vs contracted rate drift)
  - Weight accuracy 20% (billed/shipment ratio 0.95-1.05)
  - Date validity 15% (bill date in contract window)
  - Duplicate risk 5% (no prior bills)
- Penalty multipliers: unit mismatch ×0.70, fuel wrong ×0.85, no shipment+BOL ×0.80, LLM used ×0.90

### make_decision
- blockers exist → `dispute`
- score ≥ 0.85 + no warnings → `auto_approve`
- warnings exist OR score 0.60-0.84 → `flag_for_review`
- score < 0.60 → `human_review_interrupt`

### human_review_interrupt
- Fetches bill from DB, sets `status = "human_review_pending"`
- Writes `ReviewEvent` row (audit log)
- Calls LangGraph `interrupt()` → freezes agent, saves state to `checkpoints` table under `thread_id`
- Agent stays frozen until `POST /review/{id}` is called

### process_human_decision
- Gets `reviewer_decision` from state (put there by `resume_agent()`)
- Translates human words → system decisions: `"approve"` → `"auto_approve"`, `"flag"` → `"flag_for_review"`
- Writes second `ReviewEvent` row with `event_type = "reviewed"`
- Puts final decision into state

### persist_decision
- Maps decision → DB status: `auto_approve` → `auto_approved` etc.
- Saves to freight_bills: status, decision, confidence_score, decision_reason, evidence_chain
- Links contract_id and shipment_id (UUID foreign keys)
- If auto_approve: writes `BilledWeightLedger` row (weight now counts for future overbilling checks)
- `db.commit()` — everything saved in one transaction

---

## 8 Validation Rules

| Rule | Severity | What it checks |
|---|---|---|
| `DuplicateBillRule` | blocker | same bill_number already in DB |
| `ContractDateValidityRule` | blocker | bill date within contract valid_from/valid_to |
| `WeightOverbillingRule` | blocker | prior_billed + this_bill ≤ shipment_total × 1.05 |
| `RateDriftRule` | warning (blocker if >10%) | billed rate vs contracted rate drift |
| `UnitTypeMismatchRule` | warning/blocker | FTL contract billed per-kg |
| `FuelSurchargeRule` | warning | billed fuel surcharge vs contracted % |
| `PartialDeliveryConsistencyRule` | warning | partial shipment claim vs remaining weight |
| `LaneConsistencyRule` | warning | bill lane matches contract lane |

---

## thread_id — Why It Exists

- Generated as random UUID when agent starts
- Saved in `freight_bills.langgraph_thread_id`
- LangGraph saves agent state to `checkpoints` table under this ID after every node
- When human submits review, `resume_agent()` looks up `thread_id` and tells LangGraph to resume from that checkpoint
- Without it: paused agent is lost forever

---

## Why NetworkX Graph

- Carriers, contracts, shipments, BOLs form a natural graph
- Core operation: "given carrier + lane + date, find all valid contracts" = graph traversal
- Built from DB once at startup, held in memory
- Much faster than DB queries per bill
- `MultiDiGraph` naturally models multiple overlapping contracts between same carrier+lane as parallel edges

---

## Key Design Decisions

| Decision | Why |
|---|---|
| One DB row per lane per contract | Graph needs one node per lane. Multi-lane contracts split into sibling rows. |
| NetworkX not Neo4j | No extra infra needed |
| BilledWeightLedger table | Only way to detect overbilling across multiple bills for same shipment |
| Validation is deterministic, not LLM | Fast, auditable, consistent |
| LLM only at 2 points | Carrier normalization (fallback) + explanation generation |
| Removed `escalate` decision | Bills were going to dead end — never showed in review queue. Now all unknown cases go to human review queue. |
| `carrier_name` not `carrier_name_raw` | Renamed for clarity across model, schema, router, migration |

---

## Two Cases to Master for Interview

### Case 1 — FB-2025-101 (Clean Auto-Approve)
- Carrier: Safexpress (CAR001), Lane: DEL-BLR, Weight: 850kg, Rate: ₹15/kg
- Shipment: SHP-2025-002 (850kg, delivered), BOL: BOL-2025-002 (850kg)
- Contract: CC-2024-SFX-001 (active, ₹15/kg, 8% fuel)
- All 8 rules pass, score = 1.0 → auto_approve
- Ledger entry written: SHP-2025-002, 850kg

**Covers:** Full happy path, all nodes, ledger write

### Case 2 — FB-2025-104 (Overbilling — Caught by Ledger)
- Shipment SHP-2025-001: total 2000kg, partially_delivered
- FB-2025-103 submitted first: bills 800kg → approved → ledger writes 800kg
- FB-2025-104 comes in: bills 1500kg for same shipment
- resolve_entities: prior_billed_sum = 800 (from ledger)
- WeightOverbillingRule: 800 + 1500 = 2300 > 2000 × 1.05 = 2100 → BLOCKER
- decision = dispute, status = disputed

**Covers:** Ledger memory across bills, blocker rule, dispute flow, partial delivery

---

## Tricky Interview Questions + Answers

**Q: Why do we check duplicate twice?**
A: API check (same freight_bill_id → 400) catches accidental resubmission. Agent check (same bill_number + carrier) catches fraud — carrier submitting same invoice with a different ID.

**Q: Why fetch the freight bill from DB again inside nodes?**
A: State is a copy. You can only save DB changes on the real row object. So we fetch it fresh, modify it, commit it.

**Q: What if FB-2025-103 was rejected — would FB-2025-104 still be blocked?**
A: No. Ledger only gets written on `auto_approve`. If 103 was rejected, prior_billed_sum = 0 and 104 would pass the weight check.

**Q: Why is overbilling a blocker but rate drift is a warning?**
A: Overbilling is provably wrong — math doesn't lie. Rate drift could be a legitimate rate update the system doesn't know about yet, so it flags for human review rather than disputing outright.

**Q: What is thread_id used for?**
A: LangGraph's bookmark for pause/resume. When agent freezes at human_review_interrupt, state is saved to Postgres checkpoints table under thread_id. resume_agent() uses it to wake the agent from exactly where it stopped.

**Q: Why store contract_id and shipment_id as foreign keys if evidence_chain already has that data?**
A: evidence_chain is a JSON blob — can't query it efficiently. Foreign keys allow proper SQL joins and analytics (e.g. all bills under this contract).

**Q: Why NetworkX instead of just querying DB every time?**
A: Graph is built once at startup, all lookups are in-memory. DB queries per bill would be slow at scale. Only the billed_weight_ledger query hits DB because it needs live real-time data.

**Q: What happens if agent crashes mid-run?**
A: Bill stays in `processing` status. The error handler in run_agent() catches it and sets status to `flagged_for_review` with the error message. LangGraph checkpoints mean theoretically you could resume, but current code doesn't implement automatic retry.
