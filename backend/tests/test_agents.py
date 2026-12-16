from __future__ import annotations

import asyncio

from coach.agents import (
    RunLog,
    build_orchestrator,
    extract_gift_ideas,
    product_url_allowed,
    public_domain,
    recipient_prompt,
    recipient_tool_name,
    retailer_results,
    run_recipient_shopper,
)
from coach.knowledge import default_state
from coach.schemas import GiftSuggestion, Recipient
from coach.search import SearchResult
from tests.conftest import (
    FakeGiftExtractor,
    FakeSearch,
    ScriptedChatModel,
    save_recipient,
)

ETSY_HIT = SearchResult(
    "Handmade speckled mug",
    "https://www.etsy.com/listing/123456/handmade-speckled-mug",
    "A small-batch stoneware mug for tea and slow mornings.",
)


def test_product_urls_must_be_https_on_the_retailers_domain():
    etsy = next(i for i in default_state().integrations if i.id == "etsy")
    assert product_url_allowed(ETSY_HIT.url, etsy)
    assert not product_url_allowed("http://www.etsy.com/listing/123456/mug", etsy)
    assert not product_url_allowed("https://evil.example/listing/123456/mug", etsy)
    assert not product_url_allowed("https://www.etsy.com/search?q=mug", etsy)
    assert not product_url_allowed("https://www.etsy.com.evil.example/listing/123456/mug", etsy)


def test_custom_domains_reject_local_and_non_dns_values():
    assert public_domain("UncommonGoods.com") == "uncommongoods.com"
    assert public_domain("https://uncommongoods.com") is None
    assert public_domain("localhost") is None
    assert public_domain("127.0.0.1") is None
    assert public_domain("shop.internal") is None


def test_retailer_results_are_filtered_and_source_numbered():
    integration = next(i for i in default_state().integrations if i.id == "etsy")
    search = FakeSearch({"pottery": [
        ETSY_HIT,
        SearchResult("Search page", "https://www.etsy.com/search?q=pottery", "not a product"),
        SearchResult("Other host", "https://example.com/listing/1", "not Etsy"),
    ]})
    results = retailer_results(search, integration, "pottery")
    assert [r.url for r in results] == [ETSY_HIT.url]
    log = RunLog()
    rows = log.add_products("r-maya", "Etsy", results)
    assert rows[0]["source"] == 0 and log.for_recipient("r-maya")[0].url == ETSY_HIT.url
    assert log.add_products("r-maya", "Etsy", results) == []  # de-duplicated


def test_recipient_prompt_contains_only_that_person():
    maya = Recipient(id="r-maya", name="Maya", likes=["pottery"], hints="New apartment")
    prompt = recipient_prompt(maya)
    assert "Maya" in prompt and "pottery" in prompt and "New apartment" in prompt
    assert "Alex" not in prompt


def test_recipient_agent_calls_search_and_observes_only_real_links(store):
    recipient = save_recipient(store)
    search = FakeSearch({"pottery": [ETSY_HIT]})
    model = ScriptedChatModel([
        {"tool": "search_retailer", "input": {"retailer": "etsy", "query": "pottery tea"}},
        {"text": "A handmade mug fits Maya's pottery interest."},
    ])

    async def run():
        return await run_recipient_shopper(
            recipient=recipient, integrations=store.load("local-user").integrations,
            model=model, web=search,
        )

    text, log = asyncio.run(run())
    assert "handmade mug" in text
    assert [p.url for p in log.products] == [ETSY_HIT.url]
    assert model.calls[1]["tools"] == [
        "search_retailer", "list_retailers", "register_retailer"
    ]


def test_orchestrator_gets_one_agent_tool_per_person(store):
    save_recipient(store)
    state = store.load("local-user")
    state.recipients.append(Recipient(id="r-alex", name="Alex", likes=["climbing"]))
    models = [ScriptedChatModel(), ScriptedChatModel(), ScriptedChatModel()]

    orchestrator = build_orchestrator(
        state=state,
        model_factory=lambda purpose: models.pop(0),
        web=FakeSearch(),
        log=RunLog(),
    )
    assert recipient_tool_name("r-maya") == "shop_for_r_maya"
    # One specialist model per recipient, then one for the orchestrator itself.
    assert len(models) == 0
    assert orchestrator.name == "holiday-helper-orchestrator"


def test_extraction_uses_only_observed_urls_and_15_words(store):
    recipient = save_recipient(store)
    log = RunLog()
    log.add_products(recipient.id, "Etsy", [ETSY_HIT])
    extractor = FakeGiftExtractor()

    ideas = asyncio.run(extract_gift_ideas(
        extraction_model=extractor,
        recipient=recipient,
        agent_text="The handmade mug is a good fit.",
        hits=log.for_recipient(recipient.id),
    ))
    assert len(ideas) == 1
    idea = ideas[0]
    assert idea.url == ETSY_HIT.url and idea.retailer == "Etsy"
    assert len(idea.description.split()) == 15
    assert "OBSERVED PRODUCT LINKS" in extractor.prompts[0]


def test_bad_source_index_falls_back_to_real_search_results(store):
    recipient = save_recipient(store)
    log = RunLog()
    log.add_products(recipient.id, "Etsy", [ETSY_HIT])
    extractor = FakeGiftExtractor(GiftSuggestion(source_index=99, title="Fake", description="Fake"))
    ideas = asyncio.run(extract_gift_ideas(
        extraction_model=extractor, recipient=recipient, agent_text="", hits=log.for_recipient(recipient.id),
    ))
    assert [i.url for i in ideas] == [ETSY_HIT.url]
    assert len(ideas[0].description.split()) <= 15