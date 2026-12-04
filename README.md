# KIO API

KIO is an independent general-purpose conversational AI API. It is separate from KING AI.

## Version 1 scope

KIO answers questions across general knowledge, science, education, language, reasoning, everyday topics, and technical explanations.

For now, KIO does not generate or debug code, build apps/websites, or create software/UI designs. It can explain technical concepts in plain language.

## Deploy on Cloudflare Workers (Python)

The Cloudflare-ready setup is maintained on the `cloudflare-worker` branch.

1. In Cloudflare, open **Workers & Pages** → **Create application** → **Continue with GitHub**.
2. Select `behdadbhdad7-cmd/KIO-API`.
3. Set the production branch to `cloudflare-worker`.
4. Leave **Build command** empty.
5. Set **Deploy command** to:
   ```bash
   uv run pywrangler deploy
   ```
6. Keep Preview builds disabled for the first deployment.
7. Save and deploy. The Worker name must remain `kio-api`, matching `wrangler.jsonc`.
8. After the Worker is created, open **Settings → Variables and Secrets** and add these as **Secret** values:
   - `KIO_API_KEY`: your private OpenRouter API key.
   - `KIO_ACCESS_KEY`: a long private password you create.

Do not put either secret in GitHub or send it in chat. The secrets are read at runtime by the Worker.

Optional non-secret variables:
- `KIO_BASE_URL=https://openrouter.ai/api/v1`
- `KIO_MODEL=openrouter/free`

Cloudflare's Python Workers use `pyproject.toml` and Pywrangler to bundle Python dependencies. The deploy command above is the Python-specific deploy command.

## Deploy on Render

The original Render configuration remains available on the `main` branch. For Render, use the Blueprint and add the same two secret environment variables described above.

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

Defaults:
- `KIO_BASE_URL=https://openrouter.ai/api/v1`
- `KIO_MODEL=openrouter/free`

The model is selected by the server, not by API callers. Free model availability and quality depend on the upstream provider.

## Security

Keep `KIO_API_KEY` and `KIO_ACCESS_KEY` private in Cloudflare Worker secrets or Render environment variables. Never commit secrets to GitHub.
