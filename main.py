import os
import secrets
from typing import Any

import httpx
from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

APP_NAME = "KIO AI"
BASE_URL = os.getenv("KIO_BASE_URL", "https://openrouter.ai/api/v1").rstrip("/")
MODEL = os.getenv("KIO_MODEL", "openrouter/free")
PROVIDER_KEY = os.getenv("KIO_API_KEY", "")
ACCESS_KEY = os.getenv("KIO_ACCESS_KEY", "")

app = FastAPI(title=APP_NAME, version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

class ChatRequest(BaseModel):
    messages: list[dict[str, Any]] = Field(min_length=1)
    model: str | None = None
    temperature: float | None = 0.7
    max_tokens: int | None = 1200
    stream: bool = False

@app.get("/")
async def home():
    return {"name": APP_NAME, "identity": "من KIO هستم", "status": "online"}

@app.get("/health")
async def health():
    return {
        "status": "ok",
        "provider_configured": bool(PROVIDER_KEY),
        "access_key_configured": bool(ACCESS_KEY),
        "model": MODEL,
    }

def check_access(authorization: str | None) -> None:
    if not ACCESS_KEY:
        raise HTTPException(status_code=503, detail="KIO access key is not configured")
    supplied = ""
    if authorization and authorization.lower().startswith("bearer "):
        supplied = authorization[7:].strip()
    if not supplied or not secrets.compare_digest(supplied, ACCESS_KEY):
        raise HTTPException(status_code=401, detail="Invalid KIO access key")

@app.post("/v1/chat/completions")
async def chat(body: ChatRequest, authorization: str | None = Header(default=None)):
    check_access(authorization)
    if not PROVIDER_KEY:
        raise HTTPException(status_code=503, detail="KIO provider key is not configured")
    if body.stream:
        raise HTTPException(status_code=400, detail="Streaming is not supported yet")

    system_prompt = (
        "You are KIO, a capable, natural, helpful AI assistant. "
        "When appropriate, identify yourself as KIO and say in Persian: من KIO هستم. "
        "Reply in the user's language; use clear, natural Persian when the user writes Persian. "
        "Understand context, intent, tone, and typos. Give useful, accurate, sufficiently detailed answers, "
        "but stay concise when the question is simple. Never invent facts or claim you searched the web "
        "unless a search tool was actually used. Do not claim to remember information that is not in context. "
        "Respect privacy and ask before treating personal information as persistent memory."
    )
    messages = body.messages
    if not any(m.get("role") == "system" for m in messages):
        messages = [{"role": "system", "content": system_prompt}] + messages

    payload = {
        "model": body.model or MODEL,
        "messages": messages,
        "temperature": body.temperature,
        "max_tokens": body.max_tokens,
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
        return response.json()
    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="AI provider timed out")
    except httpx.RequestError:
        raise HTTPException(status_code=502, detail="Could not reach AI provider")
    except ValueError:
        raise HTTPException(status_code=502, detail="AI provider returned an invalid response")
