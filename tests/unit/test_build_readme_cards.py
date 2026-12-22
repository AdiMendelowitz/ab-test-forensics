"""Tests for scripts/build_readme_cards.py on a synthetic root and a font that ships with the
plotting library, so no Windows font is needed. The values below are synthetic, except the Case 03
hour-level rate of test (h)."""

from __future__ import annotations

import copy
import importlib.util
import json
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
    "hero": {
        "chip": "CHIP",
        "headline": ["First part ", "accent words", ", last part"],
        "accent": 1,
        "dek": "A short dek.",
        "button": "Read it →",
    },
    "lead-case01": {
        "accent": "coral",
        "kicker": "KICKER",
        "headline": "{B} runs",
        "sub": "A share",
        "bars": [
            {"label": "First", "key": "fpr_dash", "mark": "coral"},
            {"label": "Second", "key": "fpr_itt", "mark": "teal"},
        ],
        "axis_max": 40,
        "nominal": 5,
        "nominal_label": "nominal",
        "source": "A source",
    },
    **{
        f"lead-case0{n}": {
            "accent": accent,
            "kicker": "KICKER",
            "headline": f"Reads {{{a}}}% and {{{b}}}%",
            "rows": [{"label": "A measure", "nominal": 5, "a": a, "b": b}],
            "legend_a": "first",
            "legend_b": "second",
            "legend_tick": "tick",
            "source": source,
        }
        for n, accent, a, b, source in (
            (2, "teal", "c02_naive", "c02_delta", "{c02_splits} splits"),
            (3, "blue", "c03_hour", "c03_jack", "{c03_B} draws"),
        )
    },
    "stats": {
        "tiles": [
            {"fill": "butter", "kicker": "K1", "mark": "1", "big": "{fpr_dash}%", "small": "first"},
            {"fill": "teal", "kicker": "K2", "mark": "2", "big": "{c02_naive}%", "small": "second"},
            {"fill": "coral", "kicker": "K3", "mark": "3", "big": "{c03_hour}%", "small": "third"},
            {"fill": "blue", "kicker": "K4", "mark": "4", "big": "{fpr_itt}%", "small": "fourth"},
        ]
    },
    "table-head": {"cols": ["ONE", "TWO", "THREE → FOUR"]},
    **{
        f"row-0{n}": {
            "num": f"0{n}",
            "accent": accent,
            "title": "A title",
            "breaks": "Something",
            "naive": a,
            "valid": b,
            "note": "note",
            "status": "built",
        }
        for n, accent, a, b in (
            (1, "coral", "fpr_dash", "fpr_itt"),
            (2, "teal", "c02_naive", "c02_delta"),
            (3, "blue", "c03_hour", "c03_jack"),
        )
    },
    "row-04": {
        "num": "04",
        "accent": "butter",
        "title": "Planned",
        "breaks": "",
        "naive": None,
        "valid": None,
        "note": "PLANNED",
        "status": "planned",
    },
    "chain": {
        "label": "A chain",
        "steps": [
            {"q": f"Q{i}", "text": "A question?", "case": "A case", "accent": accent}
            for i, accent in enumerate(("coral", "teal", "blue"), 1)
        ],
    },
    **{
        f"case-0{n}": {
            "accent": accent,
            "kicker": "KICKER",
            "finding": finding,
            "stamp": "Stop",
            "stamp_lines": ["do it now"],
            "cols": [["One", "a"], ["Two", "b"], ["Three", "c"]],
        }
        for n, accent, finding in (
            (1, "coral", "Over {B} runs"),
            (2, "teal", "A finding"),
            (3, "blue", "Rate {c03_hour}%"),
        )
    },
    "oc-01": {
        "panels": [
            {
                "title": "A panel",
                "nominal": nominal,
                "nominal_label": "nominal",
                "axis_max": 100,
                "keys": keys,
            }
            for nominal, keys in (
                (5, ["fpr_dash", "fpr_itt"]),
                (95, ["cov_dash", "cov_itt"]),
                (None, ["ship_dash", "ship_itt"]),
            )
        ],
        "labels": ["First", "Second"],
        "marks": ["coral", "teal"],
        "source": "{B} runs",
    },
    "share": {
        "tiles": [
            {"icon": icon, "accent": accent, "text": ["one", "two"], "case": "A case"}
            for icon, accent in (("population", "coral"), ("variance", "teal"), ("unit", "blue"))
        ]
    },
    "roadmap": {"label": "Later", "items": ["one item", "another item"]},
    **{
        f"head-0{n}": {
            "accent": accent,
            "kicker": "KICKER",
            "title": "A title",
            "question": "A question?",
            "stamp": "Stop",
            "stamp_lines": ["do it now"],
        }
        for n, accent in ((1, "coral"), (2, "teal"), (3, "blue"))
    },
}
OC_ALT = "777 runs: 23.5% 4.3% 81.2% 93.5% 31.2% 12.3%"
ALTS = dict.fromkeys(CARDS, "a card") | {
    "lead-case01": "777 runs: 23.5% and 4.3%",
    "case-01": "777 runs",
    "case-03": "53.0%",
    "oc-01": OC_ALT,
    "head-02": "the second case header",
    "lead-case02": "22.2% and 3.3% of 1,234 A/A splits",
    "row-02": "22.2% and 3.3%",
    "lead-case03": "53.0% and 6.7% of 999 draws",
    "row-03": "53.0% and 6.7%",
}
OC_HEADER = "series,cell,L,k,w,outcome,estimator,method,B,rejection"
OC_ROWS = (
    "opsd_2019,aa,24,0,0,unadjusted,E-A,iid_welch,999,0.5295",
    "opsd_2019,aa,12,0,0,unadjusted,E-A,iid_welch,999,0.1111",
    "opsd_2019,aa,24,0,0,unadjusted,E-B,jackknife,999,0.0666",
)


