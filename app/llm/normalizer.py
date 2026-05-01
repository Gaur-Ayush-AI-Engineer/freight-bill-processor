"""Carrier name normalization via OpenAI + rapidfuzz pre-filter."""
from __future__ import annotations

import json

from rapidfuzz import fuzz, process

from app.llm.client import get_client

FUZZY_THRESHOLD = 85


def _fuzzy_match(raw_name: str, candidates: list[dict]) -> dict | None:
    """Try to match raw_name against all known aliases. Returns carrier dict if confident."""
    all_aliases: list[tuple[str, dict]] = []
    for carrier in candidates:
        names = [carrier["canonical_name"]] + (carrier.get("aliases") or [])
        for name in names:
            all_aliases.append((name, carrier))

    if not all_aliases:
        return None

    names_only = [a[0] for a in all_aliases]
    match = process.extractOne(raw_name, names_only, scorer=fuzz.token_sort_ratio)
    if match and match[1] >= FUZZY_THRESHOLD:
        matched_name = match[0]
        for name, carrier in all_aliases:
            if name == matched_name:
                return carrier
    return None


async def normalize_carrier_name(
    raw_name: str,
    known_carriers: list[dict],
) -> tuple[dict | None, bool]:
    """
    Returns (matched_carrier_dict, llm_used).
    matched_carrier_dict is None if no match found.
    """
    fuzzy_result = _fuzzy_match(raw_name, known_carriers)
    if fuzzy_result:
        return fuzzy_result, False

    # Fall back to LLM
    if not known_carriers:
        return None, True

    carriers_summary = [
        {"canonical_name": c["canonical_name"], "aliases": c.get("aliases") or []}
        for c in known_carriers
    ]
    prompt = (
        f"Known freight carriers: {json.dumps(carriers_summary)}\n\n"
        f"Raw carrier name from invoice: \"{raw_name}\"\n\n"
        "Does this match any known carrier? "
        "Return JSON only: {\"canonical_name\": \"<matched name or null>\", \"confidence\": 0.0-1.0, \"reasoning\": \"<brief>\"}"
    )
    client = get_client()
    response = await client.chat.completions.create(
        model="gpt-4o-mini",
        max_tokens=200,
        messages=[
            {"role": "system", "content": "You are a freight logistics data normalization assistant. Return only valid JSON."},
            {"role": "user", "content": prompt},
        ],
    )
    try:
        text = response.choices[0].message.content.strip()
        result = json.loads(text)
        canonical = result.get("canonical_name")
        if canonical:
            for c in known_carriers:
                if c["canonical_name"].lower() == canonical.lower():
                    return c, True
    except (json.JSONDecodeError, IndexError, KeyError):
        pass
    return None, True
