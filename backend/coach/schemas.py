"""Data shapes shared by the knowledge store, the agents and the HTTP API."""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, Field, field_validator

RECIPIENT_ID = re.compile(r"^r-[a-z0-9][a-z0-9-]{1,30}$")
INTEGRATION_ID = re.compile(r"^[a-z][a-z0-9-]{1,30}$")
REQUEST_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{7,99}$")


def clean_list(values: list[str], *, item_chars: int = 60, limit: int = 12) -> list[str]:
    """Trim, drop blanks and de-duplicate user-entered list values, preserving order."""
    seen: set[str] = set()
    out: list[str] = []
    for value in values:
        item = " ".join(str(value).split())[:item_chars]
        key = item.casefold()
        if item and key not in seen:
            seen.add(key)
            out.append(item)
        if len(out) == limit:
            break
    return out


class Recipient(BaseModel):
    """One real person the signed-in user wants to shop for."""

    id: str = Field(pattern=RECIPIENT_ID.pattern)
    name: str = Field(min_length=1, max_length=80)
    likes: list[str] = Field(default_factory=list, max_length=12)
    brands: list[str] = Field(default_factory=list, max_length=12)
    stores: list[str] = Field(default_factory=list, max_length=12)
    hints: str = Field(default="", max_length=1200)
    created_at: str = ""
    updated_at: str = ""

    @field_validator("name")
    @classmethod
    def name_is_not_blank(cls, value: str) -> str:
        value = " ".join(value.split())
        if not value:
            raise ValueError("Name is required.")
        return value

    @field_validator("likes", "brands", "stores")
    @classmethod
    def clean_values(cls, values: list[str]) -> list[str]:
        return clean_list(values)

    @field_validator("hints")
    @classmethod
    def clean_hints(cls, value: str) -> str:
        return value.strip()


class RecipientInput(BaseModel):
    """A recipient from the setup form. No id means a new person."""

    id: str | None = None
    name: str = Field(min_length=1, max_length=80)
    likes: list[str] = Field(default_factory=list)
    brands: list[str] = Field(default_factory=list)
    stores: list[str] = Field(default_factory=list)
    hints: str = Field(default="", max_length=1200)


class RecipientsPayload(BaseModel):
    recipients: list[RecipientInput] = Field(max_length=5)


class Integration(BaseModel):
    """A safe, declarative retailer adapter.

    There is deliberately no code field. Agents can add search adapters, but they cannot add
    executable Python or arbitrary HTTP requests to the running application.
    """

    id: str = Field(pattern=INTEGRATION_ID.pattern)
    name: str = Field(min_length=1, max_length=60)
    domains: list[str] = Field(min_length=1, max_length=5)
    query_prefix: str = Field(min_length=1, max_length=120)
    product_path_hints: list[str] = Field(default_factory=list, max_length=8)
    skill: str = Field(min_length=1, max_length=300)
    built_in: bool = False


class GiftIdea(BaseModel):
    """One product card. Every URL was returned by the retailer search tool."""

    id: str
    recipient_id: str
    title: str = Field(min_length=1, max_length=160)
    description: str = Field(min_length=1, max_length=180)
    url: str
    retailer: str
    source_title: str = ""
    created_at: str


class KnowledgeState(BaseModel):
    """The small, shared knowledge base used by every agent in one deployment."""

    recipients: list[Recipient] = Field(default_factory=list, max_length=5)
    ideas: list[GiftIdea] = Field(default_factory=list, max_length=100)
    integrations: list[Integration] = Field(default_factory=list, max_length=20)


class GiftSuggestion(BaseModel):
    source_index: int = Field(ge=0, le=99)
    title: str = Field(default="", max_length=160)
    description: str = Field(default="", max_length=300)


class GiftExtraction(BaseModel):
    ideas: list[GiftSuggestion] = Field(default_factory=list, max_length=6)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    session_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,99}$")
    request_id: str | None = Field(default=None, pattern=REQUEST_ID.pattern)


class IdeasRequest(BaseModel):
    recipient_id: str | None = None


def public_state(state: KnowledgeState) -> dict[str, Any]:
    return {
        "recipients": [r.model_dump(mode="json") for r in state.recipients],
        "ideas": [i.model_dump(mode="json") for i in state.ideas],
        "integrations": [i.model_dump(mode="json") for i in state.integrations],
        "max_recipients": 5,
    }