def write_root(root: Path, drop: str | None = None, alts: dict[str, str] = ALTS) -> None:
    (root / "results" / "case02").mkdir(parents=True)
    (root / "results" / "case03").mkdir(parents=True)
    (root / "results" / "case02" / "aa_splits_small.json").write_text(
        '{"aa_splits": {"naive_reject_rate": 0.2222, "delta_method_reject_rate": 0.0333,'
        ' "splits": 1234}}',
        encoding="utf-8",
    )
    (root / "results" / "case03" / "oc_aa.csv").write_text(
        "\n".join((OC_HEADER, *OC_ROWS)) + "\n", encoding="utf-8"
    )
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
    text += "The routing check (chi-square 0.40) and the scan-level check (chi-square 80.00).\n"
    for name, alt in alts.items():
        if not name.startswith("head-"):
            text += f'<img src=".github/readme/light/{name}.svg" width="100%" alt="{alt}">\n'
    (root / "README.md").write_text(text, encoding="utf-8")
    for number, folder in mod.CASE_FOLDERS.items():
        path = root / "case_studies" / folder
        path.mkdir(parents=True)
        alt = alts.get(f"head-{number}", "a card")
        (path / "README.md").write_text(
            f'<img src="../../.github/readme/light/head-{number}.svg" alt="{alt}">\n\n'
            "We will do it now.\n\n> [!IMPORTANT]\n> **Stop.** Then repair.\n",
            encoding="utf-8",
        )
    lines = (
        "SRM check at assignment level: chi2=0.40\n",
        "SRM check at scan level: chi2=80.00\n",
    )
    notebook = {"cells": [{"cell_type": "code", "outputs": [{"text": list(lines)}]}]}
    (root / mod.NOTEBOOK_PATH).write_text(json.dumps(notebook), encoding="utf-8")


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


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """One build of the whole synthetic card set, shared by the tests that only read it.

    Light theme only: both themes share one layout, and the two-build test draws both."""
    base = tmp_path_factory.mktemp("cards")
    write_root(base / "root")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(mod, "THEMES", ("light",))
        assert build(base / "root", base / "out") == []
    return base / "out"


def test_contrast_function():
    assert round(mod.contrast_ratio("#000000", "#ffffff"), 1) == 21.0
    assert mod.contrast_ratio("#123456", "#123456") == 1.0


def test_low_contrast_pair_is_refused(tmp_path):
    write_root(tmp_path / "root")
    tokens = copy.deepcopy(TOKENS)
    tokens["dark"]["ink"] = tokens["dark"]["tile"]
    with pytest.raises(mod.ContrastError):
        _only(tmp_path / "root", tmp_path / "out", {"row-01": CARDS["row-01"]}, tokens)
    assert mod.main(["--root", str(tmp_path / "nowhere")]) != 0


def test_built_cards_hold_no_text_or_url(built):
    files = sorted(built.rglob("*.svg"))
    assert len(files) == len(CARDS) + len(mod.NARROW)
    for path in files:
        svg = path.read_text(encoding="utf-8")
        for needle in ("<text", "<use", "<image", "<script", "<style", "filter"):
            assert needle not in svg, (path, needle)
        assert "http" not in re.sub(r'xmlns(:\w+)?="[^"]*"', "", svg)
        assert 'role="img"' in svg and "aria-label=" in svg


def test_two_builds_are_identical(tmp_path):
    write_root(tmp_path / "root")
    keep = ("hero", "lead-case01", "chain", "share", "head-03")
    skip = tuple(n for n in CARDS if n not in keep)
    build(tmp_path / "root", tmp_path / "a", skip=skip)
    build(tmp_path / "root", tmp_path / "b", skip=skip)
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


def test_no_card_draws_a_ground_rectangle(built):
    for theme in ("light",):
        for path in sorted((built / theme).glob("*.svg")):
            svg = path.read_text(encoding="utf-8")
            size = re.search(r'width="(\d+)" height="(\d+)"', svg)
            assert size is not None
            canvas = (0.0, 0.0, float(size.group(1)), float(size.group(2)))
            for box in _filled_boxes(svg):
                assert any(abs(a - b) > 0.2 for a, b in zip(box, canvas, strict=True)), path
            if not path.name.startswith(("chain", "roadmap")):  # boxes filled with ground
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


