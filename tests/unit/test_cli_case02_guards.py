"""Guards of the Case 02 commands: a run without its data, and a run over its time limit."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from abforensics import cli
from abforensics.simulation import oc_case02, oc_case02_sweeps, ranking_incident

ROOT = Path(__file__).resolve().parents[2]
CASE = cli.CASES["case02"]


def test_run_case02_without_data_refuses(tmp_path, monkeypatch, capsys):
    manifest = Path("data/manifests/case02.json")
    (tmp_path / manifest).parent.mkdir(parents=True)
    shutil.copy(ROOT / manifest, tmp_path / manifest)
    notebook = tmp_path / "case_studies" / CASE / "analysis.ipynb"
    notebook.parent.mkdir(parents=True)
    notebook.write_text("{}", encoding="utf-8")

    def executed(*args, **kwargs):
        raise AssertionError("the notebook was executed")

    monkeypatch.setattr(subprocess, "run", executed)
    assert cli.cmd_run(tmp_path, "case02") == 2
    assert (
        "abf run case02: data/generated/case02/users.parquet is missing; run abf simulate case02 "
        "first (a --synthetic run writes data/generated/case02_synthetic, which the notebook "
        "does not read)"
    ) in capsys.readouterr().err


@pytest.mark.parametrize("sweeps", [False, True])
def test_case02_over_its_time_limit_returns_1(sweeps, tmp_path, monkeypatch, capsys):
    config = yaml.safe_load((ROOT / "case_studies" / CASE / "config.yaml").read_text("utf-8"))
    config["operating_characteristics"]["time_limit_minutes"] = 0
    config["operating_characteristics"]["sweeps"]["time_limit_minutes"] = 0
    folder = tmp_path / "case_studies" / CASE
    folder.mkdir(parents=True)
    (folder / "config.yaml").write_text(yaml.safe_dump(config), encoding="utf-8")
    seen = []

    def runner(*args, out_dir, **kwargs):
        seen.append(out_dir)
        return {"replicates": 1, "workers": 1, "wall_clock_seconds": 0.0}

    monkeypatch.setattr(ranking_incident, "load_base", lambda path: None)
    monkeypatch.setattr(oc_case02, "run_oc_case02", runner)
    monkeypatch.setattr(oc_case02_sweeps, "run_sweeps_case02", runner)
    code = cli._cmd_oc_case02(
        tmp_path,
        "case02",
        replicates=None,
        sweep_replicates=None,
        seed=None,
        jobs=None,
        max_seconds=None,
        sweeps=sweeps,
    )
    assert code == 1
    assert "against 0 min: FAIL" in capsys.readouterr().out
    assert seen == [tmp_path / "results" / "case02"]
