import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .diagnosis import DiagnosisError, diagnose
from .llm import LLMConnectionError, probe_model
from .prometheus import PrometheusClient, PrometheusError
from .settings import ConnectionSettings, ConnectionStore, SettingsError, Source


STATIC_DIRECTORY = Path(__file__).with_name("static")


class RangeQuery(BaseModel):
    query: str = Field(min_length=1, max_length=4096)
    minutes: int = Field(default=15, ge=1, le=1440)
    step_seconds: int = Field(default=15, ge=1, le=3600)


@asynccontextmanager
async def lifespan(app: FastAPI):
    database_path = Path(os.environ.get("MILOOPS_DB_PATH", ".data/connections.sqlite3"))
    app.state.connections = ConnectionStore(database_path)
    yield


app = FastAPI(title="MiloOps", lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])
app.mount("/static", StaticFiles(directory=STATIC_DIRECTORY), name="static")


@app.middleware("http")
async def guard_browser_requests(request: Request, call_next):
    origin = request.headers.get("origin")
    own_origin = f'{request.url.scheme}://{request.headers.get("host")}'
    if origin and origin != own_origin and request.method not in {"GET", "HEAD", "OPTIONS"}:
        return JSONResponse({"detail": "请从 MiloOps 页面发起请求"}, status_code=403)
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(RequestValidationError)
async def invalid_request(_: Request, exc: RequestValidationError):
    # Exclude Pydantic's echoed input and context, which can contain credentials.
    errors = exc.errors()
    detail = errors[0]["msg"] if errors else "配置或查询参数无效"
    return JSONResponse({"detail": detail}, status_code=422)


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC_DIRECTORY / "index.html")


@app.get("/chat", include_in_schema=False)
def chat_page():
    return FileResponse(STATIC_DIRECTORY / "chat.html")


@app.get("/api/connections")
def list_connections(request: Request):
    return request.app.state.connections.list_public()


@app.put("/api/connections/{source}")
def save_connection(source: Source, settings: ConnectionSettings, request: Request):
    try:
        return request.app.state.connections.save(source, settings)
    except SettingsError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def prometheus_client(request: Request) -> PrometheusClient:
    settings = request.app.state.connections.get(Source.PROMETHEUS)
    if settings is None:
        raise HTTPException(status_code=409, detail="请先保存 Prometheus 连接")
    return PrometheusClient(settings)


@app.post("/api/prometheus/test")
def test_prometheus(request: Request):
    try:
        prometheus_client(request).test_connection()
    except PrometheusError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {"message": "Prometheus 已连接，探测查询返回正常"}


@app.post("/api/llm/test")
def test_llm(request: Request):
    settings = request.app.state.connections.get(Source.LLM)
    if settings is None:
        raise HTTPException(status_code=409, detail="请先保存 LLM 配置")
    try:
        elapsed_ms = probe_model(settings)
    except LLMConnectionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    return {"message": f"LLM 已连接，模型已响应（{elapsed_ms} ms）"}


@app.post("/api/prometheus/query")
def query_prometheus(params: RangeQuery, request: Request):
    query = params.query.strip()
    if not query:
        raise HTTPException(status_code=422, detail="请填写 PromQL")
    try:
        return prometheus_client(request).query_range(
            query, params.minutes, params.step_seconds
        )
    except PrometheusError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)


@app.post("/api/chat")
def chat(params: ChatRequest, request: Request):
    question = params.question.strip()
    if not question:
        raise HTTPException(status_code=422, detail="请输入诊断问题")
    try:
        return diagnose(request.app.state.connections, question)
    except DiagnosisError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
