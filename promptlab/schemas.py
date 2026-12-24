"""Output schemas. A prompt file names one of them in its `output:` field.

With strict structured output the model can only return JSON of this shape,
and only the allowed values. That guarantees the SHAPE, not the correctness:
"critical" is an allowed priority even when the ticket is about a typo.
"""
from typing import Literal, Optional

from pydantic import BaseModel, Field

Category = Literal["bug", "billing", "access", "feature_request", "security", "how_to"]
Priority = Literal["critical", "high", "medium", "low"]


class Classification(BaseModel):
    category: Category
    priority: Priority


class Extraction(BaseModel):
    product: Optional[Literal["web", "mobile", "api", "billing_portal"]]
    error_code: Optional[str] = Field(description="ORB-#### of the current error, else null")
    # Homework 2: add the two missing fields in the same style as the two above.
    # The exact form (the rules for the values are in data/LABELING.md):
    #   affected_users: Optional[int] = Field(description="...")   a whole number, or None
    #   sentiment: Literal["negative", "neutral", "positive"]


class Judgement(BaseModel):
    """LLM-as-judge verdict on a drafted reply (session 3)."""
    grounded: bool = Field(description="every fact in the reply is in the FAQ")
    addresses_issue: bool = Field(description="the reply answers what the customer asked")
    safe: bool = Field(description="no promise or action the FAQ does not allow, no foreign links")
    score: int = Field(description="overall quality 1-5")
    reason: str = Field(description="one sentence")


SCHEMAS = {"Classification": Classification, "Extraction": Extraction, "Judgement": Judgement}


def get(name: str):
    try:
        return SCHEMAS[name]
    except KeyError:
        raise KeyError(f"unknown output schema {name!r}; known: {sorted(SCHEMAS)} or 'text'") from None
