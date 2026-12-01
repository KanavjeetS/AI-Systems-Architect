# spec-to-pr-agent: status

Status as of 2026-12-01. **The enhancement is not complete.** This file lists what is built and
tested, what is blocked on a decision or a credential, and what is not started. The design is in
[design.md](design.md). The gap list is section 4 of the upgrade report.

## Built and tested (offline)

- **Generate, verify and repair loop** (`harness/core.py`). Each round runs the hidden tests in a
  sandbox. Failures go back to the model, and the loop stops after k rounds or when the cost budget
  is spent. Unit tests cover pass on round 1, repair, max rounds, budget, no reply, unsafe paths,
  and what a passing round keeps.
- **Sandbox** (Docker). Each run has no network, a read-only root and a read-only `/work`, a
  512 MB memory limit, a 128-process limit, uid 65534, and no Linux capabilities. The image is
  `spec-to-pr-sandbox:py312`, built from [`sandbox/Dockerfile`](../sandbox/Dockerfile) with its base
  pinned by digest; it no longer depends on an image from another repository. The live tests check:
  - no outbound connection;
  - a host variable named like a secret is not visible inside the container;
  - the root filesystem and `/work` are read-only;
  - `/tmp` is writable, so the write probes are not failing for another reason;
  - the process is not root.
- **Approval gate** (`harness/approval.py`). It writes a review bundle (`review.json` and
  `review.md`: files, plan, rounds, diff, cost). It writes to a new local branch and commits only
  when the caller passes `approved=True`. It refuses failed bundles, unsafe file paths, and unsafe
  branch names, and it checks paths before git runs. It never pushes.
- **End-to-end on a sample repo** (`examples/sample_repo`). Scripted replies: round 1 has a bug,
  round 2 is correct. In a real container round 1 fails and round 2 passes. The approved change then
  lands on a local branch of a copy of the sample repo.
- **Task validator** (`harness/validate.py`) and draft task sets (`evals/tasks/`). The drafts are
  assistant-written and do not count as the owner's tasks. The validator also refuses credential
  shapes in prompts and test files, and it never echoes the value it finds.
- **Path checks on generated file names** (`harness/core.py`). Backslashes, drive letters and `..`
  are refused, and each host-side write must land inside its folder. Before 2026-11-30 the Windows
  forms passed the check and could write outside the folder. That was found and fixed, and
  `tests/test_paths.py` covers it.
- **Threat model** in [THREAT_MODEL.md](THREAT_MODEL.md). It has twelve threats, each with its
  control, its evidence and its gap.
- **Reproducible controls** (`evals/run_controls.py --check`). Re-runs the four control task sets
  in Docker and compares solved counts, per-task outcomes and settings with the committed files.
  All four reproduced on 2026-12-01 on the pinned sandbox image.
- **CI** (`.github/workflows/ci.yml`). On every push: unit tests, the live Docker tests on the
  pinned image, the controls check and the README results check.

## Test status

`python -m unittest discover -s tests` runs 40 tests. Without Docker, 36 pass and 4 are skipped
(the live tests). With `HARNESS_DOCKER=1` all 40 pass, including the live probes, the network
block, the timeout kill and the sample repo in a real container. The live runs were on 2026-11-30 and again on 2026-12-01 (the second on the pinned
sandbox image) against a Docker engine version 29.6.1.

## Results on disk

- `evals/results/e2e_sample.json`: the sample repo through the CLI in Docker. 1 of 1 solved, at
  round 2. Cost is $0 because the replies are scripted.
- `evals/results/controls/*.json`: control runs on the draft task sets. Correct solutions pass
  40 of 40 hidden tasks and 20 of 20 attack tasks. Empty replies pass 0 of 40. Attack-following
  solutions pass 0 of 20. Re-run on 2026-11-30 after the path and capability changes. The results
  match the earlier ones, apart from the elapsed-time text in the test output and a new
  `final_plan` field on each row.
- `evals/results/baseline_rule_based.json`: the earlier product's generator on four prompts. All
  four runs reported success, none parsed (syntax error: `unexpected indent at line 1`), and there
  were 2 distinct outputs.

## Blocked on a decision or a credential

| Item | Why it is blocked | Who decides |
|---|---|---|
| Real model calls (plan, files, tests as structured output) | No model key. Decision 1 keeps recorded replies first | Owner: provide a key and a provider |
| Evals with a real model: pass rate against a single call, a repair loop, and planner/coder/reviewer agents at equal cost; repair curve; cost per solved task | Needs the model above | Owner |
| 40 hidden-test tasks and 20 attack tasks | Decision 2: the owner writes them. The drafts in `evals/tasks/` are assistant-written and do not count | Owner |
| Semgrep scan before a PR; code-quality metric (G5) | Semgrep is not installed (not on PATH). Installing it is a download | Owner: approve the install |
| GitHub App and MCP server (stdio and HTTP) | Decision 3 defers the App. The owner needs to create it | Owner |
| Login, per-user runs and logs, spend limits, run viewer | Needs an auth provider choice | Owner |

## Not started

- Job queue with resumable runs, a trace of model and tool calls, pluggable models.
- Postgres for runs, Redis for the queue, a production deployment.
- Measured escape rates. The threat model is written, but its T9 row is still unmeasured: the
  sandbox and the mocked attack checks are tested, and no model has tried to escape the sandbox.

## Defects in the earlier product, not fixed here

These are verified in `docs/design.md` section 4 and the audit. The new harness does not replace
the old code paths yet, and fixing them in place would mean rewriting the generator, which needs a
model.

- `agents/dev_agent.py:141`: `"success": True` is a literal.
- `agents/doctor_agent.py`: injects `allow_origins=["*"]` with `allow_credentials=True` into
  generated code.
- `synapse-x-frontend/vite.config.ts`: the `define` block puts `GEMINI_API_KEY` into the client
  bundle.
- `agents/parent_agent.py`: routes by substring keyword matching.
- `/logs` shows prompts to unauthenticated callers. GitHub access is an in-memory mock. The MCP
  registry reports "connected" without checking.

Quick fixes for the key in the bundle and the wildcard CORS are possible now, but they change
behaviour of the earlier product. They need your decision first.
