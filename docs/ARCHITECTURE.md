# SYNAPSE-X architecture

## Context

SYNAPSE-X started as a demo of a "self-organizing" multi-agent system whose MCP layer
was simulated with in-memory dictionaries. Version 0.2 replaces that with two real
Model Context Protocol servers built on the official Python SDK (`mcp`), and keeps the
deterministic plan → scaffold → audit pipeline behind a small HTTP API.

## Goals

- Give an MCP client (Claude Desktop, Claude Code, any SDK client) a few tools that help
  with architecture work: understanding a repository's components and dependencies, and
  reviewing design documents and service code.
- Be safe to point at a real project: read-only, confined to one directory, no network.
- Work with no API keys. An LLM is optional and only used for planning.

## Non-goals

- Writing to the user's project, running its code, or pushing to Git hosts.
- Semantic code review. The audit and the design-doc check are lexical/AST heuristics.

## Components

```mermaid
flowchart LR
    subgraph clients[MCP clients]
        CD[Claude Desktop / Code]
        SDK[mcp.Client]
    end
    subgraph pkg[synapse_x package]
        REPO[synapse-x-repo server]
        REV[synapse-x-review server]
        API[FastAPI app]
        subgraph core[core modules]
            SB[sandbox.Workspace]
            MF[manifests]
            INV[inventory]
            DR[design_review]
            AU[audit]
            PL[planning]
            SC[scaffold]
            PIPE[pipeline]
        end
        LLM[llm: Gemini or Fake]
    end
    CD -- stdio --> REPO
    CD -- stdio --> REV
    SDK -- stdio / in-process --> REPO
    REPO --> SB --> MF
    SB --> INV --> MF
    REPO --> DR
    REV --> DR
    REV --> AU
    REV --> PL
    REV --> SC
    API --> PIPE --> PL & SC & AU
    PL -. optional .-> LLM
    DASH[React dashboard / static page] -- HTTP --> API
```

| Module | Responsibility |
|--------|----------------|
| `sandbox.py` | Resolves every path inside one root; rejects `..`, outside absolute paths, escaping symlinks, NUL bytes; caps file size at 1 MB. |
| `manifests.py` | Parses `pyproject.toml`, `requirements*.txt`, `package.json`, `go.mod`, `Cargo.toml` into one `Dependency` shape. |
| `inventory.py` | Walks a tree (no symlinks, skips vendored/build dirs, depth and file limits) and reports components, languages and Docker/CI/IaC files. |
| `design_review.py` | Scores Markdown against a 14-item checklist (or a custom one) and lists unfinished-work markers (to-do, to-be-decided, fix-me). |
| `audit.py` | AST syntax check plus regex rules; optional fixes that are re-parsed before being returned. |
| `planning.py` | Rule-based task graph; optional LLM plan validated by a Pydantic schema, with fallback. |
| `scaffold.py` | Templates for a FastAPI service, its test, Dockerfile, deploy script and CI workflow. |
| `pipeline.py`, `api.py` | `POST /build` runs plan → scaffold → audit and returns the files. |

## Alternatives considered

- **Keep the simulated MCP layer.** Rejected: it claimed protocol compliance without a
  protocol. Real servers can be used from any MCP client and tested with the SDK client.
- **One server with every tool.** Rejected: separating the filesystem-reading tools from
  the pure text tools lets a client grant directory access only where it is needed.
- **MCP SDK 1.x (`FastMCP`).** The 2.x `MCPServer` API is current and gives structured
  output schemas and argument validation from type hints.
- **LLM-first planning.** Rejected as the default: it needs a key, network access and
  output validation. The rule-based planner is the default; the LLM is opt-in.

## Interfaces

- MCP tools (stdio): see the README tool table. Inputs are typed and validated by the SDK
  from the function signatures (Pydantic), outputs are structured (`outputSchema`).
- HTTP: `GET /health`, `POST /build`, `GET /logs`, `GET /mcp/servers`.

## Security

- The repo server only reads under `--root`; all tools are annotated read-only.
- No tool opens a network connection. The planner calls Gemini only when
  `SYNAPSE_X_LLM_PROVIDER=gemini`; the key is sent in the `x-goog-api-key` header.
- Caller mistakes become MCP tool errors with a clear message; unexpected exceptions are
  reported by the SDK without internal details.
- The HTTP API allows CORS only for configured origins and has no state-changing endpoint
  beyond an in-memory, capped event log.

## Scalability and limits

Everything runs in-process and synchronously. Limits keep a single call bounded:
1 MB per file read, 50,000 files and 20 directory levels per inventory, 200,000 characters
per document or module, 2,000 characters per planning prompt, 1,000 events in the API log.

## Observability

The MCP servers log to stderr through the SDK (stdout is the protocol channel). The HTTP
API records one event per pipeline stage in a capped in-memory log served at `GET /logs`.

## Failure modes

- Unparseable manifests are reported as warnings in the inventory, not as a crash.
- Large trees: the walk stops at `max_files` and sets `truncated`.
- LLM errors or invalid JSON fall back to the rule-based plan with a note.

## Testing

Unit tests for every module, in-process MCP tests for every tool (including error cases),
and an integration test that launches both servers over stdio with the SDK client. The
scaffold tests write the generated project to disk and run `ruff check` and `pytest` on it.

## Risks and open questions

- The design-doc check is keyword-based and can be fooled by headings that only mention a topic.
- The MCP SDK 2.x API is new; the package pins `mcp>=2.4,<3`.