def test_case03_rate_is_read_by_key_and_a_second_row_is_refused(tmp_path):
    write_root(tmp_path / "root")
    printed, raw, _ = mod._new_value(tmp_path / "root", "c03_hour")
    assert (printed, raw) == ("53.0", "0.5295")
    with open(tmp_path / "root" / mod.CASE03_PATH, "a", encoding="utf-8") as handle:
        handle.write(OC_ROWS[0] + "\n")
    with pytest.raises(mod.SourceError):
        mod._new_value(tmp_path / "root", "c03_hour")


def test_alt_twin_check_fails_when_a_row_alt_lacks_the_value(tmp_path):
    write_root(tmp_path / "root", alts=ALTS | {"row-02": "3.3% only"})
    with pytest.raises(mod.TwinError, match="c02_naive"):
        build(tmp_path / "root", tmp_path / "out")


def test_each_pair_of_narrow_cards_shares_a_height_and_the_second_is_shorter():
    cards = mod.load_json(SCRIPT.parents[1] / ".github" / "readme" / "cards.json")
    values = {k: {"value": "10.0"} for k in mod.needed_keys(cards)}
    metrics = mod.Metrics(FONTS)
    names = ("hero", "lead-case01", "lead-case02", "lead-case03")
    heights = [mod.LAYOUTS[n](cards[n], values, metrics, TOKENS).height for n in names]
    hero, first, second, third = heights
    assert hero == first and second == third and second < first


def _real_cards() -> dict:
    return mod.load_json(SCRIPT.parents[1] / ".github" / "readme" / "cards.json")


def _only(root: Path, out: Path, cards: dict, tokens: dict = TOKENS) -> None:
    mod.build(
        root, out, fonts=FONTS, tokens=tokens, cards=cards, strict_fit=False, report=lambda *_: None
    )


def test_only_the_lead_card_moves_and_its_bars_are_to_scale(built, tmp_path):
    card = _real_cards()["lead-case01"]
    write_root(tmp_path / "root")
    _only(tmp_path / "root", tmp_path / "out", {"lead-case01": card})
    svg = (tmp_path / "out" / "light" / "lead-case01.svg").read_text(encoding="utf-8")
    assert svg.count("<animateTransform") == 2 and svg.count('fill="freeze"') == 2
    assert all(float(d) <= 1.5 for d in re.findall(r'dur="([\d.]+)s"', svg))
    widths = [float(w) for w in re.findall(r'<rect width="([\d.]+)"', svg)]
    for width, value in zip(widths, (23.5, 4.3), strict=True):
        assert abs(width - 446 * value / card["axis_max"]) <= 0.01
    for path in built.rglob("*.svg"):
        if path.name != "lead-case01.svg":
            assert "animate" not in path.read_text(encoding="utf-8"), path


def test_oc_alt_without_a_value_is_refused(tmp_path):
    write_root(tmp_path / "root", alts=ALTS | {"oc-01": OC_ALT.replace("93.5%", "")})
    with pytest.raises(mod.TwinError, match="cov_itt"):
        _only(tmp_path / "root", tmp_path / "out", {"oc-01": CARDS["oc-01"]})


def test_stamp_missing_from_the_verdict_block_is_refused(tmp_path):
    write_root(tmp_path / "root")
    readme = tmp_path / "root" / "case_studies" / mod.CASE_FOLDERS["01"] / "README.md"
    readme.write_text(readme.read_text(encoding="utf-8").replace("**Stop.**", ""), "utf-8")
    with pytest.raises(mod.TwinError, match="verdict block"):
        _only(tmp_path / "root", tmp_path / "out", {"case-01": CARDS["case-01"]})


def test_every_narrow_card_keeps_its_label_and_the_larger_floor(built):
    values = {k: {"value": "10.0"} for k in mod.needed_keys(CARDS)}
    metrics = mod.Metrics(FONTS)
    for name in mod.NARROW:
        card = mod.LAYOUTS[f"{name}-narrow"](CARDS[name], values, metrics, TOKENS)
        assert min(run.size for run in card.runs) >= mod.NARROW_MIN_PX, name
        labels = [
            re.search(r'aria-label="([^"]*)"', (built / "light" / f).read_text("utf-8")).group(1)
            for f in (f"{name}.svg", f"{name}-narrow.svg")
        ]
        assert labels[0] == labels[1], name


def test_a_low_contrast_mark_is_refused(tmp_path):
    write_root(tmp_path / "root")
    tokens = copy.deepcopy(TOKENS)
    tokens["light"]["coral_text"] = tokens["light"]["tile"]
    with pytest.raises(mod.ContrastError, match="non-text"):
        _only(tmp_path / "root", tmp_path / "out", {"row-01": CARDS["row-01"]}, tokens)


def test_header_card_takes_its_label_from_the_case_readme(built):
    svg = (built / "light" / "head-02.svg").read_text(encoding="utf-8")
    assert 'aria-label="the second case header"' in svg
