# Sandbox image for the hidden tests. The harness runs `python -m unittest` in this image and
# nothing else. The harness sets the isolation flags (no network, read-only root, uid 65534, no
# capabilities); see build_docker_command in harness/core.py.
#
# The base is pinned by digest, so rebuilding this image cannot change the interpreter under
# the recorded results. Update the digest deliberately and re-run evals/run_controls.py --check.
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Standard library only: the hidden tests import nothing that is not installed here.
WORKDIR /work
