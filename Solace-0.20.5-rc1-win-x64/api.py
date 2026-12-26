"""Loopback-only, single-owner REST interface. Start with python api.py."""
import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
import secrets
import socket
import sys
import time
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import FileResponse, JSONResponse
from fastapi.security import HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, WithJsonSchema
from starlette.middleware.trustedhost import TrustedHostMiddleware
from swagger_ui_bundle import swagger_ui_path
import uvicorn

import auth
import diagnostics
import vault_backups
import error_tracking
from configuration import HOST, preflight
import speech_input
from voice_preferences import Playback, Preferences
from starlette.concurrency import run_in_threadpool
from api_auth import Clients, Grant, GrantRequest, Issued
import security_audit as audit
from background import Tasks
from chat_stream import stream_response
from conversations import Conversations, Conflict, context
from privacy import check, contains_credential, PrivacyError
from document_rag import DocumentIndex
from local_provider import LocalProvider
from memory import Memory
from permissions import route_allowed
from resource_monitor import ResourceMonitor, using_monitor
from semantic_memory import SemanticMemory
from session_cache import SessionCache, using_cache
from tools import execute_tool

PREFIX = "/api/v1"

ASSETS = Path(swagger_ui_path)
WEB = Path(__file__).with_name("web")
UI = {"/", "/app.css", "/app.js", "/capture.js"}
PUBLIC = UI | {"/health", "/docs", "/openapi.json", "/swagger.js", "/swagger.css", "/favicon.png"}


class SpeechOutput(Playback):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)
    text: str = Field(min_length=1, max_length=1200)


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)
    question: str = Field(min_length=1, max_length=8000)


class Query(Question):
    mode: Literal["local", "memory", "documents"] = "local"


class Answer(BaseModel):
    answer: str


class PriorTurn(Question):
    answer: str = Field(max_length=1600)


class ChatQuery(Query):
    history: list[PriorTurn] = Field(default_factory=list, max_length=4)


class SavedQuery(Query):
    id: str = Field(default="", pattern="^([a-f0-9]{32})?$")
    revision: int = Field(default=0, ge=0)


class Passage(BaseModel):
    filename: str
    location: str
    text: str
    score: float


class Job(BaseModel):
    id: int
    status: str
    answer: Annotated[str | None, WithJsonSchema({"type": "string", "nullable": True})] = None


class Runtime:
    def __init__(self, identity, token, clock):
        self.owner, self.version = identity
        self.token = token.encode("ascii")
        self.clock = clock
        self.clients = Clients(clock)
        self.last = clock()
        self.cache = SessionCache()
        self.monitor = ResourceMonitor()
        self.tasks = None

    def valid(self):
        if not self.token:
            return False
        if self.clock() - self.last >= auth.IDLE_SECONDS:
            self.close("idle")
            return False
        try:
            if self.owner._load()["salt"] == self.version:
                return True
        except Exception:
            pass
        self.close("revoked")
        return False

    def close(self, reason="closed"):
        if not self.token:
            return
        self.token = b""
        self.clients.entries.clear()
        self.cache.clear(close=True)
        if self.tasks is not None:
            self.tasks.close()
        self.monitor.close()
        audit.record("session", reason)

    async def watchdog(self):
        while self.token:
            await asyncio.sleep(1)
            if not self.valid():
                return

    async def daily_backups(self):
        while self.token:
            await asyncio.sleep(60)
            if self.token and self.backup_day != vault_backups.today():
                self.backup_day = await asyncio.to_thread(vault_backups.run_daily, self.memory.db_path.parent)


def require_access(request: Request, *required):
    scopes = request.state.scopes
    if scopes is not None and (not required or not scopes.issuperset(required)):
        audit.record("api", "denied")
        raise HTTPException(403, "Insufficient permissions")


async def owner_only(request: Request):
    require_access(request)


def require_route(mode):
    if not route_allowed("memory" if mode == "memory" else "local"):
        raise HTTPException(403, "Route disabled")


