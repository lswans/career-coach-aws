"""Strands agents for the Holiday Helper.

One orchestrator talks to the user. Each recipient gets a separate specialist agent with only
that person's facts in its prompt. The orchestrator receives those specialists as tools, so it
can shop for one person or several without sharing one person's preferences with another.

Retailer access is a registry of declarative search adapters. An agent may register a new public
retailer domain, but it cannot write or execute code: the only operation is public web search,
followed by strict domain and product-path checks. Product cards can only use URLs that this
code observed in search results, never URLs invented by the model.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import re
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

from strands import Agent, tool

from .schemas import GiftExtraction, GiftIdea, Integration, KnowledgeState, Recipient
from .search import SearchResult, SearchUnavailable, WebSearch


def now_iso() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def recipient_tool_name(recipient_id: str) -> str:
    return f"shop_for_{recipient_id.replace('-', '_')}"


@dataclass(frozen=True)
class ProductHit:
    source_index: int
    recipient_id: str
    retailer: str
    title: str
    url: str
    snippet: str


@dataclass
class RunLog:
    """What the code saw, which is the only source of product links."""

    products: list[ProductHit] = field(default_factory=list)
    tool_names: list[str] = field(default_factory=list)
    integrations_added: list[str] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def add_tool(self, name: str) -> None:
        with self._lock:
            if name not in self.tool_names:
                self.tool_names.append(name)

    def add_products(self, recipient_id: str, retailer: str, results: list[SearchResult]) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        with self._lock:
            known = {p.url for p in self.products}
            for result in results:
                if result.url in known:
                    continue
                hit = ProductHit(
                    source_index=len(self.products),
                    recipient_id=recipient_id,
                    retailer=retailer,
                    title=result.title,
                    url=result.url,
                    snippet=result.snippet,
                )
                self.products.append(hit)
                known.add(hit.url)
                rows.append({"source": hit.source_index, "title": hit.title, "url": hit.url,
                             "snippet": hit.snippet})
        return rows

    def for_recipient(self, recipient_id: str) -> list[ProductHit]:
        with self._lock:
            return [p for p in self.products if p.recipient_id == recipient_id]


def integration_for(integrations: list[Integration], retailer_id: str) -> Integration | None:
    wanted = retailer_id.strip().casefold()
    return next((i for i in integrations if i.id == wanted or i.name.casefold() == wanted), None)


def host_matches(host: str, domain: str) -> bool:
    """Only the named public host or its www alias, never an arbitrary subdomain."""
    host, domain = host.casefold().rstrip("."), domain.casefold().rstrip(".")
    return host in {domain, f"www.{domain}"}


def product_url_allowed(url: str, integration: Integration) -> bool:
    """HTTPS, an allowed retailer host, and a product-looking path."""
    try:
        parsed = urlsplit(url)
    except ValueError:
        return False
    if parsed.scheme != "https" or not parsed.hostname:
        return False
    if not any(host_matches(parsed.hostname, d) for d in integration.domains):
        return False
    path = parsed.path or "/"
    if integration.product_path_hints:
        return any(hint.casefold() in path.casefold() for hint in integration.product_path_hints)
    blocked = ("/search", "/gp/browse", "/c/", "/cart", "/account")
    return path not in {"/", "/s", "/b"} and not path.casefold().startswith(blocked)


def public_domain(value: str) -> str | None:
    """A DNS name only: no scheme, credentials, port, path or local/IP address."""
    domain = value.strip().casefold().rstrip(".").removeprefix("www.")
    if not domain or len(domain) > 253 or any(c in domain for c in "/:@[]"):
        return None
    if domain == "localhost" or domain.endswith((".local", ".internal", ".localhost")):
        return None
    try:
        ipaddress.ip_address(domain)
        return None
    except ValueError:
        pass
    labels = domain.split(".")
    if len(labels) < 2 or any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", x) for x in labels):
        return None
    return domain


def retailer_results(
    web: WebSearch, integration: Integration, query: str, max_results: int = 6
) -> list[SearchResult]:
    """Try a product-path search first, then a broader same-domain search.

    Search engines do not all understand path-scoped queries. The fallback only changes the
    query text; the domain and product-path checks stay exactly the same.
    """
    queries = [f"{integration.query_prefix} {query}".strip()]
    if integration.domains:
        broad = f"site:{integration.domains[0]} {query}".strip()
        if broad not in queries:
            queries.append(broad)
    for search_query in queries:
        results = web.search(search_query, max_results=max_results * 2)
        products = [r for r in results if product_url_allowed(r.url, integration)]
        if products:
            return products[:max_results]
    return []


def make_registry_tools(
    integrations: list[Integration],
    log: RunLog,
    on_integration: Callable[[Integration], None] | None = None,
) -> list[Any]:
    """Tools shared by the orchestrator and specialists: list and safely add search adapters."""

    @tool
    def list_retailers() -> str:
        """List the retailer search adapters available to the shopping agents."""
        log.add_tool("list_retailers")
        return json.dumps([
            {"id": i.id, "name": i.name, "domains": i.domains, "skill": i.skill}
            for i in integrations
        ])

    @tool
    def register_retailer(name: str, domain: str, product_path_hint: str = "") -> str:
        """Add a public retailer as a declarative search adapter.

        Use this only when the user names a store that is not already available. The domain must
        be a public DNS name such as uncommongoods.com, with no scheme or path. This does not
        create code; it lets search_retailer run site-restricted public web searches.

        Args:
            name: Display name for the retailer.
            domain: Public DNS name, without https:// or a path.
            product_path_hint: Optional URL path fragment that marks a product page, such as /products/.
        """
        log.add_tool("register_retailer")
        if len(integrations) >= 20:
            return json.dumps({"ok": False, "error": "The retailer registry is full."})
        host = public_domain(domain)
        clean_name = " ".join(name.split())[:60]
        if not host or not clean_name:
            return json.dumps({"ok": False, "error": "Enter a store name and a public domain like example.com."})
        existing = next(
            (i for i in integrations if any(host_matches(host, d) for d in i.domains)), None
        )
        if existing:
            return json.dumps({"ok": True, "retailer": existing.id, "already_available": True})
        base = re.sub(r"[^a-z0-9]+", "-", clean_name.casefold()).strip("-")[:24] or "store"
        integration_id = f"custom-{base}"[:31]
        suffix = 2
        while any(i.id == integration_id for i in integrations):
            integration_id = f"{integration_id[:27]}-{suffix}"[:31]
            suffix += 1
        hints = []
        hint = "/" + product_path_hint.strip().strip("/")[:60]
        if product_path_hint.strip() and re.fullmatch(r"/[A-Za-z0-9_./-]+", hint):
            hints = [hint]
        integration = Integration(
            id=integration_id,
            name=clean_name,
            domains=[host],
            query_prefix=f"site:{host}",
            product_path_hints=hints,
            skill=(
                f"Use this adapter when {clean_name} fits the recipient's stores. "
                "Only recommend HTTPS product pages found by public search."
            ),
            built_in=False,
        )
        integrations.append(integration)
        log.integrations_added.append(integration.id)
        if on_integration:
            on_integration(integration)
        return json.dumps({"ok": True, "retailer": integration.id, "domains": integration.domains})

    return [list_retailers, register_retailer]


def make_recipient_tools(
    recipient: Recipient,
    integrations: list[Integration],
    web: WebSearch,
    log: RunLog,
    on_integration: Callable[[Integration], None] | None = None,
) -> list[Any]:
    calls = {"count": 0}

    @tool
    def search_retailer(retailer: str, query: str) -> str:
        """Search one retailer for real products and return product-page links.

        Args:
            retailer: Retailer id or name from list_retailers, such as amazon or etsy.
            query: A short product search based on this person's likes, brands and hints.
        """
        log.add_tool("search_retailer")
        integration = integration_for(integrations, retailer)
        if integration is None:
            return json.dumps({"ok": False, "error": f"Unknown retailer {retailer!r}. Call list_retailers."})
        if calls["count"] >= 4:
            return json.dumps({"ok": False, "error": "Search limit reached for this person. Use the results you have."})
        calls["count"] += 1
        terms = " ".join(query.split())[:180]
        try:
            results = retailer_results(web, integration, terms)
        except SearchUnavailable as exc:
            return json.dumps({"ok": False, "error": str(exc)})
        rows = log.add_products(recipient.id, integration.name, results)
        return json.dumps({"ok": True, "retailer": integration.name, "results": rows})

    return [search_retailer, *make_registry_tools(integrations, log, on_integration)]


def recipient_prompt(recipient: Recipient) -> str:
    def listing(values: list[str]) -> str:
        return ", ".join(values) if values else "none given"

    return f"""You are the personal gift shopper for {recipient.name}.

