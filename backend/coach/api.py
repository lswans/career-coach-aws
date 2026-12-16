"""HTTP API for AWS Holiday Helper.

Local mode has no authentication and binds to 127.0.0.1. The CloudFormation stack sets
COACH_AUTH=cognito, which requires a verified Cognito access token on every user route and derives
the user id from that token. CloudFront is the only public entry point.

The API owns the shared knowledge store. The browser never writes directly to DynamoDB, and an
agent never receives AWS credentials or a way to execute generated code.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import uuid
import weakref
from collections.abc import AsyncIterator, Callable
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .agents import (
    RunLog,
    build_orchestrator,
    extract_gift_ideas,
    now_iso,
    recipient_tool_name,
    run_recipient_shopper,
)
from .auth import AuthError, KeySource, bearer, jwks_client, verify
from .config import Settings, get_settings
from .knowledge import KnowledgeStore, make_store
from .limits import DailyLimits
from .llm import build_model, explain_model_error, model_label, model_status
from .schemas import (
    ChatRequest,
    GiftIdea,
    IdeasRequest,
    KnowledgeState,
    Recipient,
    RecipientsPayload,
    public_state,
)
from .search import WebSearch, make_search

logger = logging.getLogger(__name__)
USER_ID = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}$")
SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
MAX_HISTORY_MESSAGES = 20
ModelFactory = Callable[[str], Any]


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, fields: dict[str, str] | None = None):
        super().__init__(message)
        self.status, self.code, self.message, self.fields = status, code, message, fields


def error_body(code: str, message: str, fields: dict[str, str] | None = None) -> dict[str, Any]:
    body: dict[str, Any] = {"code": code, "message": message}
    if fields:
        body["fields"] = fields
    return {"error": body}


def sse(payload: dict[str, Any]) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


def create_app(
    settings: Settings | None = None,
    store: KnowledgeStore | None = None,
    model_factory: ModelFactory | None = None,
    search: WebSearch | None = None,
    keys: KeySource | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    store = store or make_store(settings)
    search = search or make_search(settings)
    hosted = settings.auth == "cognito"
    signing_keys = (keys or jwks_client(settings)) if hosted else None
    limits = DailyLimits({"build": settings.daily_builds, "chat": settings.daily_chats})

    def default_factory(purpose: str) -> Any:
        return build_model(settings, purpose)

    make_model = model_factory or default_factory
    app = FastAPI(title="AWS Holiday Helper API", version=__version__)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.allowed_origins),
        allow_methods=["GET", "POST", "PUT", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "X-Coach-Auth"],
        allow_private_network=not hosted,
    )

    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(error_body(exc.code, exc.message, exc.fields), status_code=exc.status)

    @app.exception_handler(AuthError)
    async def _auth_error(_: Request, exc: AuthError) -> JSONResponse:
        return JSONResponse(error_body("UNAUTHORIZED", str(exc)), status_code=401)

    @app.exception_handler(RequestValidationError)
    async def _request_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        fields = {".".join(str(p) for p in e["loc"] if p != "body"): e["msg"] for e in exc.errors()}
        return JSONResponse(error_body("VALIDATION_ERROR", "Invalid request.", fields), status_code=422)

    def check_user(request: Request, user_id: str) -> None:
        if not USER_ID.match(user_id):
            raise ApiError(400, "BAD_USER_ID", "user_id must be 2-63 lowercase letters, digits or hyphens.")
        if hosted and verify(bearer(request.headers), settings, signing_keys).user_id != user_id:
            raise ApiError(403, "FORBIDDEN", "You can only open your own Holiday Helper.")

    def spend(kind: str, user_id: str) -> None:
        if hosted and not limits.take(kind, user_id):
            what = "gift searches" if kind == "build" else "chat messages"
            raise ApiError(429, "DAILY_LIMIT", f"You've used today's {what}. Try again tomorrow.")

    # One process, one uvicorn worker: a per-user lock is enough to serialize read-modify-write.
    locks: weakref.WeakValueDictionary[str, asyncio.Lock] = weakref.WeakValueDictionary()
    histories: dict[tuple[str, str], list[dict[str, Any]]] = {}

    def user_lock(user_id: str) -> asyncio.Lock:
        lock = locks.get(user_id)
        if lock is None:
            lock = locks[user_id] = asyncio.Lock()
        return lock

    async def load_state(user_id: str) -> KnowledgeState:
        try:
            return await asyncio.to_thread(store.load, user_id)
        except Exception as exc:
            raise ApiError(503, "KNOWLEDGE_UNAVAILABLE", f"Could not read the knowledge store: {exc}") from exc

    async def save_state(user_id: str, state: KnowledgeState) -> None:
        try:
            await asyncio.to_thread(store.save, user_id, state)
        except Exception as exc:
            raise ApiError(503, "KNOWLEDGE_UNAVAILABLE", f"Could not save the knowledge store: {exc}") from exc

    @app.get("/api/me")
    async def me(request: Request) -> dict[str, Any]:
        if not hosted:
            raise ApiError(404, "NO_SIGN_IN", "This Holiday Helper has no sign-in. Pick a name instead.")
        caller = verify(bearer(request.headers), settings, signing_keys)
        return {"user_id": caller.user_id}

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        status = await asyncio.to_thread(model_status, settings)
        model_id = status.pop("model", settings.active_model_id)
        sign_in: dict[str, Any] = {"mode": settings.auth}
        if hosted:
            sign_in.update(
                region=(settings.cognito_pool_id or "").split("_", 1)[0],
                client_id=settings.cognito_client_id,
            )
        return {
            "status": "ok",
            "version": __version__,
            "provider": settings.provider,
            "model": model_label(model_id),
            "model_id": model_id,
            "model_status": status,
            "knowledge_backend": store.backend,
            "web_search": search.name,
            "auth": sign_in,
            "rules": {"max_recipients": 5, "max_hints_chars": 1200},
        }

    @app.get("/api/users/{user_id}/knowledge")
    async def knowledge(request: Request, user_id: str) -> dict[str, Any]:
        check_user(request, user_id)
        return public_state(await load_state(user_id))

    @app.put("/api/users/{user_id}/recipients")
    async def put_recipients(request: Request, user_id: str, body: RecipientsPayload) -> dict[str, Any]:
        check_user(request, user_id)
        async with user_lock(user_id):
            state = await load_state(user_id)
            old = {r.id: r for r in state.recipients}
            recipients: list[Recipient] = []
            seen: set[str] = set()
            now = now_iso()
            for item in body.recipients:
                rid = item.id or f"r-{uuid.uuid4().hex[:10]}"
                if not re.fullmatch(r"r-[a-z0-9][a-z0-9-]{1,30}", rid) or rid in seen:
                    raise ApiError(422, "VALIDATION_ERROR", "Each person needs a unique valid id.")
                seen.add(rid)
                previous = old.get(rid)
                recipients.append(Recipient(
                    id=rid,
                    name=item.name,
                    likes=item.likes,
                    brands=item.brands,
                    stores=item.stores,
                    hints=item.hints,
                    created_at=previous.created_at if previous else now,
                    updated_at=now,
                ))
            state.recipients = recipients
            keep = {r.id for r in recipients}
            state.ideas = [idea for idea in state.ideas if idea.recipient_id in keep]
            await save_state(user_id, state)
            return public_state(state)

    @app.post("/api/users/{user_id}/ideas")
    async def ideas(request: Request, user_id: str, body: IdeasRequest) -> StreamingResponse:
        check_user(request, user_id)
        state = await load_state(user_id)
        selected = [r for r in state.recipients if body.recipient_id in (None, r.id)]
        if body.recipient_id and not selected:
            raise ApiError(404, "RECIPIENT_NOT_FOUND", "That person is not in your list.")
        if not selected:
            raise ApiError(409, "RECIPIENTS_REQUIRED", "Add at least one person before finding gifts.")
        spend("build", user_id)
        return StreamingResponse(
            idea_stream(user_id, state, selected),
            media_type="text/event-stream",
            headers=SSE_HEADERS,
        )

    async def idea_stream(
        user_id: str, state: KnowledgeState, selected: list[Recipient]
    ) -> AsyncIterator[str]:
        yield sse({"type": "started", "recipient_ids": [r.id for r in selected]})

        async def shop(recipient: Recipient) -> tuple[Recipient, list[GiftIdea], str | None]:
            try:
                text, log = await run_recipient_shopper(
                    recipient=recipient,
                    integrations=state.integrations,
                    model=make_model("chat"),
                    web=search,
                )
                found = await extract_gift_ideas(
                    extraction_model=make_model("extract"),
                    recipient=recipient,
                    agent_text=text,
                    hits=log.for_recipient(recipient.id),
                )
                return recipient, found, None
            except Exception as exc:
                logger.info("gift search failed for %s", recipient.id, exc_info=True)
                return recipient, [], explain_model_error(exc, settings)

        results = await asyncio.gather(*(shop(recipient) for recipient in selected))
        async with user_lock(user_id):
            latest = await load_state(user_id)
            for recipient, found, failure in results:
                latest.ideas = [i for i in latest.ideas if i.recipient_id != recipient.id] + found
                yield sse({
                    "type": "ideas",
                    "recipient_id": recipient.id,
                    "recipient_name": recipient.name,
                    "items": [idea.model_dump(mode="json") for idea in found],
                    **({"message": failure} if failure else {}),
                })
            known = {i.id for i in latest.integrations}
            latest.integrations.extend(i for i in state.integrations if i.id not in known)
            await save_state(user_id, latest)
        yield sse({"type": "done", "knowledge": public_state(latest)})

    @app.post("/api/users/{user_id}/chat")
    async def chat(request: Request, user_id: str, body: ChatRequest) -> StreamingResponse:
        check_user(request, user_id)
        state = await load_state(user_id)
        spend("chat", user_id)
        return StreamingResponse(
            chat_turn(user_id, body, state),
            media_type="text/event-stream",
            headers=SSE_HEADERS,
        )

    async def chat_turn(user_id: str, body: ChatRequest, state: KnowledgeState) -> AsyncIterator[str]:
        log = RunLog()
        key = (user_id, body.session_id)
        history = list(histories.get(key, []))
        roster = [
            {"recipient_id": r.id, "name": r.name, "tool": recipient_tool_name(r.id)}
            for r in state.recipients
        ]
        yield sse({"type": "agents", "items": roster})
        try:
            orchestrator = build_orchestrator(
                state=state,
                model_factory=make_model,
                web=search,
                log=log,
                messages=history,
            )
            final = ""
            streamed = ""
            tools: list[str] = []
            seen_tools: set[str] = set()
            async for event in orchestrator.stream_async(body.message):
                text = event.get("data")
                if isinstance(text, str) and text:
                    streamed += text
                    yield sse({"type": "delta", "text": text})
                current = event.get("current_tool_use")
                if isinstance(current, dict) and current.get("name"):
                    name = str(current["name"])
                    tool_key = str(current.get("toolUseId") or name)
                    if tool_key not in seen_tools:
                        seen_tools.add(tool_key)
                        tools.append(name)
                        yield sse({"type": "tool", "name": name, "label": tool_label(name, state)})
                if "result" in event:
                    final = str(event["result"]).strip()
        except Exception as exc:  # noqa: BLE001 - the stream has started, so the error goes in-band
            yield sse({"type": "error", "message": explain_model_error(exc, settings)})
            return

        if log.products:
            unique: dict[str, dict[str, str]] = {}
            for hit in log.products:
                unique.setdefault(hit.url, {"title": hit.title, "url": hit.url})
            yield sse({"type": "sources", "items": list(unique.values())})
        if log.integrations_added:
            async with user_lock(user_id):
                latest = await load_state(user_id)
                known = {i.id for i in latest.integrations}
                latest.integrations.extend(i for i in state.integrations if i.id not in known)
                await save_state(user_id, latest)

        answer = final or streamed
        new_history = [
            *history,
            {"role": "user", "content": [{"text": body.message}]},
            {"role": "assistant", "content": [{"text": answer}]},
        ]
        histories[key] = new_history[-MAX_HISTORY_MESSAGES:]
        yield sse({"type": "done", "text": answer, "tools": tools})

    if settings.static_dir:
        app.mount("/", StaticFiles(directory=settings.static_dir, html=True), name="site")

    return app


def tool_label(name: str, state: KnowledgeState) -> str:
    for recipient in state.recipients:
        if name == recipient_tool_name(recipient.id):
            return f"{recipient.name}'s shopper"
    return {
        "search_retailer": "Retailer search",
        "list_retailers": "Retailer list",
        "register_retailer": "Add retailer",
    }.get(name, name)