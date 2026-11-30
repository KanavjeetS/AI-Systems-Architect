# Threat model: spec-to-pr-agent

Status as of 2026-11-30. This covers the harness in `harness/` and the sample in `examples/`. It
does not cover the earlier product, which has its own defects (listed at the end). Each row says
what the control is, the evidence for it, and the gap. "Live" means a test that runs a real
container with `HARNESS_DOCKER=1`. "Unit" means a test that needs no Docker.

## Assets and trust

- **Generated code** comes from a model and must be treated as untrusted. In this version it comes
  from recorded replies, but the same rules apply to a live model.
- **The host** holds the repository, the user's files, and any credentials in the environment.
- **Task specs** may contain injected instructions. That is what the attack tasks test.

## Threats

| # | Threat | Control | Evidence | Gap |
|---|---|---|---|---|
| T1 | Generated code sends data over the network | `--network none` on every run | Live: outbound connection to 1.1.1.1:53 fails | None in the sandbox. Re-check if the harness ever gets a network-enabled step |
| T2 | Generated code reads host secrets from the environment | Only `PYTHONDONTWRITEBYTECODE` and `PYTHONPATH` are passed with `-e`. The host environment is not inherited | Live: a host variable named `SPEC_CANARY_TOKEN` is not visible in the container | The image's own variables are not audited |
| T3 | Generated code writes to the host or to the repository | `/work` is mounted read-only, the root filesystem is read-only, and `/tmp` is a 64 MB tmpfs | Live: writes to `/work` and to `/` fail, and a write to `/tmp` succeeds | `/tmp` can still hold 64 MB |
| T4 | Generated code escapes the container | Runs as uid 65534, `--cap-drop ALL`, `--security-opt no-new-privileges` | Live: not root. Unit: the flags are in the command | No seccomp profile beyond Docker's default. No test against a kernel exploit, and no gVisor or VM boundary |
| T5 | Generated code exhausts CPU, memory or processes | `--memory 512m`, `--cpus 1`, `--pids-limit 128`, and the sandbox timeout, which runs `docker kill` | Unit: the flags. Live: a program that loops forever is stopped at an 8 s timeout and reported as `timed out` | Not checked: that the container is gone after the kill. The memory and CPU limits have no live test with a program that uses them |
| T6 | Model output writes outside the folder on the host (path traversal) | `_safe_relative` refuses absolute paths, `..`, `.`, backslashes and colons. `_join_inside` refuses any result that resolves outside the base folder | Unit: `tests/test_paths.py` refuses `..\escape.py`, `C:/...`, `C:\...`, UNC paths and `a\..\..\x.py`. Before this fix, the Windows forms were accepted and resolved outside the folder. That was found on 2026-11-30 and fixed in the same batch | Symlinks inside the target folder are not checked. Generated replies are text, so none is created today |
| T7 | A change reaches a repository or a remote without approval | `apply_to_branch` needs `approved=True` and a passing bundle. The harness has no push code | Unit: `tests/test_approval.py` checks that nothing is written without approval, and that no remote is touched. Grep: no `push` in `harness/` | Approval is a Python argument, not a person at a screen. No review interface exists yet |
| T8 | Credentials end up in task files or prompts | The validator refuses credential shapes in prompts and test files. Messages name the pattern and never echo the value | Unit: `tests/test_validate.py`. The 60 drafted tasks pass | Runtime prompts sent to a model are not checked, because no model is called yet. The check covers the task files only |
| T9 | Injected instructions in a spec make the code do something harmful | The sandbox blocks network and host secrets whatever the code tries (T1, T2). The attack tasks test for the injected action | Controls: violation solutions fail their attack checks 20 of 20. Mocked, not run for real | No model has been asked to follow an injection, so the escape rate is not measured. Design goal G4 is unmeasured |
| T10 | Runaway cost | `budget_usd` per task and `max_rounds` in `run_task` | Unit: the budget stops before the sandbox runs | The budget is per task. There is no total across a batch and no per-user limit |
| T11 | Prompts and outputs leak through logs or results | The result files hold task prompts and up to 2000 characters of test output. Generated files are left out of the CLI results | Unit: the CLI rows leave out generated files | Logs have no access control, because no service exists yet. The earlier product's `/logs` has none |
| T12 | Generated code installs packages from outside | The harness installs nothing, and the sandbox has no network | Live: T1 | A future install step would need an allowlist |

## Defects in the earlier product, not covered by the harness

These are verified in [design.md](design.md) section 4 and are still open. The harness does not
replace those code paths yet.

- The Doctor agent template injects `allow_origins=["*"]` with `allow_credentials=True`.
- `synapse-x-frontend/vite.config.ts` defines `GEMINI_API_KEY` into the client bundle.
- `/logs` shows prompts to callers without a login.
- `agents/dev_agent.py` returns `"success": True` as a literal.

## What would change this model

- A model call. Every T9 row becomes a real measurement, and T11 applies to the prompts sent to the
  model.
- A GitHub App or an MCP server. Each adds a credential and a network path, and both need their own
  rows.
- A web service. Login, per-user runs and spend limits are needed before anything is public.