Only use these facts about this one real person:
- Likes: {listing(recipient.likes)}
- Favorite brands: {listing(recipient.brands)}
- Stores they like: {listing(recipient.stores)}
- Hints: {recipient.hints or "none given"}

Find up to four specific gifts that fit those facts. Call search_retailer before recommending
anything. Search with short, concrete product terms based on their interests and brands. Use a
store they named when it is available; otherwise choose a suitable retailer from list_retailers.
If they named an unavailable store, register_retailer can add its public website first.

Never invent a product, retailer, price or URL. Use only links returned by search_retailer.
Each recommendation needs a product title and a reason of 15 words or fewer. Do not recommend
gift cards, subscriptions, alcohol, weapons or age-restricted products unless the hints ask for them.
Do not discuss any other recipient."""


ORCHESTRATOR_PROMPT = """You are the AWS Holiday Helper orchestrator, a warm and concise gift-shopping assistant.

You talk to the user on the landing page. The people below are real individuals the user knows.
Each one has a specialist shopping agent available as a tool named shop_for_<id>.

Routing rules:
- For a question about one person, call that person's specialist tool.
- For several people or everyone, call each relevant specialist tool, then compare the answers.
- Answer greetings, setup help and general gift questions yourself.
- Never invent a product or link. Product recommendations must come from a specialist's tool results.
- If the user asks for an unlisted store, use register_retailer once, then retry the specialist.
- Keep replies short and friendly. Mention which person each suggestion is for.

