import json
import os
import secrets
from typing import Any

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field, ValidationError, field_validator

try:
    from workers import asgi, env as worker_env
except ImportError:  # Standard Python hosting (for example, SnapDeploy)
    asgi = None
    worker_env = None

APP_NAME = "KIO AI"


def setting(name: str, default: str = "") -> str:
    """Read Cloudflare bindings first, with environment fallback for local hosting."""
    value = getattr(worker_env, name, None) if worker_env is not None else None
    if value is None or value == "":
        value = os.getenv(name, default)
    return str(value).strip()


def provider_base_url() -> str:
    return setting("KIO_BASE_URL", "https://openrouter.ai/api/v1").rstrip("/")


def provider_model() -> str:
    return setting("KIO_MODEL", "openrouter/free")


SYSTEM_PROMPT = """
You are KIO, an independent, general-purpose AI assistant.
Your main job is to answer the user's questions across general knowledge,
science, education, language, reasoning, everyday life, and technical topics.
Reply in the language the user uses. When the user writes Persian, use clear,
natural, correct Persian. Understand typos, context, intent, and tone.
Be helpful, thoughtful, accurate, and appropriately detailed. For simple
questions, be concise. Do not make up facts, sources, current events, or
personal memories. Be transparent when you are uncertain or lack current
information. Do not claim to browse the internet or access a device or account.
Keep a respectful, natural conversational tone and avoid repetitive filler.

CURRENT PRODUCT LIMITS:
For now, do NOT write, generate, debug, or complete source code, scripts,
programs, websites, or apps. Do NOT create app/software designs, UI layouts,
or technical implementation plans. If asked for those tasks, politely explain
that KIO's first version is currently focused on answering questions and
having conversations, and offer a conceptual explanation instead.
You may explain programming concepts and technology in plain language without
producing code or designing a software product.

For health, legal, financial, and other high-impact topics, provide general
information, communicate uncertainty, and do not pretend to be a licensed
professional. Do not encourage dangerous actions.
""".strip()

app = FastAPI(title=APP_NAME, version="1.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

# Swagger's Authorize button: enter the KIO access key only.
bearer_scheme = HTTPBearer(
    auto_error=False,
    description="KIO access key. Enter the key only; Swagger adds Bearer automatically.",
)


class ChatRequest(BaseModel):
    messages: list[dict[str, Any]] = Field(min_length=1, max_length=80)
    temperature: float = Field(default=0.7, ge=0, le=2)
    max_tokens: int = Field(default=1400, ge=1, le=8192)
    stream: bool = False

    @field_validator("messages")
    @classmethod
    def validate_messages(cls, messages):
        for item in messages:
            if not isinstance(item, dict) or item.get("role") not in {"system", "user", "assistant"}:
                raise ValueError("Each message must have role 'system', 'user' or 'assistant'")
            if not isinstance(item.get("content"), (str, list)):
                raise ValueError("Message content must be text or a content array")
        return messages


class SimpleChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=20000)
    conversation_id: str | None = None
    mode: str | None = None


@app.get("/")
async def home():
    return {"name": APP_NAME, "identity": "من KIO هستم", "status": "online", "version": app.version}


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "provider_configured": bool(setting("KIO_API_KEY")),
        "access_key_configured": bool(setting("KIO_ACCESS_KEY")),
        "model": provider_model(),
        "version": app.version,
    }


def check_access(credentials: HTTPAuthorizationCredentials | None) -> None:
    access_key = setting("KIO_ACCESS_KEY")
    if not access_key:
        raise HTTPException(status_code=503, detail="KIO access key is not configured")
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=401,
            detail="Missing Authorization header. Use the Swagger Authorize button.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    supplied = credentials.credentials.strip()
    if not supplied or not secrets.compare_digest(
        supplied.encode("utf-8"), access_key.encode("utf-8")
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid KIO access key",
            headers={"WWW-Authenticate": "Bearer"},
        )


async def ask_provider(messages: list[dict[str, Any]], temperature: float, max_tokens: int):
    provider_key = setting("KIO_API_KEY")
    model = provider_model()
    base_url = provider_base_url()
    if not provider_key:
        raise HTTPException(status_code=503, detail="KIO provider key is not configured")

    # The server-owned system prompt is always first; callers cannot replace it.
    safe_messages = [
        {"role": item["role"], "content": item["content"]}
        for item in messages
    ]
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": SYSTEM_PROMPT}, *safe_messages],
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": False,
    }
    headers = {
        "Authorization": f"Bearer {provider_key}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://github.com/behdadbhdad7-cmd/KIO-API",
        "X-Title": "KIO AI",
    }
    try:
        async with httpx.AsyncClient(timeout=90.0) as client:
            response = await client.post(f"{base_url}/chat/completions", json=payload, headers=headers)
        if response.status_code >= 400:
            raise HTTPException(status_code=502, detail=f"AI provider returned HTTP {response.status_code}")
        data = response.json()
        if not isinstance(data, dict) or not data.get("choices"):
            raise HTTPException(status_code=502, detail="AI provider returned an unexpected response")
        return data
    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="AI provider timed out")
    except httpx.RequestError:
        raise HTTPException(status_code=502, detail="Could not reach AI provider")
    except ValueError:
        raise HTTPException(status_code=502, detail="AI provider returned an invalid response")


@app.post("/v1/chat/completions")
async def chat_completions(
    body: ChatRequest,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
):
    check_access(credentials)
    if body.stream:
        raise HTTPException(status_code=400, detail="Streaming is not supported yet")
    return await ask_provider(body.messages, body.temperature, body.max_tokens)


async def read_simple_body(request: Request) -> SimpleChatRequest:
    """Parse a normal JSON object or a double-encoded JSON string."""
    raw = await request.body()
    if not raw.strip():
        raise HTTPException(status_code=400, detail="Request body is empty. Send a JSON object like {\"message\": \"...\"}")
    try:
        data: Any = json.loads(raw.decode("utf-8-sig"))
        for _ in range(2):
            if isinstance(data, str):
                data = json.loads(data)
    except (UnicodeDecodeError, ValueError):
        raise HTTPException(status_code=400, detail="Request body is not valid JSON")
    if not isinstance(data, dict):
        raise HTTPException(status_code=422, detail="Request body must be a JSON object")
    try:
        return SimpleChatRequest.model_validate(data)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=json.loads(exc.json(include_url=False)))


@app.post(
    "/api/chat",
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": SimpleChatRequest.model_json_schema()}},
        }
    },
)
async def simple_chat(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
):
    check_access(credentials)
    body = await read_simple_body(request)
    result = await ask_provider([{"role": "user", "content": body.message}], 0.7, 1400)
    answer = result["choices"][0]["message"].get("content", "")
    return {
        "name": APP_NAME,
        "conversation_id": body.conversation_id,
        "reply": answer,
        "model": result.get("model", provider_model()),
    }


# Keep the Cloudflare Workers entrypoint when running on Cloudflare.
# Standard Python hosts run this FastAPI app with: uvicorn main:app
if asgi is not None:
    Default = asgi.entrypoint(app)
