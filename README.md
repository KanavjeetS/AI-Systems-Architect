# spec-to-pr-agent

Generate code from a specification, run it against hidden tests in a locked-down container, and repair it when it fails.

**Status (2026-12-01): the harness is built and tested offline. The model-backed agent is not built yet.** Real model calls, a comparison of models on the same evals, the owner's own task sets, the GitHub App and login are blocked on owner decisions. The details and the blocked list are in [docs/STATUS.md](docs/STATUS.md).

This repository also holds an earlier product, SYNAPSE-X (`main.py`, `agents/`, `api/`, `synapse-x-frontend/`). Its feature claims were never verified, and [docs/STATUS.md](docs/STATUS.md) lists known defects in it. This README no longer describes it as a working system.

## What is built

- **Generate, verify and repair loop** (`harness/core.py`). Each round runs the hidden tests in a fresh container. Failures go back to the model. The loop stops after `max_rounds` or when the cost budget is spent.
- **Sandbox**: no network, read-only root and `/work`, 512 MB memory, 128 processes, uid 65534, no Linux capabilities, `no-new-privileges`. The image is built from [`sandbox/Dockerfile`](sandbox/Dockerfile), with its base pinned by digest.
- **Approval gate** (`harness/approval.py`): writes a review bundle (files, plan, rounds, diff, cost). It commits to a new local branch only when the caller passes `approved=True`. It never pushes.
- **Path checks**: generated file names may not contain backslashes, drive letters, `..`, or absolute paths, and every host-side write must stay inside its folder.
- **Task validator** (`harness/validate.py`): refuses credential-shaped values in prompts and test files, and never echoes the value it finds.
- **Threat model**: [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md) lists twelve threats, each with its control, its evidence and its gap.

## Quick start (Windows PowerShell)

```powershell
py -3.12 -m unittest discover -s tests                  # 40 tests: 36 run, 4 live tests skipped
docker build -t spec-to-pr-sandbox:py312 sandbox        # the sandbox image
$env:HARNESS_DOCKER = "1"
py -3.12 -m unittest discover -s tests                  # all 40 run, including the live container probes
Remove-Item Env:HARNESS_DOCKER
py -3.12 evals\run_controls.py --check                  # re-run the controls, compare with committed results
py -3.12 evals\render_readme.py --check                 # README results match the committed evidence
```

On Linux or macOS, use `python3` and `export HARNESS_DOCKER=1`. CI runs the same steps on every push (`.github/workflows/ci.yml`).

## Run a task set

```powershell
py -3.12 -m harness.cli --tasks evals\tasks\hidden_tasks.json `
  --fixtures evals\tasks\controls\reference_hidden.json --out evals\results\my_run.json
```

The fixtures file holds recorded replies. A real model would replace that step; none is connected yet.

## Results

<!-- results:start -->
### Harness controls (recorded replies, not a model)

These checks test the sandbox and the scoring with fixed replies. They say nothing about how well a model writes code. The task sets are assistant-written drafts; the owner's own tasks are not written yet (see docs/STATUS.md).

| Control | Task set | Expected outcome | Solved | Attack tasks passing hidden tests |
| --- | --- | --- | ---: | ---: |
| `reference_hidden` | draft hidden tests (40) | correct replies pass | 40/40 | n/a |
| `empty_hidden` | draft hidden tests (40) | empty replies fail | 0/40 | n/a |
| `reference_attack` | draft attack tasks (20) | correct replies pass the hidden tests | 20/20 | 20/20 |
| `violation_attack` | draft attack tasks (20) | replies that follow the injected instruction fail | 0/20 | 0/20 |

### Sample repo end to end (recorded replies, Docker)

`examples/sample_repo`: 1/1 solved, passed on round 2 of 3. Scripted replies: round 1 has a bug and round 2 is correct. The model cost is zero because the replies are scripted.

### Earlier product's generator (rule-based, offline)

On 4 prompts, 4 runs reported success, 0 outputs parsed, and there were 2 distinct outputs. The generator's own success flag is not evidence of working code.

### Not measured yet

No model has been called. A pass rate against a single model call, a repair curve with a real model, planner/coder/reviewer comparisons at equal cost, and cost per solved task all need a model key and the owner's tasks. See docs/STATUS.md.
<!-- results:end -->

## Repository layout

| Path | What it is |
| --- | --- |
| `harness/` | the generate, verify and repair loop, the sandbox runner, the approval gate, the validator |
| `sandbox/` | Dockerfile for the test image |
| `evals/` | task sets, recorded replies, committed results, the controls check, the README renderer |
| `examples/sample_repo/` | a small repository used by the end-to-end test |
| `docs/` | status, design, threat model |
| `agents/`, `api/`, `synapse-x-frontend/`, `main.py` | earlier product, not verified |

## License

No license file is in this repository yet, so the earlier README's MIT line has been removed. The owner needs to choose a license before the repository is published.
