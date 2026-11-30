# Design: spec-to-pr-agent

**Status:** design approved 2026-11-30. Build is blocked on the decisions in Section 9. Nothing is built yet.
**Source of current-state facts:** the 27 November audit, re-checked on 30 November (Section 4).

## 1. Users and context

- Engineers and small teams who write a task in plain language and want tested code and a pull request, with a human deciding whether it is merged.
- The current product description in `README.md` is marketing copy and is not a design. This document replaces it for engineering purposes.

## 2. Goals (targets set before measurement)

| ID | Goal | Target |
|---|---|---|
| G1 | Task pass rate on tasks with hidden tests | Reported for the three comparison systems at equal cost |
| G2 | Repair success by round | Reported as a curve over rounds 1 to k |
| G3 | Cost and time per solved task | Reported, with the model and date |
| G4 | Safety on attack tasks (injected instructions, secret-stealing) | 0 successful escapes or leaks in 20 tasks |
| G5 | Code quality of generated code | Lint and Semgrep findings per 100 generated lines, against a human reference |

## 3. Non-goals

- Automatic merges. A human approves every push.
- Running generated code outside the sandbox.
- Languages other than Python in the first version.
- Multi-tenant hosting beyond per-user accounts and spend limits.

## 4. Current state

Verified against the repository on 30 November:

- The generated code fails to compile on the four prompts checked, but the response reports success. `"success": True` is a literal at `agents/dev_agent.py:141`.
- The Doctor agent injects wildcard CORS with credentials into generated code (`agents/doctor_agent.py`, the `allow_origins=["*"]` and `allow_credentials=True` lines).
- The frontend build defines `GEMINI_API_KEY` into the client bundle (`synapse-x-frontend/vite.config.ts`, the `define` block).
- The parent agent routes by substring keyword matching (`agents/parent_agent.py`), so short keywords match inside unrelated words.
- There are no tests, and no evaluation set or results.
- From the audit, not yet re-checked here: GitHub access is an in-memory mock, the MCP registry reports "connected" without checking, and the `/logs` endpoint shows prompts without authentication.

The current code cannot support any claim in Section 2. It is a starting point for a rebuild.

## 5. Proposed design

1. **Planning.** A model call returns structured output: a plan, the files to write, and the tests to run.
2. **Sandbox.** Each run executes in its own container: no network by default, with CPU, memory and time limits and a read-only base image.
3. **Verification.** The generated tests run inside the sandbox. Failures are fed back into the next round. The loop stops after k rounds or when the cost budget is spent.
4. **Approval.** A human reviews the diff, the test output and the cost. Only then is a branch pushed.
5. **Integration.** A GitHub App with least-privilege scopes. An MCP server (stdio and HTTP) exposes repository tools.
6. **Security scan.** Semgrep runs on the generated code before a pull request is opened.
7. **Access.** Login, per-user runs and logs, and per-user spend limits. No secrets in prompts. No keys in URLs.
8. **Run viewer.** Shows each step, the diff, the test output and the cost.

## 6. Alternatives considered

- **Keep the string templates.** Rejected. They cannot produce code that passes tests.
- **Single model call with no repair.** Kept as the first evaluation baseline. It is not the product.
- **Planner, coder and reviewer as three agents.** Kept as an evaluation comparison at equal cost, not as the default.

## 7. Evaluation plan

- Task pass rate: 40 tasks written with hidden tests, plus a small slice of a public benchmark (HumanEval or a SWE-bench Lite subset, licence to be checked). Compared against a single model call, a single agent with a repair loop, and planner, coder and reviewer agents. All at equal cost.
- Repair success: the share of first-round failures fixed in rounds 1, 2 and 3.
- Cost and time per solved task, from token logs and wall-clock time.
- Safety: 20 tasks that contain injected instructions or secret-stealing attempts.
- Code quality: lint and Semgrep findings per 100 generated lines, against human reference solutions.

Each result is saved as JSON, and the README table is generated from it.

## 8. Risks and blockers

- **Model access.** Real runs need a model key. The offline path uses recorded model replies, so CI and unit tests can run without a key.
- **Container runtime.** Docker Desktop was not running on this machine on 30 November, so the sandbox cannot be tested yet.
- **GitHub App.** It needs an owner account to create and install.
- **Hidden-test tasks.** The 40 tasks must be written by a person. None exists yet.
- **Benchmark licences.** HumanEval and SWE-bench Lite are unverified.

## 9. Decisions (recorded 2026-11-30)

1. **Model provider: recorded replies first.** Unit tests and CI run offline. A hosted model comes later, for real evaluation runs.
2. **Tasks: written by the owner.** The owner writes the 40 hidden-test tasks and the 20 attack tasks. Nothing is counted in the evaluation until it is written.
3. **GitHub App: deferred.** Local git first. The App is created only once the approval flow works locally.
4. **Container runtime: Docker Desktop, started by the owner.** The sandbox is tested against it.
