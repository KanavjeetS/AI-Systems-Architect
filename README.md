# SYNAPSE-X: architecture-review tools for MCP clients

[![CI](https://github.com/KanavjeetS/AI-Systems-Architect/actions/workflows/ci.yml/badge.svg)](https://github.com/KanavjeetS/AI-Systems-Architect/actions/workflows/ci.yml)
![License](https://img.shields.io/badge/license-MIT-blue.svg)
![Python](https://img.shields.io/badge/python-3.11%2B-blue.svg)
![MCP SDK](https://img.shields.io/badge/mcp-2.x-6E56CF.svg)

Before you can review a system's architecture you need to know what's in it: which
components there are, what each one depends on, and whether the design doc covers the
basics. SYNAPSE-X gives an AI assistant tools for that. It ships two **Model Context
Protocol servers**, built on the official Python SDK ([`mcp`](https://pypi.org/project/mcp/)):

- **`synapse-x-repo`** reads one project directory and nothing else. It parses dependency
  manifests, builds a component inventory and checks design docs stored in the repo.
- **`synapse-x-review`** works on text only. It checks design documents against a checklist,
  audits a Python service module, plans a build and scaffolds a FastAPI service.

There is also a small FastAPI app (`POST /build`) that runs plan → scaffold → audit and
returns the generated files. Two dashboards call it.

**Example run** (`make quickstart`, run on this repository; full output in
[`docs/quickstart-output.txt`](docs/quickstart-output.txt)): the script starts both servers
over stdio, calls `component_inventory` and `check_design_doc`, and prints:

```text
components: [[".", "node", "synapse-x-monorepo"], [".", "python", "synapse-x"], ["synapse-x-frontend", "node", "synapse-x"]]
docs/ARCHITECTURE.md: score 93/100, verdict ready-for-review, missing []
```

## How it fits together

```mermaid
flowchart LR
    Client["MCP client<br/>(Claude Desktop / Code, mcp.Client)"] -- stdio --> Repo["synapse-x-repo<br/>read-only, one --root"]
    Client -- stdio --> Review["synapse-x-review<br/>text in, JSON out"]
    Repo --> Core["core: sandbox · manifests · inventory · design_review"]
    Review --> Core2["core: design_review · audit · planning · scaffold"]
    Dash["React / static dashboard"] -- HTTP --> API["FastAPI: /build /logs /mcp/servers"]
    API --> Core2
    Core2 -. "opt-in" .-> LLM["Gemini (key in header)"]
```

More detail, including security and limits: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## Quickstart

Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/KanavjeetS/AI-Systems-Architect.git
cd AI-Systems-Architect
make quickstart        # uv sync --locked, then start both servers over stdio and call a tool on each
```

Without `make`, run `uv sync --locked` and then `uv run python scripts/quickstart_demo.py`.

## Connect it to an MCP client

**Claude Desktop** (`claude_desktop_config.json`). Use absolute paths:

```json
{
  "mcpServers": {
    "synapse-x-repo": {
      "command": "uv",
      "args": [
        "--directory", "/absolute/path/to/AI-Systems-Architect",
        "run", "synapse-x-repo-mcp",
        "--root", "/absolute/path/to/the/project/you/want/reviewed"
      ]
    },
    "synapse-x-review": {
      "command": "uv",
      "args": ["--directory", "/absolute/path/to/AI-Systems-Architect", "run", "synapse-x-review-mcp"]
    }
  }
}
```

**Claude Code**:

```bash
claude mcp add synapse-x-repo -- uv --directory /absolute/path/to/AI-Systems-Architect run synapse-x-repo-mcp --root "$PWD"
claude mcp add synapse-x-review -- uv --directory /absolute/path/to/AI-Systems-Architect run synapse-x-review-mcp
```

**Python** (the official SDK client):

```python
import anyio
from mcp import Client
from mcp.client.stdio import StdioServerParameters


async def main() -> None:
    server = StdioServerParameters(command="synapse-x-repo-mcp", args=["--root", "."])
    async with Client(server) as client:
        result = await client.call_tool("read_dependency_manifest", {"path": "."})
        print(result.structured_content)


anyio.run(main)
```

## Tools

Every tool has a typed input schema (generated from Pydantic-annotated signatures) and a
structured output schema. Bad input comes back as a tool error with a readable message,
for example `path is outside the workspace root: ../..`.

| Server | Tool | Input | What it returns |
|---|---|---|---|
| repo | `read_dependency_manifest` | `path` (file or directory, default `.`) | Declared dependencies from `pyproject.toml` (PEP 621, PEP 735 groups, Poetry), `requirements*.txt`, `package.json`, `go.mod`, `Cargo.toml`, with constraint and scope (runtime / dev / optional / peer / build) |
| repo | `component_inventory` | `path`, `max_depth` (1–20), `max_files` (1–50,000) | One component per manifest directory, source files per language, Dockerfiles, compose files, CI workflows, Terraform and deploy configs |
| repo | `check_design_doc_file` | `path`, optional `checklist` | Same as `check_design_doc`, for a Markdown file inside the root |
| review | `check_design_doc` | `document` (Markdown), optional `checklist` | Per-topic status (covered / mentioned / missing) against a 14-item architecture checklist, a 0–100 score and TODO/TBD/FIXME lines |
| review | `audit_python_service` | `code`, `apply_fixes` | Syntax check plus rules for logging, error handling, input models, CORS, rate limiting and hardcoded secrets. With `apply_fixes`, also a fixed copy that is checked to parse |
| review | `plan_system` | `prompt` (3–2,000 chars) | Task graph across architecture / backend / deployment. Rule-based unless an LLM is configured |
| review | `scaffold_service` | `prompt` | Contents of a FastAPI module, its requirements, a smoke test, a Dockerfile, a deploy script and a CI workflow. Nothing is written to disk |

Safety: the repo server resolves every path inside `--root` (or `$SYNAPSE_X_ROOT`). It
rejects `..`, absolute paths outside the root and symlinks that point out of it, does not
follow symlinks while walking, and reads at most 1 MB per file. No tool makes a network call.

## HTTP API and dashboards

```bash
make api                     # http://127.0.0.1:8000 (static dashboard) and /docs (OpenAPI)
make frontend                # React dashboard on http://localhost:3000, calls the API above
```

| Endpoint | Purpose |
|---|---|
| `POST /build` `{"prompt": "..."}` | Plan → scaffold → audit. Returns every stage plus `files` (path → content) |
| `GET /logs?agent=&level=&limit=` | Recent pipeline events (in memory, capped at 1,000, `limit` 1–500) |
| `GET /mcp/servers` | The two MCP servers and their tools, read from the server objects |
| `GET /health` | Version and the LLM provider in use (`none` by default) |

CORS allows `http://localhost:3000` and `http://127.0.0.1:3000` by default. Set
`SYNAPSE_X_CORS_ORIGINS` (comma-separated) to change this. `vercel.json` +
`api/index.py` deploy the React build and mount the API under `/api`.

## Optional LLM planning

Nothing needs an API key. To let `plan_system` and `POST /build` ask Gemini for the task
graph:

```bash
export SYNAPSE_X_LLM_PROVIDER=gemini
export GEMINI_API_KEY=...                        # sent in the x-goog-api-key header, never in the URL
export SYNAPSE_X_GEMINI_MODEL=gemini-2.5-flash   # optional
```

The model's JSON is checked against the plan schema. If the call fails or the JSON doesn't
match, the rule-based plan is used and `notes` says why. Tests use `FakeLLM` and an httpx
mock transport, so they never touch the network.

## Development

```bash
make setup         # uv sync --locked
make check         # ruff check + ruff format --check + mypy --strict + pytest with coverage
make requirements  # regenerate requirements.txt (for Vercel) from uv.lock
```

CI (`.github/workflows/ci.yml`, actions pinned by commit SHA) runs on every push and pull
request. It runs lint, format, strict type-checking and tests with coverage on Python
3.11/3.12/3.13, then `pip-audit`, the quickstart from a clean checkout, and the frontend
type-check, build and `npm audit`.

The tests cover each core module and every MCP tool through the SDK client in process,
including the error cases. An integration test starts both servers as subprocesses and
talks to them over stdio. The scaffold tests write the generated project to disk and run
`ruff check` and `pytest` on it.

## Limits

- The design-doc check matches keywords. It shows whether a topic has a section, not
  whether the section is any good.
- The audit is a handful of regex rules plus a parse check, written for FastAPI-style
  modules. It is not a linter or a security scanner.
- Scaffolding fills templates. Backend tasks become endpoint stubs; there is no business logic.
- Dependency parsing reads only what is declared. It does not resolve versions, follow
  `-r` includes or check advisories.
- The API's event log is in memory and resets on restart. The API has no authentication,
  so don't expose it publicly beyond the read-only demo.
- `visualization/` holds Matplotlib/Manim scripts for the old README art. They are not part
  of the package and are not linted or type-checked.

## License

[MIT](LICENSE) © 2026 Kanav Jeet Singh
