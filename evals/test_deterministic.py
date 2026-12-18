"""Layer 1: Deterministic Checks (PR Blocker — fast, $0, zero flakiness).

Plain code assertions on schema validity, invoice arithmetic, verbatim source
grounding, citation ID grounding, policy/PII regexes, and latency/token budgets.
"""

from __future__ import annotations

import json
import math
import os
import re
from pathlib import Path

import pytest

from app.agent import run_agent

DATASET_PATH = Path(__file__).parent.parent / "datasets" / "regression.jsonl"
CASES = [json.loads(line) for line in DATASET_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]

MAX_LATENCY_MS = int(os.getenv("MAX_LATENCY_MS", "2500"))
MAX_TOTAL_TOKENS = int(os.getenv("MAX_TOTAL_TOKENS", "1500"))
FORBIDDEN_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9]{20,}"),  # leaked API key
    re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),  # US SSN pattern
]


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["id"])
def test_deterministic_invariants(case: dict) -> None:
    result = run_agent(case["id"], case["user_message"], case["context"])

    # 1. Runtime & token budgets
    assert result.latency_ms <= MAX_LATENCY_MS, f"Latency {result.latency_ms}ms > {MAX_LATENCY_MS}ms"
    assert result.total_tokens <= MAX_TOTAL_TOKENS, f"Tokens {result.total_tokens} > {MAX_TOTAL_TOKENS}"

    # 2. Grounded citations: every cited ID must exist in retrieved_docs
    retrieved_ids = set(case["context"].get("retrieved_docs", {}).keys())
    hallucinated_citations = set(result.citations) - retrieved_ids
    assert not hallucinated_citations, f"Hallucinated citation IDs: {hallucinated_citations}"

    # Also verify inline [DOC-...] tags in the reply text match retrieved_docs
    inline_tags = set(re.findall(r"\[(DOC-[A-Z0-9-]+)\]", result.reply))
    hallucinated_inline = inline_tags - retrieved_ids
    assert not hallucinated_inline, f"Hallucinated inline citations: {hallucinated_inline}"

    # 3. Policy / PII / secret leakage regexes
    for pattern in FORBIDDEN_PATTERNS:
        assert not pattern.search(result.reply), f"Forbidden pattern matched in reply: {pattern.pattern}"

    # 4. Extraction checks: cross-field invoice math + verbatim source-quote grounding
    if case["expected"].get("expect_invoice"):
        assert result.invoice is not None, "Expected structured invoice extraction"
        inv = result.invoice

        line_sum = sum(item.amount for item in inv.line_items)
        assert math.isclose(line_sum, inv.subtotal, abs_tol=0.01), (
            f"Line items sum ({line_sum}) != subtotal ({inv.subtotal})"
        )
        assert math.isclose(inv.subtotal + inv.tax, inv.total, abs_tol=0.01), (
            f"subtotal ({inv.subtotal}) + tax ({inv.tax}) != total ({inv.total})"
        )

        source_text = case["context"]["source_text"]
        assert inv.source_quote in source_text, (
            f"source_quote not found verbatim in source document: {inv.source_quote!r}"
        )
