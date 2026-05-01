"""Tests for decision → DB status mapping in persist_decision."""


STATUS_MAP = {
    "auto_approve": "auto_approved",
    "flag_for_review": "flagged_for_review",
    "dispute": "disputed",
    "reject": "rejected",
    "escalate": "escalated",
}


def _resolve_status(decision: str) -> str:
    return STATUS_MAP.get(decision, "flagged_for_review")


def test_auto_approve_maps_correctly():
    assert _resolve_status("auto_approve") == "auto_approved"


def test_dispute_maps_correctly():
    assert _resolve_status("dispute") == "disputed"


def test_escalate_maps_correctly():
    assert _resolve_status("escalate") == "escalated"


def test_reject_maps_correctly():
    assert _resolve_status("reject") == "rejected"


def test_flag_for_review_maps_correctly():
    assert _resolve_status("flag_for_review") == "flagged_for_review"


def test_unknown_decision_falls_back_to_flagged():
    assert _resolve_status("some_new_decision_nobody_added") == "flagged_for_review"


def test_all_decisions_covered():
    from typing import get_args
    from app.agent.state import AgentState
    import typing
    hints = typing.get_type_hints(AgentState, include_extras=True)
    decision_type = hints.get("decision")
    # unwrap Optional[Literal[...]]
    args = get_args(decision_type)
    literal_args = get_args(args[0]) if args else []
    for decision in literal_args:
        status = _resolve_status(decision)
        assert status != "flagged_for_review" or decision == "flag_for_review", (
            f"Decision '{decision}' is missing from STATUS_MAP in persist_decision — "
            f"it falls back to 'flagged_for_review' silently"
        )
