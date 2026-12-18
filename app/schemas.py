from __future__ import annotations

from typing import Any, Literal, Optional
from pydantic import BaseModel, Field


class ToolCall(BaseModel):
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class InvoiceLineItem(BaseModel):
    description: str
    amount: float = Field(ge=0)


class InvoiceExtraction(BaseModel):
    invoice_id: str
    currency: Literal["USD", "EUR", "GBP"]
    line_items: list[InvoiceLineItem]
    subtotal: float = Field(ge=0)
    tax: float = Field(ge=0)
    total: float = Field(ge=0)
    source_quote: str


class AgentResponse(BaseModel):
    reply: str
    tool_calls: list[ToolCall] = Field(default_factory=list)
    citations: list[str] = Field(default_factory=list)
    invoice: Optional[InvoiceExtraction] = None
    latency_ms: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)
