# SYNAPSE-X dashboard (React + Vite)

A visual front end for the SYNAPSE-X API in the repository root. It sends a prompt to
`POST /build`, animates the plan → scaffold → audit stages, and lists the MCP servers from
`GET /mcp/servers`. It needs no API keys; any LLM use happens on the backend.

```bash
# terminal 1, repository root
make api            # FastAPI on http://127.0.0.1:8000

# terminal 2
npm ci
npm run dev         # http://localhost:3000
```

In development the app calls `http://127.0.0.1:8000`; in production builds it calls
`/api` (see `vercel.json` and `api/index.py` in the repository root).

Checks: `npx tsc --noEmit` and `npm run build` (both run in CI).
