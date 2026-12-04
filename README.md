# KIO API

KIO is an independent general-purpose conversational AI API. It is separate from KING AI.

## Version 1 scope

KIO answers questions and holds conversations across general knowledge, science, education, language, reasoning, everyday topics, and technical explanations.

For now, KIO does not generate or debug code, build apps/websites, or create software/UI designs. It can explain technical concepts in plain language.

## Deploy on Render

1. Open https://render.com and sign in with GitHub.
2. Choose **New +** → **Blueprint**.
3. Select `behdadbhdad7-cmd/KIO-API` and deploy.
4. In the service environment settings, add:
   - `KIO_API_KEY`: your private OpenRouter API key.
   - `KIO_ACCESS_KEY`: a long private password you create.
5. Save changes and wait for the service to become live.

Never put either key in this repository or send it in chat.

## Endpoints

- `GET /` — KIO identity and status.
- `GET /health` — service/configuration health (does not reveal secret values).
- `POST /api/chat` — simple one-message conversation endpoint.
- `POST /v1/chat/completions` — OpenAI-compatible chat endpoint; send the full message history to continue a conversation.

All chat requests require:
`Authorization: Bearer YOUR_KIO_ACCESS_KEY`

### Simple chat example

```json
{
  "message": "سلام، خودت را معرفی کن",
  "conversation_id": "optional-client-conversation-id"
}
```

### OpenAI-compatible example

```json
{
  "messages": [
    {"role": "user", "content": "سلام، خودت را معرفی کن"}
  ]
}
```

## Configuration

Render blueprint defaults:
- `KIO_BASE_URL=https://openrouter.ai/api/v1`
- `KIO_MODEL=openrouter/free`

The model is selected by the server, not by API callers. Free model availability and quality depend on the upstream provider. A Render free service may sleep when idle, so the first request after inactivity can take longer.

## Security

Keep `KIO_API_KEY` and `KIO_ACCESS_KEY` private in Render environment variables. Never commit secrets to GitHub.