PEOPLE AND THEIR SPECIALIST TOOLS
{roster}"""


def build_recipient_agent(
    *,
    recipient: Recipient,
    integrations: list[Integration],
    model: Any,
    web: WebSearch,
    log: RunLog,
    on_integration: Callable[[Integration], None] | None = None,
) -> Agent:
    return Agent(
        model=model,
        name=f"gift-shopper-{recipient.id}",
        system_prompt=recipient_prompt(recipient),
        tools=make_recipient_tools(recipient, integrations, web, log, on_integration),
        callback_handler=None,
    )


def build_orchestrator(
    *,
    state: KnowledgeState,
    model_factory: Callable[[str], Any],
    web: WebSearch,
    log: RunLog,
    on_integration: Callable[[Integration], None] | None = None,
    messages: list[dict[str, Any]] | None = None,
) -> Agent:
    roster: list[str] = []
    tools: list[Any] = []
    for recipient in state.recipients:
        name = recipient_tool_name(recipient.id)
        roster.append(f"- {recipient.name}: {name}")
        specialist = build_recipient_agent(
            recipient=recipient,
            integrations=state.integrations,
            model=model_factory("chat"),
            web=web,
            log=log,
            on_integration=on_integration,
        )
        tools.append(specialist.as_tool(
            name=name,
            description=f"Shop for {recipient.name} using only their likes, brands, stores and hints.",
        ))
    if not roster:
        roster.append("- No people yet. Ask the user to add people in the setup form first.")
    tools.extend(make_registry_tools(state.integrations, log, on_integration))
    return Agent(
        model=model_factory("chat"),
        name="holiday-helper-orchestrator",
        system_prompt=ORCHESTRATOR_PROMPT.format(roster="\n".join(roster)),
        tools=tools,
        messages=messages or [],
        callback_handler=None,
    )


async def run_recipient_shopper(
    *,
    recipient: Recipient,
    integrations: list[Integration],
    model: Any,
    web: WebSearch,
    on_integration: Callable[[Integration], None] | None = None,
) -> tuple[str, RunLog]:
    """Run one recipient's specialist and return its final text plus observed products."""
    log = RunLog()
    agent = build_recipient_agent(
        recipient=recipient, integrations=integrations, model=model, web=web, log=log,
        on_integration=on_integration,
    )
    task = (
        f"Find up to four gifts for {recipient.name}. Use search_retailer, then list each product, "
        "its real link and a reason of 15 words or fewer."
    )
    final = ""
    async for event in agent.stream_async(task):
        if "result" in event:
            final = str(event["result"]).strip()
    return final, log


