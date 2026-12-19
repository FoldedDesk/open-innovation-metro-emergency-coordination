"""HTTP facade for the simulated CASE 45 incident workflow."""

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.contracts import AnalysisRequest, AnalysisResult, Id
from app.model import ROOT, load_model, settings
from skills.audit import ConflictError, StorageError
from skills.orchestration import assess, open_store


def error(status, code, message, path=None):
    return JSONResponse(
        {"error": {"code": code, "message": message, "path": path}}, status_code=status
    )


def create_app(*, db_path=None):
    @asynccontextmanager
    async def lifespan(app):
        config = settings()
        if db_path is not None:
            config["METRO_DB_PATH"] = db_path
        app.state.model = load_model(config)
        app.state.store = open_store(config)
        try:
            yield
        finally:
            app.state.store.close()

    app = FastAPI(title="城市轨交应急处置协同演练", version="1.0", lifespan=lifespan)

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc):
        first = exc.errors()[0]
        path = ".".join(map(str, first["loc"][1:])) or None
        message = {
            "missing": "缺少必填字段",
            "extra_forbidden": "请求包含未授权字段",
            "json_invalid": "请求体必须为合法 JSON",
        }.get(first["type"], "字段类型、格式或取值不符合演练契约")
        return error(422, "INVALID_REQUEST", message, path)

    @app.exception_handler(ConflictError)
    async def conflict(request, exc):
        return error(409, "CONFLICT", str(exc))

    @app.exception_handler(StorageError)
    async def unavailable(request, exc):
        return error(503, "STORAGE_UNAVAILABLE", "存储不可用，请稍后原样重试")

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request, exc):
        if exc.status_code == 404:
            return error(404, "NOT_FOUND", "找不到对应记录或路径")
        return error(exc.status_code, "HTTP_ERROR", "请求无法处理")

    @app.post("/api/v1/assessments", response_model=AnalysisResult)
    async def assessment(body: AnalysisRequest):
        return await assess(body, store=app.state.store, model=app.state.model)

    @app.get("/api/v1/events/{event_id}/current", response_model=AnalysisResult)
    async def current(event_id: Id):
        result = app.state.store.current(event_id)
        if result is None:
            raise HTTPException(404)
        return result

    @app.get("/api/v1/runs/{run_id}/audit")
    async def audit(run_id: Id):
        records = app.state.store.audit(run_id)
        if not records:
            raise HTTPException(404)
        return records

    dist = ROOT / "frontend" / "dist"
    if (dist / "index.html").is_file():
        app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
    return app


app = create_app()
