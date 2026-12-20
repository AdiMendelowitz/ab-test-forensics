"""abf run case03: the notebook runs only after a fresh run_cell.json from the fetched slice."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from abforensics import cli
from abforensics.simulation import oc_case03

STAMP = Path("results/case03/run_cell.json")
SURROGATE_STAMP = Path("data/generated/case03_synthetic/run_cell.json")


def _write(path: Path, source: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"source": source}), encoding="utf-8")


@pytest.fixture
def root(tmp_path, monkeypatch):
    nb = tmp_path / "case_studies" / cli.CASES["case03"] / "analysis.ipynb"
    nb.parent.mkdir(parents=True)
    nb.write_text(json.dumps({"cells": [], "metadata": {}, "nbformat": 4, "nbformat_minor": 5}))
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append((cmd, kwargs))
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(subprocess, "run", fake_run)
    return tmp_path, calls


def test_surrogate_fallback_with_a_stale_real_file_is_refused(root, monkeypatch, capsys) -> None:
    root, calls = root
    _write(root / STAMP, "opsd")
    os.utime(root / STAMP, ns=(1, 1))

    def fake(r, *, synthetic=False):
        _write(Path(r) / SURROGATE_STAMP, "surrogate")
        return 0

    monkeypatch.setattr(oc_case03, "cmd_run", fake)
    assert cli.cmd_run(root, "case03") == 1
    assert calls == []
    assert "notebook not executed" in capsys.readouterr().err


def test_no_file_written_is_refused(root, monkeypatch) -> None:
    root, calls = root
    monkeypatch.setattr(oc_case03, "cmd_run", lambda r, *, synthetic=False: 0)
    assert cli.cmd_run(root, "case03") == 1
    assert calls == []


def test_fresh_opsd_file_runs_nbconvert(root, monkeypatch) -> None:
    root, calls = root

    def fake(r, *, synthetic=False):
        _write(Path(r) / STAMP, "opsd")
        return 0

    monkeypatch.setattr(oc_case03, "cmd_run", fake)
    assert cli.cmd_run(root, "case03") == 0
    ((cmd, kwargs),) = calls
    nb = root / "case_studies" / cli.CASES["case03"] / "analysis.ipynb"
    assert cmd[1:4] == ["-m", "nbconvert", "--to"] and cmd[4] == "notebook"
    assert cmd[-1] == str(nb) and "--execute" in cmd and "--inplace" in cmd
    assert kwargs["cwd"] == nb.parent