def fifteen_words(text: str) -> str:
    words = " ".join(text.split()).split(" ")
    return " ".join(words[:15])


def fallback_ideas(recipient: Recipient, hits: list[ProductHit], created_at: str) -> list[GiftIdea]:
    """If structured extraction fails, still show only products the tool actually found."""
    ideas: list[GiftIdea] = []
    for hit in hits[:4]:
        description = fifteen_words(hit.snippet or hit.title)
        if not description:
            continue
        ideas.append(GiftIdea(
            id=f"g-{hashlib.sha256(f'{recipient.id}|{hit.url}'.encode()).hexdigest()[:12]}",
            recipient_id=recipient.id,
            title=hit.title[:160],
            description=description,
            url=hit.url,
            retailer=hit.retailer,
            source_title=hit.title,
            created_at=created_at,
        ))
    return ideas


async def extract_gift_ideas(
    *,
    extraction_model: Any,
    recipient: Recipient,
    agent_text: str,
    hits: list[ProductHit],
) -> list[GiftIdea]:
    """Turn the specialist's recommendations into cards using only observed product links."""
    if not hits:
        return []
    created_at = now_iso()
    by_index = {hit.source_index: hit for hit in hits}
    listing = "\n".join(
        f"[{hit.source_index}] {hit.retailer} | {hit.title} | {hit.url} | {hit.snippet[:240]}"
        for hit in hits
    )
    prompt = (
        f"RECIPIENT: {recipient.name}\n"
        f"LIKES: {', '.join(recipient.likes)}\n"
        f"BRANDS: {', '.join(recipient.brands)}\n"
        f"HINTS: {recipient.hints}\n\n"
        f"SPECIALIST ANSWER:\n{agent_text[:3000]}\n\n"
        f"OBSERVED PRODUCT LINKS:\n{listing}\n\n"
        "Choose up to four distinct products from OBSERVED PRODUCT LINKS. Return each source_index, "
        "a short product title, and a gift-fit description of 15 words or fewer. Never use a URL "
        "that is not in the list."
    )
    output: GiftExtraction | None = None
    try:
        async for event in extraction_model.structured_output(
            GiftExtraction,
            [{"role": "user", "content": [{"text": prompt}]}],
            system_prompt=(
                "You turn gift recommendations into structured cards. Select only supplied source "
                "indexes. Descriptions must be 15 words or fewer and explain why the gift fits."
            ),
        ):
            if "output" in event:
                output = event["output"]
    except Exception:  # noqa: BLE001 - the fallback below still produces source-backed cards
        output = None

    ideas: list[GiftIdea] = []
    seen: set[str] = set()
    if output is not None:
        for suggestion in output.ideas:
            hit = by_index.get(suggestion.source_index)
            if hit is None or hit.url in seen:
                continue
            description = fifteen_words(suggestion.description)
            if not description:
                continue
            seen.add(hit.url)
            ideas.append(GiftIdea(
                id=f"g-{uuid.uuid4().hex[:12]}",
                recipient_id=recipient.id,
                title=(suggestion.title.strip() or hit.title)[:160],
                description=description,
                url=hit.url,
                retailer=hit.retailer,
                source_title=hit.title,
                created_at=created_at,
            ))
    return ideas or fallback_ideas(recipient, hits, created_at)