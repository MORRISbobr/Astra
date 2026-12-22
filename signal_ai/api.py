"""Local-only HTTP boundary for the React client."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi import Path as PathParam
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.types import ASGIApp, Receive, Scope, Send

from .engine import ROOT, Game
from .llm import ModelError
from .policies import learned
from .portable import study_data
from .provider import ChatProvider
from .replay import analyze, load_demo
from .sessions import Conflict, Json, MissingGame, Store, transcript

SessionId = Annotated[str, PathParam(pattern=r"^[a-f0-9]{32}$")]


class NewGame(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    policy: Literal["planner", "manual", "rules"] = "planner"


class Revision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    revision: int = Field(ge=0, le=120)


class Move(Revision):
    uid: int = Field(ge=0, le=19)


class LocalOnly:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            headers = dict(scope["headers"])
            origin = headers.get(b"origin")
            expected = b"http://" + headers.get(b"host", b"")
            if (origin and origin != expected) or headers.get(b"sec-fetch-site") == b"cross-site":
                await Response("Only same-origin requests", 403)(scope, receive, send)
                return
        await self.app(scope, receive, send)


def data_path() -> Path:
    if override := os.environ.get("ASTRA_DATA_DIR"):
        return Path(override) / "sessions.sqlite3"
    base = Path(
        os.environ.get("LOCALAPPDATA")
        or os.environ.get("XDG_DATA_HOME")
        or (Path.home() / ".local/share")
    )
    return base / "AstraA1" / "sessions.sqlite3"


def create_app(database: Path | None = None) -> FastAPI:
    # Fail before opening a browser if the binary or policy file is missing.
    Game(0).view()
    learned()
    app = FastAPI(title="Astra A1", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(LocalOnly)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    store = Store(database or data_path())
    provider = ChatProvider.from_env()

    def model() -> ChatProvider:
        if provider is None:
            raise HTTPException(
                503, "Для игры настройте сервер языковой модели по инструкции в docs/llm.md."
            )
        return provider

    @app.exception_handler(ModelError)
    async def unavailable(request: Request, exc: ModelError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=503)

    @app.get("/api/llm")
    def llm_config() -> Json:
        if provider is None:
            return {"available": False, "mode": "server"}
        return {
            "available": True,
            "mode": "local" if provider.local else "remote",
            "model": provider.model,
        }

    @app.exception_handler(MissingGame)
    async def missing(request: Request, exc: MissingGame) -> JSONResponse:
        return JSONResponse({"detail": "Сохранение не найдено"}, status_code=404)

    @app.exception_handler(Conflict)
    async def stale(request: Request, exc: Conflict) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=409)

    @app.get("/api/health")
    def health() -> Json:
        return {"app": "astra-a1", "engine": "OpenSpiel 2.0.2", "status": "ok"}

    @app.get("/notices.txt", response_class=PlainTextResponse)
    def notices() -> str:
        return "\n\n".join(
            f.read_text(encoding="utf-8") for f in sorted((ROOT / "licenses").glob("*.txt"))
        )

    @app.get("/api/study")
    def study() -> Json:
        path = ROOT / "reports" / "llm/summary.json"
        if not path.exists():
            raise HTTPException(503, "Сначала запустите оценку стратегий")
        return study_data()

    @app.post("/api/games", status_code=201)
    def create(body: NewGame) -> Json:
        model()
        return store.create(body.policy)

    @app.get("/api/example")
    def example() -> Json:
        return load_demo()

    @app.post("/api/games/{token}/advice")
    def advice(token: SessionId, body: Revision) -> Json:
        return store.advice(token, body.revision, model())

    @app.get("/api/games/{token}/analysis")
    def analysis(token: SessionId, response: Response) -> Json:
        response.headers["Cache-Control"] = "no-store"
        return analyze(transcript(store.fetch(token)))

    @app.get("/api/games/{token}")
    def fetch(token: SessionId, response: Response) -> Json:
        response.headers["Cache-Control"] = "no-store"
        return store.fetch(token)

    @app.post("/api/games/{token}/move")
    def move(token: SessionId, body: Move) -> Json:
        try:
            return store.move(token, body.revision, body.uid, model())
        except ValueError as exc:
            raise HTTPException(422, "Такой ход сейчас недоступен") from exc

    @app.get("/api/games/{token}/export")
    def export(token: SessionId) -> JSONResponse:
        data = transcript(store.fetch(token))
        return JSONResponse(
            data,
            headers={
                "Content-Disposition": 'attachment; filename="astra-game.json"',
                "Cache-Control": "no-store",
            },
        )

    static = ROOT / "frontend" / "dist"
    if static.is_dir():
        app.mount("/", StaticFiles(directory=static, html=True), name="frontend")
    return app
