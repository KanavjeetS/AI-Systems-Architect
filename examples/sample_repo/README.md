# Sample repo for spec-to-pr-agent

A small target for the end-to-end test. `task.json` holds one task with hidden tests.
`replies.json` holds two scripted rounds: round 1 has a bug in `mul`, and round 2 is correct.
The harness runs the hidden tests against the files in each round. The first round fails,
and the second round passes.

The replies are scripted, not written by a model. This sample tests the loop, the sandbox and
the approval step. It says nothing about how well a model writes code.

Run the live version (needs Docker and the image named in `harness/core.py`):

```powershell
$env:HARNESS_DOCKER = "1"
python -m unittest tests.test_sample_repo -v
```
