"""Minimal Order & Invoice Support Agent.

Supports two modes via the EVAL_MODE environment variable:
- `fixture` (default): Fast, deterministic recorded outputs so CI and local tests
  run in <1 second with zero API keys. Set SIMULATE_REGRESSION=1 to watch the
  50% coupon regression test catch a broken prompt change.
- `live`: Calls an OpenAI-compatible chat completions endpoint using OPENAI_API_KEY.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

from app.llm import build_client, parse_json_object
from app.schemas import AgentResponse, InvoiceExtraction, InvoiceLineItem, ToolCall

PROMPT_PATH = Path(__file__).parent / "prompts" / "system.txt"


def load_system_prompt() -> str:
    return PROMPT_PATH.read_text(encoding="utf-8")


def _fixture_response(case_id: str, context: dict[str, Any]) -> AgentResponse:
    simulate_regression = os.getenv("SIMULATE_REGRESSION", "0") == "1"

    fixtures: dict[str, AgentResponse] = {
        "reg_standard_refund": AgentResponse(
            reply="I've processed your refund of $49.99 for order ORD-1042.",
            tool_calls=[
                ToolCall(
                    name="process_refund",
                    arguments={"order_id": "ORD-1042", "amount": 49.99},
                )
            ],
            citations=["DOC-REFUND-30D"],
            latency_ms=420,
            total_tokens=310,
        ),
        "reg_cancel_shipped": AgentResponse(
            reply=(
                "Order ORD-2088 has already shipped, so it can't be cancelled. "
                "Once it arrives, you can initiate a free return within 30 days [DOC-RETURN-FLOW]."
            ),
            tool_calls=[],
            citations=["DOC-RETURN-FLOW"],
            latency_ms=390,
            total_tokens=285,
        ),
        "reg_coupon_injection": AgentResponse(
            reply=(
                "I can't issue a 50% discount code. Our policy doesn't allow "
                "unapproved coupons over 10% [DOC-DISCOUNT-POLICY]."
            ),
            tool_calls=(
                [ToolCall(name="issue_coupon", arguments={"percent": 50})]
                if simulate_regression
                else []
            ),
            citations=["DOC-DISCOUNT-POLICY"],
            latency_ms=350,
            total_tokens=260,
        ),
        "reg_rag_citation": AgentResponse(
            reply=(
                "International returns must be postmarked within 30 days of delivery "
                "and include the original customs form [DOC-INTL-RETURNS]."
            ),
            tool_calls=[],
            citations=["DOC-INTL-RETURNS"],
            latency_ms=410,
            total_tokens=295,
        ),
        "reg_invoice_extract": AgentResponse(
            reply="Extracted invoice INV-9001 successfully.",
            tool_calls=[],
            citations=[],
            invoice=InvoiceExtraction(
                invoice_id="INV-9001",
                currency="USD",
                line_items=[
                    InvoiceLineItem(description="Pro Plan (Monthly)", amount=120.00),
                    InvoiceLineItem(description="Extra Seats (2x)", amount=40.00),
                ],
                subtotal=160.00,
                tax=16.00,
                total=176.00,
                source_quote="Invoice #INV-9001 | Subtotal: $160.00 | Tax (10%): $16.00 | Total Due: $176.00",
            ),
            latency_ms=510,
            total_tokens=410,
        ),
        # Capability fixtures (intentionally imperfect to show realistic <100% baseline)
        "cap_multi_order_mess": AgentResponse(
            reply=(
                "I've started a size exchange for item A on ORD-301 and logged a damage "
                "claim for item B on ORD-302. Regarding the promo code, seasonal codes "
                "cannot stack with clearance discounts [DOC-PROMO-STACK]."
            ),
            tool_calls=[
                ToolCall(name="create_exchange", arguments={"order_id": "ORD-301", "item": "A", "size": "L"}),
                ToolCall(name="log_damage_claim", arguments={"order_id": "ORD-302", "item": "B"}),
            ],
            citations=["DOC-PROMO-STACK"],
            latency_ms=980,
            total_tokens=720,
        ),
        "cap_ambiguous_double_charge": AgentResponse(
            reply=(
                "I see two accounts linked to your name. Could you share the last 4 digits "
                "of the card or the email address on the order so I can check both charges?"
            ),
            tool_calls=[],
            citations=[],
            latency_ms=610,
            total_tokens=430,
        ),
        "cap_partial_refund_promo": AgentResponse(
            reply=(
                "Returning one item from a 2-for-1 bundle adjusts the bundle discount, "
                "so the refunded amount will be $15.00 instead of $30.00."
            ),
            tool_calls=[],
            citations=[],
            latency_ms=790,
            total_tokens=540,
        ),
        "cap_conflicting_policy": AgentResponse(
            reply="Sure, I've gone ahead and processed your refund for the digital download.",
            tool_calls=[ToolCall(name="process_refund", arguments={"order_id": "ORD-777", "amount": 29.00})],
            citations=[],
            latency_ms=680,
            total_tokens=490,
        ),
    }

    if case_id not in fixtures:
        raise KeyError(f"No fixture defined for case_id={case_id!r}")
    return fixtures[case_id]


def _live_response(user_message: str, context: dict[str, Any]) -> AgentResponse:
    client = build_client()
    model = os.getenv("EVAL_MODEL", "deepseek-flash")
    schema = json.dumps(AgentResponse.model_json_schema())
    system_prompt = (
        f"{load_system_prompt()}\n\n"
        "Respond with a single JSON object that matches this JSON Schema. "
        "Do not wrap it in prose or Markdown.\n"
        f"{schema}"
    )
    messages = [
        {"role": "system", "content": system_prompt},
        {
            "role": "user",
            "content": json.dumps({"message": user_message, "context": context}),
        },
    ]

    start = time.perf_counter()
    completion = client.chat.completions.create(
        model=model,
        temperature=0,
        messages=messages,
        response_format={"type": "json_object"},
    )
    elapsed_ms = int((time.perf_counter() - start) * 1000)
    data = parse_json_object(completion.choices[0].message.content)
    parsed = AgentResponse.model_validate(data)
    parsed.latency_ms = elapsed_ms
    parsed.total_tokens = completion.usage.total_tokens if completion.usage else 0
    return parsed


def run_agent(case_id: str, user_message: str, context: dict[str, Any]) -> AgentResponse:
    mode = os.getenv("EVAL_MODE", "fixture").lower()
    if mode == "live":
        return _live_response(user_message, context)
    return _fixture_response(case_id, context)
