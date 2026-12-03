# KIO API

KIO is an independent Persian-capable AI API. It is not connected to KING AI or any other app.

## Deploy on Render

1. Open https://render.com and sign in with GitHub.
2. Choose **New +** → **Blueprint**.
3. Select the `behdadbhdad7-cmd/KIO-API` repository and deploy.
4. In the service environment settings, add the two secret values:
   - `KIO_API_KEY`: your own OpenRouter API key.
   - `KIO_ACCESS_KEY`: a long, random private password that you create.
5. Save the environment changes and wait for the service to become live.

Never put either key in this repository or send it in chat. Keep both values private.

## Endpoints

- `GET /` — service identity and status.
- `GET /health` — configuration health (does not reveal secret values).
- `POST /v1/chat/completions` — OpenAI-compatible chat endpoint.

Send requests to the chat endpoint with:
`Authorization: Bearer YOUR_KIO_ACCESS_KEY`

Example request body:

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

The free model availability and quality depend on the upstream provider. The Render free service may sleep when idle, so its first request after inactivity can take longer.

## Security

The upstream provider key and KIO access key must be configured as private Render environment variables. Do not commit secrets to GitHub.
