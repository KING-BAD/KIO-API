import os
import secrets
from typing import Any

import httpx
from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator

APP_NAME = "KIO AI"
BASE_URL = os.getenv("KIO_BASE_URL", "https://openrouter.ai/api/v1").rstrip("/")
MODEL = os.getenv("KIO_MODEL", "openrouter/free")
PROVIDER_KEY = os.getenv("KIO_API_KEY", "")
ACCESS_KEY = os.getenv("KIO_ACCESS_KEY", "")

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


@app.get("/")
async def home():
    return {"name": APP_NAME, "identity": "من KIO هستم", "status": "online", "version": app.version}


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "provider_configured": bool(PROVIDER_KEY),
        "access_key_configured": bool(ACCESS_KEY),
        "model": MODEL,
        "version": app.version,
    }


def check_access(authorization: str | None) -> None:
    if not ACCESS_KEY:
        raise HTTPException(status_code=503, detail="KIO access key is not configured")
    supplied = ""
    if authorization and authorization.lower().startswith("bearer "):
        supplied = authorization[7:].strip()
    if not supplied or not secrets.compare_digest(supplied, ACCESS_KEY):
        raise HTTPException(status_code=401, detail="Invalid KIO access key")


async def ask_provider(messages: list[dict[str, Any]], temperature: float, max_tokens: int):
    if not PROVIDER_KEY:
        raise HTTPException(status_code=503, detail="KIO provider key is not configured")

    # The server-owned system prompt is always first; callers cannot replace it.
    safe_messages = [{"role": "system", "content": SYSTEM_PROMPT}, *messages]
    payload = {
        "model": MODEL,
        "messages": safe_messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": False,
    }
    headers = {
        "Authorization": f"Bearer {PROVIDER_KEY}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://github.com/behdadbhdad7-cmd/KIO-API",
        "X-Title": "KIO AI",
    }
    try:
        async with httpx.AsyncClient(timeout=90.0) as client:
            response = await client.post(f"{BASE_URL}/chat/completions", json=payload, headers=headers)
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
async def chat_completions(body: ChatRequest, authorization: str | None = Header(default=None)):
    check_access(authorization)
    if body.stream:
        raise HTTPException(status_code=400, detail="Streaming is not supported yet")
    return await ask_provider(body.messages, body.temperature, body.max_tokens)


@app.post("/api/chat")
async def simple_chat(body: SimpleChatRequest, authorization: str | None = Header(default=None)):
    check_access(authorization)
    result = await ask_provider([{"role": "user", "content": body.message}], 0.7, 1400)
    answer = result["choices"][0]["message"].get("content", "")
    return {
        "name": APP_NAME,
        "conversation_id": body.conversation_id,
        "reply": answer,
        "model": result.get("model", MODEL),
    }
