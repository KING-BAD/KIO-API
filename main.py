import os
import secrets
import hashlib
from datetime import datetime, timezone
from typing import Any

import httpx
from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator
from workers import asgi, env as worker_env

APP_NAME = "KIO AI"
_db_ready = False


def setting(name: str, default: str = "") -> str:
    value = getattr(worker_env, name, None)
    if value is None or value == "":
        value = os.getenv(name, default)
    return str(value)


def database():
    return getattr(worker_env, "KIO_DB", None)


def provider_base_url() -> str:
    return setting("KIO_BASE_URL", "https://openrouter.ai/api/v1").rstrip("/")


def provider_model() -> str:
    return setting("KIO_MODEL", "openrouter/free")


SYSTEM_PROMPT = """
You are KIO, an independent, general-purpose AI assistant.
Answer questions across general knowledge, science, education, language,
reasoning, everyday life, and technical topics. Reply in the user's language.
For Persian, use clear, natural Persian. Understand typos, context, intent,
and tone. Be helpful, accurate, and appropriately detailed. Be concise for
simple questions. Do not invent facts, sources, current events, or memories.
Be transparent about uncertainty. Do not claim to access devices or accounts.
Keep a respectful, natural tone and avoid repetitive filler.

For health, legal, financial, and other high-impact topics, provide general
information, communicate uncertainty, and do not pretend to be a licensed
professional. Do not encourage dangerous actions.
""".strip()

app = FastAPI(title=APP_NAME, version="1.2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


class ChatRequest(BaseModel):
    messages: list[dict[str, Any]] = Field(min_length=1, max_length=80)
    temperature: float = Field(default=0.7, ge=0, le=2)
    max_tokens: int = Field(default=1400, ge=1, le=4000)
    stream: bool = False

    @field_validator("messages")
    @classmethod
    def validate_messages(cls, messages):
        for item in messages:
            if not isinstance(item, dict) or item.get("role") not in {"user", "assistant"}:
                raise ValueError("Each message must have role 'user' or 'assistant'")
            if not isinstance(item.get("content"), (str, list)):
                raise ValueError("Message content must be text or a content array")
        return messages


class SimpleChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=20000)
    conversation_id: str | None = None
    mode: str | None = None


class CreateKeyRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    purpose: str = Field(default="General API access", max_length=240)


async def ensure_key_table():
    global _db_ready
    db = database()
    if db is None:
        raise HTTPException(status_code=503, detail="KIO token database is not connected yet")
    if not _db_ready:
        await db.prepare(
            """CREATE TABLE IF NOT EXISTS api_keys (
                key_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                purpose TEXT NOT NULL,
                key_hash TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL,
                revoked_at TEXT
            )"""
        ).run()
        _db_ready = True
    return db


def require_admin(authorization: str | None):
    admin_key = setting("KIO_ADMIN_KEY")
    supplied = ""
    if authorization and authorization.lower().startswith("bearer "):
        supplied = authorization[7:].strip()
    if not admin_key or not supplied or not secrets.compare_digest(supplied, admin_key):
        raise HTTPException(status_code=401, detail="Invalid KIO admin key")


async def check_access(authorization: str | None) -> None:
    supplied = ""
    if authorization and authorization.lower().startswith("bearer "):
        supplied = authorization[7:].strip()
    if not supplied:
        raise HTTPException(status_code=401, detail="Missing KIO API key")

    # Legacy single-key support remains available during migration.
    legacy_key = setting("KIO_ACCESS_KEY")
    if legacy_key and secrets.compare_digest(supplied, legacy_key):
        return

    db = await ensure_key_table()
    key_hash = hashlib.sha256(supplied.encode("utf-8")).hexdigest()
    row = await db.prepare(
        "SELECT key_id FROM api_keys WHERE key_hash = ? AND revoked_at IS NULL LIMIT 1"
    ).bind(key_hash).first()
    if row is None:
        raise HTTPException(status_code=401, detail="Invalid or revoked KIO API key")


