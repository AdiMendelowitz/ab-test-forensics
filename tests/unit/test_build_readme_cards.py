"""Tests for scripts/build_readme_cards.py on a synthetic root and a font that ships with the
plotting library, so no Windows font is needed. The values below appear in no artefact."""

from __future__ import annotations

import copy
import importlib.util
import re
import sys
from pathlib import Path

import pytest
from matplotlib.font_manager import findfont

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "build_readme_cards.py"
spec = importlib.util.spec_from_file_location("build_readme_cards_t", SCRIPT)
assert spec is not None and spec.loader is not None
mod = importlib.util.module_from_spec(spec)
sys.modules["build_readme_cards_t"] = mod
spec.loader.exec_module(mod)

TOKENS = mod.load_json(SCRIPT.parents[1] / ".github" / "readme" / "tokens.json")
FONT = str(findfont("DejaVu Sans"))
FONTS = dict.fromkeys(("serif_bold", "sans", "sans_semibold", "mono"), FONT)
TOKENS["fonts"] = dict(FONTS)
RAW = {
    ("B", "dashboard_day14", "rejection_rate"): "0.23456",
    ("B", "itt_routed", "rejection_rate"): "0.04321",
    ("D", "dashboard_day14", "coverage_vs_itt"): "0.81234",
    ("D", "itt_routed", "coverage_vs_itt"): "0.93456",
    ("D", "dashboard_day14", "rule_ship_rate"): "0.31234",
    ("D", "itt_routed", "rule_ship_rate"): "0.12345",
}
PRINTED = ("23.5", "4.3", "81.2", "93.5", "31.2", "12.3")
CARDS = {
    "banner": {"left": "left text", "right": "right text"},
    "lead-case01": {
        "kicker": "KICKER",
        "headline": "Reads {fpr_dash}% where the other keeps {fpr_itt}%",
        "rows": [
            {
                "label": "False positives under a true null",
                "nominal": 5,
                "dash": "fpr_dash",
                "itt": "fpr_itt",
            },
            {
                "label": "Coverage of the 95% interval",
                "nominal": 95,
                "dash": "cov_dash",
                "itt": "cov_itt",
            },
            {
                "label": "Lift bound clears the +1.0% floor",
                "nominal": None,
                "dash": "ship_dash",
                "itt": "ship_itt",
            },
        ],
        "legend_dash": "first",
        "legend_itt": "second",
        "legend_tick": "tick",
        "source": "{B} runs",
    },
    "stats-case01": {
        "tiles": [
            {"fill": "butter", "big": "{fpr_dash}%", "small": "first"},
            {"fill": "teal", "big": "{cov_dash}%", "small": "second"},
            {"fill": "coral", "big": "{ship_dash}%", "small": "third"},
            {"fill": "blue", "big": "{fpr_itt}%", "small": "fourth"},
        ]
    },
    "case-01": {
        "num": "01",
        "accent": "coral",
        "title": "A title",
        "question": "A question?",
        "status": "built",
    },
    "case-04": {
        "num": "04",
        "accent": "butter",
        "title": "Planned",
        "question": "",
        "status": "planned",
    },
}


def write_root(root: Path, drop: str | None = None) -> None:
    (root / "results" / "case01").mkdir(parents=True)
    header = "scenario,estimator,B,rejection_rate,coverage_vs_itt,rule_ship_rate"
    rows = {}
    for (scenario, estimator, column), raw in RAW.items():
        rows.setdefault((scenario, estimator), {})[column] = raw
    lines = [header]
    for (scenario, estimator), cols in rows.items():
        cells = (cols.get(c, "0.5") for c in header.split(",")[3:])
        lines.append(f"{scenario},{estimator},777,{','.join(cells)}")
    (root / "results" / "case01" / "oc_scenarios.csv").write_text(
        "\n".join(lines) + "\n", encoding="utf-8"
    )
    printed = [p for p in PRINTED if p != drop]
    table = "\n".join(f"| row {i} | {p}% (0.1) | 1% |" for i, p in enumerate(printed))
    text = (
        "# Title\n\nnominal 5% and 95% interval and +1.0% floor.\n\n"
        "<summary>Case 01 operating characteristics</summary>\n\n"
        "| Measure | A | B |\n| :--- | ---: | ---: |\n" + table + "\n\nAfter the table.\n"
    )
    (root / "README.md").write_text(text, encoding="utf-8")


