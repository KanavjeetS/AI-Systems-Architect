from __future__ import annotations

from pathlib import Path

import pytest

from synapse_x.servers import repo, review


def test_repo_cli_rejects_missing_root(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as info:
        repo.main(["--root", str(tmp_path / "missing")])
    assert info.value.code == 2
    assert "not a directory" in capsys.readouterr().err


def test_review_cli_rejects_bad_llm_config(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("SYNAPSE_X_LLM_PROVIDER", "gemini")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(SystemExit) as info:
        review.main([])
    assert info.value.code == 2
    assert "GEMINI_API_KEY" in capsys.readouterr().err