def create_app(identity, token, *, clock=time.monotonic, mobile=None):
    runtime = Runtime(identity, token, clock)

    @asynccontextmanager
    async def lifespan(app):
        if not runtime.valid():
            raise RuntimeError("Owner session unavailable")
        runtime.monitor.start()
        try:
            with using_cache(runtime.cache), using_monitor(runtime.monitor):
                runtime.memory = Memory()
                runtime.backup_day = await asyncio.to_thread(vault_backups.run_daily, runtime.memory.db_path.parent)
                runtime.history = Conversations(runtime.memory.db_path.parent)
                runtime.voice_path = runtime.memory.db_path.parent / "voice.settings"
                runtime.tasks = Tasks(runtime.memory)
            runtime.last = clock()
            audit.record("session", "opened")
            watcher = asyncio.create_task(runtime.watchdog())
            backups = asyncio.create_task(runtime.daily_backups())
            try:
                yield
            finally:
                watcher.cancel()
                backups.cancel()
                await asyncio.gather(watcher, backups, return_exceptions=True)
        finally:
            runtime.close()

    app = FastAPI(title="Personal AI Assistant", version="1.0.0",
                  docs_url=None, redoc_url=None, lifespan=lifespan)
    # The offline Swagger UI 4 bundle expects OpenAPI 3.0 and nullable fields.
    app.openapi_version = "3.0.3"
    hosts = [mobile.host] if mobile else [HOST, "localhost"]
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)
    if mobile:
        app.state.grant = runtime.clients.issue(GrantRequest(scopes=mobile.scopes, ttl_seconds=300))
    private = APIRouter(prefix=PREFIX, dependencies=[Depends(HTTPBearer())])
    owner = APIRouter(prefix=PREFIX, dependencies=[Depends(HTTPBearer()), Depends(owner_only)])

    @app.exception_handler(RequestValidationError)
    async def invalid(request, error):
        # Never echo request fragments from validation errors.
        return JSONResponse({"detail": "Invalid request. See /docs for the expected fields."}, 422)

    def unauthorized():
        return JSONResponse({"detail": "Owner session required"}, 401,
                            headers={"WWW-Authenticate": "Bearer", "Cache-Control": "no-store"})

    @app.middleware("http")
    async def guard(request: Request, call_next):
        response = await dispatch(request, call_next)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    async def dispatch(request: Request, call_next):
        peer = mobile.peer if mobile else HOST
        if request.client is None or request.client.host != peer:
            return JSONResponse({"detail": "Peer denied"}, 403)
        if mobile and (request.url.scheme != "https" or "origin" in request.headers
                       or request.url.path not in {PREFIX + "/chat", PREFIX + "/time"}):
            return JSONResponse({"detail": "Mobile route denied"}, 403)
        host = request.headers.get("host", "")
        origin = request.headers.get("origin")
        if (len(request.headers.getlist("host")) != 1 or len(request.headers.getlist("origin")) > 1
                or (origin is not None and origin != "http://" + host)):
            return JSONResponse({"detail": "Cross-origin requests disabled"}, 403)
        protected = request.url.path not in PUBLIC
        if protected:
            scheme, _, supplied = request.headers.get("authorization", "").partition(" ")
            supplied = supplied.encode("latin-1")
            is_owner = mobile is None and bool(runtime.token) and secrets.compare_digest(supplied, runtime.token)
            client = None if is_owner else runtime.clients.identify(supplied)
            if (scheme.lower() != "bearer" or len(request.headers.getlist("authorization")) != 1
                    or not (is_owner or client) or not runtime.valid()):
                audit.record("api", "denied")
                return unauthorized()
            request.state.scopes = None if is_owner else client[1]
            request.state.client_id = None if is_owner else client[0]
            if is_owner and request.url.path not in {PREFIX + "/session", PREFIX + "/speech/wake"}:
                runtime.last = clock()
            if request.method == "POST":
                length = request.headers.get("content-length", "")
                limit = {PREFIX + "/speech": speech_input.MAX_BYTES,
                         PREFIX + "/speech/wake": speech_input.WAKE_BYTES}.get(request.url.path, 65536)
                if not length.isdecimal() or len(length) > 6 or int(length) > limit or "transfer-encoding" in request.headers:
                    return JSONResponse({"detail": "Invalid or excessive request length"}, 413)
        try:
            with using_cache(runtime.cache), using_monitor(runtime.monitor):
                response = await call_next(request)
        except Exception as error:
            audit.record("api", "failed")
            reference = error_tracking.capture("api", error)
            headers = {"Cache-Control": "no-store"}
            if reference and protected and is_owner:
                headers["X-Error-ID"] = str(reference)
            return JSONResponse({"detail": "Assistant service unavailable"}, 503, headers=headers)
        if protected:
            if client and client[0] not in runtime.clients.active():
                return unauthorized()
            if not runtime.valid() and response.status_code != 204:
                return unauthorized()
            if response.headers.get("content-type") != "application/x-ndjson":
                audit.record("api", "success" if response.status_code < 400 else "invalid")
        if request.url.path in UI:
            response.headers["Permissions-Policy"] = "microphone=(self), camera=()"
            response.headers["Content-Security-Policy"] = (
                "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
                "media-src blob:; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
        return response

    @app.get("/", include_in_schema=False)
    async def home():
        return FileResponse(WEB / "index.html", media_type="text/html")

    @app.get("/app.css", include_in_schema=False)
    async def styles_web():
        return FileResponse(WEB / "app.css", media_type="text/css")

    @app.get("/app.js", include_in_schema=False)
    async def script_web():
        return FileResponse(WEB / "app.js", media_type="application/javascript")

    @app.get("/capture.js", include_in_schema=False)
    async def capture_worklet():
        return FileResponse(WEB / "capture.js", media_type="application/javascript")

    def protect_input(request, *texts):
        bearer = request.headers["authorization"].partition(" ")[2]
        if any(contains_credential(text, bearer) for text in texts):
            audit.record("privacy", "blocked")
            raise HTTPException(422, "Remove credentials and try again.")

    def installed_voices():
        try:
            return speech_input.voices()
        except speech_input.SpeechBusy:
            raise HTTPException(429, "Speech service busy") from None
        except Exception as error:
            error_tracking.capture("speech", error)
            raise HTTPException(503, "Cannot load Windows voices") from None

    @private.get("/speech/voices")
    def voices(request: Request) -> list[str]:
        require_access(request, "chat")
        require_route("local")
        return list(installed_voices())

    @owner.get("/speech/preferences")
    def preferences() -> Preferences:
        return Preferences.load(runtime.voice_path)

    @owner.post("/speech/preferences")
    def save_preferences(body: Preferences) -> Preferences:
        require_route("local")
        if body.voice and body.voice not in installed_voices():
            raise HTTPException(422, "Voice unavailable")
        body.save(runtime.voice_path)
        return body

    @private.post("/speech/synthesize", response_class=Response,
                  responses={200: {"content": {"audio/wav": {}}}})
    def synthesize(body: SpeechOutput, request: Request):
        """Render plain text with the installed Windows desktop voice."""
        require_access(request, "chat")
        require_route("local")
        protect_input(request, body.text)
        if body.voice and body.voice not in installed_voices():
            raise HTTPException(422, "Voice unavailable")
        try:
            audio = speech_input.synthesize(body.text, body.rate, body.voice)
        except speech_input.SpeechBusy:
            raise HTTPException(429, "Speech service busy") from None
        except Exception as error:
            error_tracking.capture("speech", error)
            raise HTTPException(503, "Windows voice unavailable") from None
        return Response(audio, media_type="audio/wav")

    async def recognize_clip(request, limit, operation):
        require_access(request, "chat")
        require_route("local")
        if request.headers.get("content-type") != speech_input.CONTENT_TYPE:
            raise HTTPException(415, "Expected application/octet-stream")
        audio = await request.body()
        if not 8000 <= len(audio) <= limit or len(audio) % 2:
            raise HTTPException(422, "Invalid recording length")
        try:
            return await run_in_threadpool(operation, audio)
        except speech_input.SpeechBusy:
            raise HTTPException(429, "Speech recognizer busy") from None
        except Exception as error:
            error_tracking.capture("speech", error)
            raise HTTPException(503, "Windows speech recognition unavailable") from None

    @private.post("/speech/wake")
    async def wake(request: Request) -> dict[str, bool]:
        """Check a short PCM clip for Hey Solace without returning a transcript."""
        return {"matched": await recognize_clip(request, speech_input.WAKE_BYTES, speech_input.wake_match)}

    @private.post("/speech")
    async def speech(request: Request):
        """Transcribe 0.25–30 seconds of raw 16 kHz mono PCM signed 16-bit LE."""
        text = await recognize_clip(request, speech_input.MAX_BYTES, speech_input.transcribe)
        if not text:
            raise HTTPException(422, "No speech recognized")
        return {"text": text}

    @private.get("/session")
    async def session_info(request: Request):
        """Check access without extending the owner's idle timer."""
        scopes = request.state.scopes
        return {"owner": scopes is None,
                "scopes": sorted(scopes) if scopes is not None else ["chat", "memory", "documents", "time"]}

    @owner.get("/ready", responses={503: {"description": "Local dependencies unavailable"}})
    def ready():
        result = diagnostics.readiness(runtime.memory)
        return JSONResponse(result, 200 if result["status"] == "ready" else 503)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/docs", include_in_schema=False)
    def docs():
        return get_swagger_ui_html(openapi_url="/openapi.json", title="Assistant API",
                                   swagger_js_url="/swagger.js", swagger_css_url="/swagger.css",
                                   swagger_favicon_url="/favicon.png",
                                   swagger_ui_parameters={"validatorUrl": None, "persistAuthorization": False})

    @app.get("/swagger.js", include_in_schema=False)
    def script():
        return FileResponse(ASSETS / "swagger-ui-bundle.js", media_type="application/javascript")

    @app.get("/swagger.css", include_in_schema=False)
    def styles():
        return FileResponse(ASSETS / "swagger-ui.css")

    @app.get("/favicon.png", include_in_schema=False)
    def favicon():
        return FileResponse(ASSETS / "favicon-32x32.png")

    def authorize_chat(body, request):
        require_access(request, "chat")
        if body.mode != "local":
            require_access(request, body.mode)
        require_route(body.mode)
        protect_input(request, body.question)
        if isinstance(body, ChatQuery):
            for turn in body.history:
                protect_input(request, turn.question, turn.answer)

    def generate(body, turns, emit=None):
        local = LocalProvider(context(turns, body.mode))
        local.on_chunk = emit
        if body.mode == "memory":
            answer = SemanticMemory(runtime.memory).ask_local(body.question, local)
        elif body.mode == "documents":
            answer = DocumentIndex().command("/ask-docs " + body.question, local)
        else:
            answer = local.generate(body.question)
        return answer

    @private.post("/chat")
    def chat(body: ChatQuery, request: Request) -> Answer:
        """Use temporary context without writing any transcript."""
        authorize_chat(body, request)
        return Answer(answer=generate(body, temporary_turns(body)))

    def temporary_turns(body):
        return [dict(mode=body.mode, **turn.model_dump()) for turn in body.history]

    def streaming(body, request, turns, finish=None):
        client_id = request.state.client_id

        def authorized():
            # The watchdog also checks passphrase changes once per second.
            return (bool(runtime.token) and clock() - runtime.last < auth.IDLE_SECONDS
                    and (client_id is None or client_id in runtime.clients.active()))

        return stream_response(lambda emit: generate(body, turns, emit), authorized, finish)

    @private.post("/chat/stream")
    def stream_chat(body: ChatQuery, request: Request):
        authorize_chat(body, request)
        return streaming(body, request, temporary_turns(body))

    @owner.get("/conversations")
    def conversations():
        return runtime.history.listing()

    @owner.get("/conversations/{key}")
    def resume(key: str):
        try:
            return runtime.history.read(key)
        except KeyError:
            raise HTTPException(404, "Conversation not found") from None

    @owner.delete("/conversations/{key}", status_code=204)
    def delete_conversation(key: str):
        try:
            runtime.history.delete(key)
        except KeyError:
            raise HTTPException(404, "Conversation not found") from None
        return Response(status_code=204)

    def prepare_saved(body, request):
        authorize_chat(body, request)
        turns = resume(body.id) if body.id else []
        credential = request.headers["authorization"].split(" ", 1)[1]
        if len(turns) != body.revision:
            raise HTTPException(409, "Conversation changed. Reopen it before continuing.")
        try:
            check(body.question)
        except PrivacyError:
            raise HTTPException(422, "Possible sensitive data. Turn not saved.") from None
        return turns, credential

    def commit_turn(body, credential, answer):
        try:
            if contains_credential(answer, credential):
                raise PrivacyError()
            check(answer)
            if not runtime.valid():
                raise HTTPException(401, "Session ended")
            key = runtime.history.append(body.id, body.revision, body.mode, body.question, answer)
        except Conflict:
            raise HTTPException(409, "Conversation changed. Reopen it before continuing.") from None
        except PrivacyError:
            raise HTTPException(422, "Possible sensitive data. Turn not saved.") from None
        return {"id": key, "revision": body.revision + 1}

    @owner.post("/conversations")
    def save_chat(body: SavedQuery, request: Request):
        """Append one completed turn if the transcript is still current."""
        turns, credential = prepare_saved(body, request)
        answer = generate(body, turns)
        return {**commit_turn(body, credential, answer), "answer": answer}

    @owner.post("/conversations/stream")
    def stream_saved(body: SavedQuery, request: Request):
        turns, credential = prepare_saved(body, request)
        return streaming(body, request, turns, lambda answer: commit_turn(body, credential, answer))

    @private.get("/time")
    def current_time(request: Request) -> dict[str, str]:
        require_access(request, "time")
        if not route_allowed("time"):
            raise HTTPException(403, "Route disabled")
        item = execute_tool("get_current_time", {})
        if item.get("status") != "success":
            raise HTTPException(403, "Time tool unavailable")
        return {"time": item["result"]}

    @private.get("/memories")
    def memories(request: Request) -> list[str]:
        require_access(request, "memory")
        require_route("memory")
        return runtime.memory.list_keys()

    @private.get("/memories/{key}")
    def recall(key: str, request: Request) -> dict[str, str]:
        require_access(request, "memory")
        require_route("memory")
        try:
            value = runtime.memory.recall(key)
        except ValueError:
            raise HTTPException(422, "Invalid memory key") from None
        if value is None:
            raise HTTPException(404, "Memory not found")
        return {"value": value}

    @private.get("/documents")
    def documents(request: Request) -> list[str]:
        require_access(request, "documents")
        require_route("documents")
        return DocumentIndex().list_names()

    @private.post("/documents/search")
    def search(body: Question, request: Request) -> list[Passage]:
        require_access(request, "documents")
        require_route("documents")
        protect_input(request, body.question)
        return [Passage(score=score, filename=name, location=location, text=text)
                for score, name, location, text in DocumentIndex().search(body.question)]

    def job_info(key, *, result=False):
        task = runtime.tasks.jobs.get(key)
        if task is None:
            raise HTTPException(404, "Task not found")
        state = task.status()
        answer = task.future.result() if result and state == "completed" else None
        return Job(id=int(key), status=state, answer=answer)

    @owner.post("/tokens", status_code=201)
    async def issue(body: GrantRequest) -> Issued:
        """Owner only. Copy the client token now. It cannot be retrieved again."""
        if not runtime.valid():
            raise HTTPException(401, "Session closed")
        grant = runtime.clients.issue(body)
        if grant is None:
            raise HTTPException(429, "Client token limit reached")
        return grant

    @owner.get("/tokens")
    async def grants() -> list[Grant]:
        return runtime.clients.grants()

    @owner.delete("/tokens/{token_id}", status_code=204)
    async def revoke(token_id: str):
        if not runtime.clients.revoke(token_id):
            raise HTTPException(404, "Token not found")
        return Response(status_code=204)

    @owner.post("/tasks", status_code=202)
    def submit(body: Query, response: Response, request: Request) -> Job:
        """Submit an ephemeral query. Jobs disappear when this API locks."""
        protect_input(request, body.question)
        command = {"local": "/local", "memory": "/ask-memory", "documents": "/ask-docs"}[body.mode]
        tasks = runtime.tasks
        with tasks.lock:
            if tasks.closed:
                raise HTTPException(401, "Session closed")
            key = tasks.submit(command + " " + body.question, return_id=True)
            if not key.isdecimal():
                raise HTTPException(403 if key == "Permission denied" else 429, key)
            response.headers["Location"] = f"{PREFIX}/tasks/{key}"
            return job_info(key)

    @owner.get("/tasks")
    def jobs() -> list[Job]:
        with runtime.tasks.lock:
            return [job_info(key) for key in runtime.tasks.jobs]

    @owner.get("/tasks/{job_id}")
    def job(job_id: int) -> Job:
        with runtime.tasks.lock:
            return job_info(str(job_id), result=True)

    @owner.delete("/tasks/{job_id}", status_code=204)
    def remove(job_id: int):
        """Cancel unfinished work and remove its in-memory result."""
        key = str(job_id)
        with runtime.tasks.lock:
            job_info(key)
            runtime.tasks.command("/cancel", key)
            runtime.tasks.command("/forget-task", key)
        return Response(status_code=204)

    @owner.delete("/session", status_code=204)
    async def lock():
        """Invalidate the launch token. Restart the server to sign in again."""
        runtime.close("manual")
        return Response(status_code=204)

    app.include_router(private)
    app.include_router(owner)
    return app


if __name__ == "__main__":
    PORT = preflight().api_port
    audit.start()
    identity = auth.authenticate()
    if not sys.stdout.isatty():
        raise SystemExit("Run in a private terminal without output redirection.")
    token = secrets.token_urlsafe(32)
    config = uvicorn.Config(create_app(identity, token), host=HOST, port=PORT,
                            access_log=False, proxy_headers=False, ws="none")
    with socket.socket() as listener:
        listener.bind((HOST, PORT))
        print(f"Local chat: http://{HOST}:{PORT}/")
        print(f"Local API docs: http://{HOST}:{PORT}/docs")
        print("Private launch token (paste into Authorize):", token)
        uvicorn.Server(config).run(sockets=[listener])