def build(
    root: Path, out: Path, tokens: dict | None = None, skip: tuple[str, ...] = ()
) -> list[str]:
    return mod.build(
        root,
        out,
        fonts=FONTS,
        tokens=tokens or TOKENS,
        cards={k: copy.deepcopy(v) for k, v in CARDS.items() if k not in skip},
        strict_fit=False,
        report=lambda *_: None,
    )


def test_contrast_function():
    assert round(mod.contrast_ratio("#000000", "#ffffff"), 1) == 21.0
    assert mod.contrast_ratio("#123456", "#123456") == 1.0


def test_low_contrast_pair_is_refused(tmp_path):
    write_root(tmp_path / "root")
    tokens = copy.deepcopy(TOKENS)
    tokens["dark"]["ink"] = tokens["dark"]["tile"]
    with pytest.raises(mod.ContrastError):
        build(tmp_path / "root", tmp_path / "out", tokens)
    assert mod.main(["--root", str(tmp_path / "nowhere")]) != 0


def test_built_cards_hold_no_text_or_url(tmp_path):
    write_root(tmp_path / "root")
    assert build(tmp_path / "root", tmp_path / "out") == []
    files = sorted((tmp_path / "out").rglob("*.svg"))
    assert len(files) == 2 * len(CARDS)
    for path in files:
        svg = path.read_text(encoding="utf-8")
        for needle in ("<text", "<use", "<image", "<script", "<style", "filter"):
            assert needle not in svg, (path, needle)
        assert "http" not in re.sub(r'xmlns(:\w+)?="[^"]*"', "", svg)
        assert 'role="img"' in svg and "aria-label=" in svg


def test_two_builds_are_identical(tmp_path):
    write_root(tmp_path / "root")
    build(tmp_path / "root", tmp_path / "a", skip=("lead-case01", "case-01"))
    build(tmp_path / "root", tmp_path / "b", skip=("lead-case01", "case-01"))
    names = sorted(
        p.relative_to(tmp_path / "a") for p in (tmp_path / "a").rglob("*") if p.is_file()
    )
    assert names
    for name in names:
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes()


def _filled_boxes(svg: str) -> list[tuple[float, float, float, float]]:
    """Bounding boxes of filled paths (``M`` is absolute, the other commands are relative)."""
    boxes = []
    for data, style in re.findall(r'<path d="([^"]*)" style="([^"]*)"', svg):
        fill = re.search(r"fill: ([^;]+)", style)
        if fill is None or fill.group(1).strip() == "none":
            continue
        xs, ys = [], []
        cur = (0.0, 0.0)
        for cmd, args in re.findall(r"([MLQCZz])([^MLQCZz]*)", data):
            nums = [float(t) for t in re.findall(r"-?\d+(?:\.\d+)?", args)]
            if cmd in "Zz":
                continue
            base = (0.0, 0.0) if cmd == "M" else cur
            pts = [(base[0] + nums[i], base[1] + nums[i + 1]) for i in range(0, len(nums), 2)]
            xs += [p[0] for p in pts]
            ys += [p[1] for p in pts]
            cur = pts[-1]
        boxes.append((min(xs), min(ys), max(xs), max(ys)))
    return boxes


def test_no_card_draws_a_ground_rectangle(tmp_path):
    write_root(tmp_path / "root")
    build(tmp_path / "root", tmp_path / "out")
    for theme in mod.THEMES:
        for path in sorted((tmp_path / "out" / theme).glob("*.svg")):
            svg = path.read_text(encoding="utf-8")
            size = re.search(r'width="(\d+)" height="(\d+)"', svg)
            assert size is not None
            canvas = (0.0, 0.0, float(size.group(1)), float(size.group(2)))
            for box in _filled_boxes(svg):
                assert any(abs(a - b) > 0.2 for a, b in zip(box, canvas, strict=True)), path
            assert TOKENS[theme]["ground"].lower() not in svg.lower(), path
            assert "fill-opacity" not in svg, path


def test_twin_check_fails_when_a_printed_value_is_missing(tmp_path):
    write_root(tmp_path / "root", drop="31.2")
    with pytest.raises(mod.TwinError, match="ship_dash"):
        build(tmp_path / "root", tmp_path / "out")


def test_rounding_is_half_up_from_the_stored_string():
    assert mod.round_percent("0.10650") == "10.7"
    assert mod.round_percent("0.10649") == "10.6"
    assert mod.round_half_up("85.62", 1) == "85.6"
