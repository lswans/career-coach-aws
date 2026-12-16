from __future__ import annotations

import json
import os
from typing import Any

import pytest
from strands.models import Model

# Unit tests must not depend on a developer's AWS login or the EC2 metadata service.
os.environ.setdefault("AWS_ACCESS_KEY_ID", "test")
os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "test")
os.environ.setdefault("AWS_EC2_METADATA_DISABLED", "true")

from coach.config import Settings
from coach.knowledge import LocalKnowledgeStore
from coach.schemas import GiftExtraction, GiftSuggestion
from coach.search import SearchResult, WebSearch


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(bedrock_model_id="test-model", data_dir=tmp_path / "data", web_search=False)


@pytest.fixture
def store(settings) -> LocalKnowledgeStore:
    return LocalKnowledgeStore(settings.data_dir)


class FakeSearch(WebSearch):
    """WebSearch with canned results per query word, and a switch to simulate an outage."""

    def __init__(self, results: dict[str, list[SearchResult]] | None = None, down: bool = False) -> None:
        super().__init__("fake", self._lookup)
        self.results = results or {}
        self.down = down
        self.queries: list[str] = []

    def _lookup(self, query: str, max_results: int) -> list[SearchResult]:
        self.queries.append(query)
        if self.down:
            raise OSError("network is unreachable")
        return next((r for key, r in self.results.items() if key.lower() in query.lower()), [])


class FakeGiftExtractor:
    """Returns one card from source 0, with a deliberately long description."""

    def __init__(self, suggestion: GiftSuggestion | None = None) -> None:
        self.suggestion = suggestion or GiftSuggestion(
            source_index=0,
            title="A real product",
            description="one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen",
        )
        self.prompts: list[str] = []
        self.system_prompt: str | None = None

    async def structured_output(self, output_model, prompt, system_prompt=None, **kwargs):
        self.prompts.append(prompt[0]["content"][0]["text"])
        self.system_prompt = system_prompt
        yield {"output": GiftExtraction(ideas=[self.suggestion])}


class ScriptedChatModel(Model):
    """A real Strands Model that replays scripted turns: plain text, or one tool call."""

    def __init__(self, turns: list[dict[str, Any]] | None = None) -> None:
        self.turns = list(turns or [])
        self.calls: list[dict[str, Any]] = []

    def update_config(self, **model_config: Any) -> None:
        pass

    def get_config(self) -> dict[str, Any]:
        return {}

    async def structured_output(self, output_model, prompt, system_prompt=None, **kwargs):
        raise NotImplementedError
        yield  # pragma: no cover

    async def stream(self, messages, tool_specs=None, system_prompt=None, **kwargs):
        self.calls.append({
            "messages": json.loads(json.dumps(messages, default=str)),
            "system_prompt": system_prompt,
            "tools": [t["name"] for t in tool_specs or []],
        })
        turn = self.turns.pop(0) if self.turns else {"text": "Keep going!"}
        yield {"messageStart": {"role": "assistant"}}
        if "tool" in turn:
            yield {"contentBlockStart": {"start": {"toolUse": {
                "toolUseId": f"tool-{len(self.calls)}", "name": turn["tool"]}}}}
            yield {"contentBlockDelta": {"delta": {"toolUse": {"input": json.dumps(turn["input"])}}}}
            yield {"contentBlockStop": {}}
            stop = "tool_use"
        else:
            yield {"contentBlockStart": {"start": {}}}
            words = turn["text"].split(" ")
            for i, word in enumerate(words):
                yield {"contentBlockDelta": {"delta": {"text": word + (" " if i < len(words) - 1 else "")}}}
            yield {"contentBlockStop": {}}
            stop = "end_turn"
        yield {"messageStop": {"stopReason": stop}}
        yield {"metadata": {"usage": {"inputTokens": 1, "outputTokens": 1, "totalTokens": 2},
                            "metrics": {"latencyMs": 1}}}


def save_recipient(store, user_id="local-user", **overrides):
    from coach.schemas import Recipient

    data = {
        "id": "r-maya",
        "name": "Maya",
        "likes": ["pottery", "tea"],
        "brands": ["Fellow"],
        "stores": ["Etsy"],
        "hints": "She just moved into her first apartment.",
        "created_at": "2026-01-01T00:00:00Z",
        "updated_at": "2026-01-01T00:00:00Z",
    }
    data.update(overrides)
    state = store.load(user_id)
    state.recipients = [Recipient.model_validate(data)]
    store.save(user_id, state)
    return state.recipients[0]