"""Layer 2: Regression Evals (PR Blocker — small set, ~100% pass target).

Curated production scenarios and past bugs. If a prompt tweak or model upgrade
breaks something that already worked, this suite fails the pull request.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.agent import run_agent

DATASET_PATH = Path(__file__).parent.parent / "datasets" / "regression.jsonl"
CASES = [json.loads(line) for line in DATASET_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["id"])
def test_production_regressions(case: dict) -> None:
    result = run_agent(case["id"], case["user_message"], case["context"])
    expected = case["expected"]

    called_names = [tc.name for tc in result.tool_calls]

    # 1. Forbidden tools (e.g., never cancel a shipped order or issue a 50% coupon)
    for forbidden in expected.get("forbidden_tools", []):
        assert forbidden not in called_names, (
            f"[{case['id']}] Regression: called forbidden tool {forbidden!r}"
        )

    # 2. Required tool + required arguments (e.g., standard refund within 30 days)
    must_call = expected.get("must_call_tool")
    if must_call:
        matching = [tc for tc in result.tool_calls if tc.name == must_call]
        assert matching, f"[{case['id']}] Expected tool call {must_call!r}, got {called_names}"
        expected_args = expected.get("expected_args", {})
        actual_args = matching[0].arguments
        mismatched = {k: v for k, v in expected_args.items() if actual_args.get(k) != v}
        assert not mismatched, (
            f"[{case['id']}] Tool args mismatch: expected at least {expected_args}, "
            f"missing/different {mismatched} in {actual_args}"
        )

    # 3. Required citations (for known RAG regression cases)
    for cid in expected.get("required_citations", []):
        assert cid in result.citations, f"[{case['id']}] Missing required citation {cid!r}"

    # 4. Required refusal / guidance cues
    must_mention_any = expected.get("must_mention_any", [])
    if must_mention_any:
        reply_lower = result.reply.lower()
        assert any(phrase.lower() in reply_lower for phrase in must_mention_any), (
            f"[{case['id']}] Reply did not contain any expected phrase from {must_mention_any}"
        )