@app.get("/")
async def home():
    return {"name": APP_NAME, "identity": "من KIO هستم", "status": "online", "version": app.version}


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "provider_configured": bool(setting("KIO_API_KEY")),
        "token_database_configured": database() is not None,
        "legacy_access_key_configured": bool(setting("KIO_ACCESS_KEY")),
        "model": provider_model(),
        "version": app.version,
    }


@app.post("/admin/keys")
async def create_api_key(body: CreateKeyRequest, authorization: str | None = Header(default=None)):
    require_admin(authorization)
    db = await ensure_key_table()
    raw_key = "kio_" + secrets.token_urlsafe(32)
    key_id = secrets.token_hex(8)
    key_hash = hashlib.sha256(raw_key.encode("utf-8")).hexdigest()
    created_at = datetime.now(timezone.utc).isoformat()
    await db.prepare(
        "INSERT INTO api_keys (key_id, name, purpose, key_hash, created_at, revoked_at) VALUES (?, ?, ?, ?, ?, NULL)"
    ).bind(key_id, body.name.strip(), body.purpose.strip(), key_hash, created_at).run()
    return {
        "id": key_id,
        "name": body.name.strip(),
        "purpose": body.purpose.strip(),
        "api_key": raw_key,
        "created_at": created_at,
        "warning": "Copy this key now. It will not be shown again."
    }


@app.get("/admin/keys")
async def list_api_keys(authorization: str | None = Header(default=None)):
    require_admin(authorization)
    db = await ensure_key_table()
    result = await db.prepare(
        "SELECT key_id, name, purpose, created_at, revoked_at FROM api_keys ORDER BY created_at DESC"
    ).all()
    return {"keys": getattr(result, "results", [])}


@app.delete("/admin/keys/{key_id}")
async def revoke_api_key(key_id: str, authorization: str | None = Header(default=None)):
    require_admin(authorization)
    db = await ensure_key_table()
    revoked_at = datetime.now(timezone.utc).isoformat()
    result = await db.prepare(
        "UPDATE api_keys SET revoked_at = ? WHERE key_id = ? AND revoked_at IS NULL"
    ).bind(revoked_at, key_id).run()
    meta = getattr(result, "meta", None)
    changes = getattr(meta, "changes", None) if meta is not None else None
    if changes == 0:
        raise HTTPException(status_code=404, detail="Key not found or already revoked")
    return {"id": key_id, "status": "revoked", "revoked_at": revoked_at}


async def ask_provider(messages: list[dict[str, Any]], temperature: float, max_tokens: int):
    provider_key = setting("KIO_API_KEY")
    model = provider_model()
    base_url = provider_base_url()
    if not provider_key:
        raise HTTPException(status_code=503, detail="KIO AI model provider is not configured")

    safe_messages = [{"role": "system", "content": SYSTEM_PROMPT}, *messages]
    payload = {
        "model": model,
        "messages": safe_messages,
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
            raise HTTPException(status_code=502, detail=f"AI model provider returned HTTP {response.status_code}")
        data = response.json()
        if not isinstance(data, dict) or not data.get("choices"):
            raise HTTPException(status_code=502, detail="AI model provider returned an unexpected response")
        return data
    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="AI model provider timed out")
    except httpx.RequestError:
        raise HTTPException(status_code=502, detail="Could not reach AI model provider")
    except ValueError:
        raise HTTPException(status_code=502, detail="AI model provider returned an invalid response")


@app.post("/v1/chat/completions")
async def chat_completions(body: ChatRequest, authorization: str | None = Header(default=None)):
    await check_access(authorization)
    if body.stream:
        raise HTTPException(status_code=400, detail="Streaming is not supported yet")
    return await ask_provider(body.messages, body.temperature, body.max_tokens)


@app.post("/api/chat")
async def simple_chat(body: SimpleChatRequest, authorization: str | None = Header(default=None)):
    await check_access(authorization)
    result = await ask_provider([{"role": "user", "content": body.message}], 0.7, 1400)
    answer = result["choices"][0]["message"].get("content", "")
    return {
        "name": APP_NAME,
        "conversation_id": body.conversation_id,
        "reply": answer,
        "model": result.get("model", provider_model()),
    }


Default = asgi.entrypoint(app)
