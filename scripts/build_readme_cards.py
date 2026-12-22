"""Build the SVG cards of the root and case READMEs, a dark and a light twin of each.

Inputs, all read under ``--root``: ``.github/readme/tokens.json`` (colours, font files, sizes),
``.github/readme/cards.json`` (every word drawn), ``README.md`` (the printed numbers the cards must
repeat, and the alt text of the root cards), the three case READMEs (header card alt text and
verdicts), ``results/case01/oc_scenarios.csv`` (the six rates and the replicate count), the Case 01
notebook outputs (the two chi-square values), ``results/case02/aa_splits_small.json`` and
``results/case03/oc_aa.csv``. Result numbers are never typed here: each is read from its source,
rounded to the precision the README prints, checked against the README text, and written to
``.github/readme/values.json`` before it is drawn.

Wide cards listed in ``NARROW`` also get a ``-narrow`` phone layout. Every text run is one path made
from a font file at build time, so an output holds no font and no text element. The build is
deterministic: two runs give identical bytes.
"""

from __future__ import annotations

import argparse
import csv
import html
import io
import json
import re
import sys
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from itertools import groupby
from pathlib import Path
from typing import Any
from xml.sax.saxutils import quoteattr

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import rcParams  # noqa: E402
from matplotlib.font_manager import FontProperties  # noqa: E402
from matplotlib.ft2font import FT2Font  # noqa: E402
from matplotlib.patches import Circle, PathPatch, Rectangle  # noqa: E402
from matplotlib.path import Path as Path_  # noqa: E402
from matplotlib.textpath import TextPath, TextToPath  # noqa: E402
from matplotlib.transforms import Affine2D  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
ASSETS = Path(".github/readme")
THEMES = ("dark", "light")
CARD_ORDER = (
    "banner",
    "hero",
    "lead-case01",
    "lead-case02",
    "lead-case03",
    "stats",
    "table-head",
    "row-01",
    "row-02",
    "row-03",
    "row-04",
    "chain",
    "case-01",
    "case-02",
    "case-03",
    "oc-01",
    "share",
    "roadmap",
    "head-01",
    "head-02",
    "head-03",
)
NARROW = tuple(n for n in CARD_ORDER if n != "hero" and not n.startswith("lead-"))
NARROW_MIN_PX = 22
MIN_MARK_CONTRAST = 3.0  # WCAG 2.2, 1.4.11
CASE_FOLDERS = {
    "01": "01_lost_logs_found_lift",
    "02": "02_metric_that_told_two_stories",
    "03": "03_when_time_becomes_the_unit",
}
CARD_580_H = 360  # hero and the Case 01 lead share one height
PAIR2_H = 280  # the second pair shares a shorter height
AXIS_X0, AXIS_X1 = 24.0, 380.0
FIT_TOLERANCE = 0.01  # px, float noise only
MAX_CARD_BYTES = 200_000
MAX_TOTAL_BYTES = 6_000_000

# Where each printed number lives: (file, (scenario, estimator), column) for the CSV rates, and
# (file, start of the output line, regular expression for the value) for the notebook values.
CSV_PATH = "results/case01/oc_scenarios.csv"
NOTEBOOK_PATH = "case_studies/01_lost_logs_found_lift/analysis.ipynb"
RATE_SOURCES: dict[str, tuple[str, tuple[str, str], str]] = {
    "fpr_dash": (CSV_PATH, ("B", "dashboard_day14"), "rejection_rate"),
    "fpr_itt": (CSV_PATH, ("B", "itt_routed"), "rejection_rate"),
    "cov_dash": (CSV_PATH, ("D", "dashboard_day14"), "coverage_vs_itt"),
    "cov_itt": (CSV_PATH, ("D", "itt_routed"), "coverage_vs_itt"),
    "ship_dash": (CSV_PATH, ("D", "dashboard_day14"), "rule_ship_rate"),
    "ship_itt": (CSV_PATH, ("D", "itt_routed"), "rule_ship_rate"),
}
CHI_SOURCES: dict[str, tuple[str, str, str]] = {
    "chi_route": (NOTEBOOK_PATH, "SRM check at assignment level", r"chi2=(\d+(?:\.\d+)?)"),
    "chi_scan": (NOTEBOOK_PATH, "SRM check at scan level", r"chi2=(\d+(?:\.\d+)?)"),
}
CHI_README = {
    "chi_route": r"routing[^()]*\(chi-square (\d+(?:\.\d+)?)\)",
    "chi_scan": r"scan-level[^()]*\(chi-square (\d+(?:\.\d+)?)\)",
}
CASE02_PATH = "results/case02/aa_splits_small.json"
CASE02_SOURCES = {
    "c02_naive": "naive_reject_rate",
    "c02_delta": "delta_method_reject_rate",
    "c02_splits": "splits",
}
CASE03_PATH = "results/case03/oc_aa.csv"
CASE03_ROW = {
    "series": "opsd_2019",
    "cell": "aa",
    "L": "24",
    "k": "0",
    "w": "0",
    "outcome": "unadjusted",
}
CASE03_SOURCES = {"c03_hour": ("E-A", "iid_welch"), "c03_jack": ("E-B", "jackknife")}
# The printed token each new key must show in the alt text of these cards.
ALT_TWINS = {
    "c02_naive": (("lead-case02", "row-02"), "{}%"),
    "c02_delta": (("lead-case02", "row-02"), "{}%"),
    "c02_splits": (("lead-case02",), "{} A/A splits"),
    "c03_hour": (("lead-case03", "row-03", "case-03"), "{}%"),
    "c03_jack": (("lead-case03", "row-03"), "{}%"),
    "c03_B": (("lead-case03",), "{} draws"),
}
# The same check for the Case 01 keys, which are read by their own sources.
EXTRA_ALT_TWINS = {
    "fpr_dash": (("lead-case01", "oc-01"), "{}%"),
    "fpr_itt": (("lead-case01", "oc-01"), "{}%"),
    "cov_dash": (("oc-01",), "{}%"),
    "cov_itt": (("oc-01",), "{}%"),
    "ship_dash": (("oc-01",), "{}%"),
    "ship_itt": (("oc-01",), "{}%"),
    "B": (("lead-case01", "case-01", "oc-01"), "{} runs"),
}
TABLE_HEADING = "Case 01 operating characteristics"
DESIGN_STRINGS = ("nominal 5%", "95% interval", "+1.0% floor")


class ContrastError(Exception):
    """A text and background pair is below the minimum contrast."""


class TwinError(Exception):
    """A number drawn does not match the README text it repeats."""


class SourceError(Exception):
    """A number cannot be read from its source by a stable key."""


class SizeError(Exception):
    """An output exceeds the size limits."""


# ----- numbers -----


def round_half_up(raw: str, decimals: int, scale: int = 0) -> str:
    """``raw`` times ``10**scale``, rounded half up to ``decimals``, as a string."""
    value = Decimal(raw).scaleb(scale)
    return str(value.quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP))


def round_percent(raw: str, decimals: int = 1) -> str:
    """A stored rate such as ``0.10650`` as a percentage string: ``10.7``."""
    return round_half_up(raw, decimals, 2)


def _read_csv_rows(path: Path) -> list[dict[str, str]]:
    with open(path, encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _rate_source(root: Path, key: str) -> tuple[str, str]:
    path, (scenario, estimator), column = RATE_SOURCES[key]
    try:
        rows = _read_csv_rows(root / path)
    except OSError as exc:
        raise SourceError(f"{key}: {path} cannot be read ({exc})") from exc
    hits = [r for r in rows if r.get("scenario") == scenario and r.get("estimator") == estimator]
    if len(hits) != 1 or column not in hits[0]:
        raise SourceError(f"{key}: {path} has {len(hits)} rows for {scenario}/{estimator}")
    return hits[0][column], path


def _replicate_count(root: Path) -> str:
    rows = _read_csv_rows(root / CSV_PATH)
    wanted = {RATE_SOURCES[k][1] for k in RATE_SOURCES}
    counts = {
        r["B"] for r in rows if (r.get("scenario"), r.get("estimator")) in wanted and r.get("B")
    }
    if len(counts) != 1:
        raise ValueError(f"the B column of the six rows holds {sorted(counts)}, not one value")
    return f"{int(next(iter(counts))):,}"


def _notebook_value(root: Path, key: str) -> tuple[str, str]:
    path, prefix, pattern = CHI_SOURCES[key]
    try:
        nb = json.loads((root / path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SourceError(f"{key}: {path} cannot be read ({exc})") from exc
    found = []
    for cell in nb.get("cells", []):
        if cell.get("cell_type") != "code":
            continue
        for out in cell.get("outputs", []):
            for line in "".join(out.get("text", [])).splitlines():
                if line.startswith(prefix):
                    match = re.search(pattern, line)
                    if match:
                        found.append(match.group(1))
    if len(found) != 1:
        raise SourceError(f"{key}: {len(found)} notebook lines start with {prefix!r}")
    return found[0], path


def _readme_table(readme: str) -> str:
    lines = readme.splitlines()
    # image alt text and links may name the table too; the heading line has neither
    start = next(
        (
            i
            for i, ln in enumerate(lines)
            if TABLE_HEADING in ln and 'alt="' not in ln and "href=" not in ln
        ),
        None,
    )
    if start is None:
        raise TwinError(f"README has no line containing {TABLE_HEADING!r}")
    table: list[str] = []
    for ln in lines[start + 1 :]:
        if ln.lstrip().startswith("|"):
            table.append(ln)
        elif table:
            break
    return "\n".join(table)


def _readme_chi_line(readme: str) -> tuple[int, str]:
    for i, ln in enumerate(readme.splitlines(), 1):
        if "<" in ln:
            continue  # HTML lines (image alt text) only repeat the values
        if "chi-square" in ln and "routing" in ln and "scan-level" in ln:
            return i, ln
    raise TwinError("README has no line that gives both chi-square values")


def needed_keys(cards: dict[str, Any]) -> set[str]:
    """Value keys that the cards draw: ``{key}`` placeholders, lead-row and table-row keys."""
    keys = set(re.findall(r"\{(\w+)\}", json.dumps(cards, ensure_ascii=False)))
    for card in cards.values():
        for row in card.get("rows", []):
            keys.update({row["a"], row["b"]})
        keys.update(card[f] for f in ("naive", "valid") if card.get(f))
        keys.update(bar["key"] for bar in card.get("bars", []))
        keys.update(k for panel in card.get("panels", []) for k in panel["keys"])
    return keys


def readme_alts(readme: str) -> dict[str, str]:
    """Card name to the alt text of its light-theme img line, root or case README."""
    pattern = r'<img src="(?:\.\./\.\./)?\.github/readme/light/([\w-]+)\.svg"[^>]*? alt="([^"]*)"'
    return {name: html.unescape(alt) for name, alt in re.findall(pattern, readme)}


def case_readmes(root: Path) -> dict[str, str]:
    """Case number to the text of its README; a case without a README is left out."""
    paths = {n: root / "case_studies" / f / "README.md" for n, f in CASE_FOLDERS.items()}
    return {n: p.read_text(encoding="utf-8") for n, p in paths.items() if p.is_file()}


def _shows(token: str, text: str) -> bool:
    return re.search(rf"(?<![\d.,]){re.escape(token)}", text) is not None


def _letters(text: str) -> str:
    return re.sub(r"[^a-z]", "", text.lower())


def stamp_twins(cards: dict[str, Any], readmes: dict[str, str]) -> None:
    """Each verdict stamp repeats its case README, and the stamp word its verdict block."""
    for name, card in cards.items():
        if "stamp" not in card:
            continue
        readme = readmes.get(name[-2:], "")
        lines = readme.splitlines()
        prose = _letters("\n".join(ln for ln in lines if "<" not in ln))
        block: list[str] = []
        for ln in lines:
            if ln.startswith("> [!IMPORTANT]") or (block and ln.startswith(">")):
                block.append(ln)
            elif block:
                break
        if _letters(" ".join(card["stamp_lines"])) not in prose:
            raise TwinError(f"{name}: the stamp lines are not in the case README")
        if _letters(card["stamp"]) not in _letters("\n".join(block)):
            raise TwinError(f"{name}: {card['stamp']!r} is not in the case README verdict block")


def _case02_source(root: Path, key: str) -> str:
    try:
        data = json.loads((root / CASE02_PATH).read_text(encoding="utf-8"), parse_float=str)
        return str(data["aa_splits"][CASE02_SOURCES[key]])
    except (OSError, ValueError, KeyError) as exc:
        raise SourceError(f"{key}: {CASE02_PATH} cannot be read ({exc!r})") from exc


def _case03_row(root: Path, key: str) -> dict[str, str]:
    estimator, method = CASE03_SOURCES[key]
    wanted = {**CASE03_ROW, "estimator": estimator, "method": method}
    try:
        rows = _read_csv_rows(root / CASE03_PATH)
    except OSError as exc:
        raise SourceError(f"{key}: {CASE03_PATH} cannot be read ({exc})") from exc
    hits = [r for r in rows if all(r.get(k) == val for k, val in wanted.items())]
    if len(hits) != 1:
        raise SourceError(f"{key}: {CASE03_PATH} has {len(hits)} rows for {estimator}/{method}")
    return hits[0]


def _new_value(root: Path, key: str) -> tuple[str, str, str]:
    """Printed value, raw string and source path of a Case 02 or Case 03 key."""
    if key in CASE02_SOURCES:
        raw = _case02_source(root, key)
        text = f"{int(raw):,}" if key == "c02_splits" else round_percent(raw)
        return text, raw, CASE02_PATH
    if key == "c03_B":
        counts = {_case03_row(root, k).get("B", "") for k in CASE03_SOURCES}
        if len(counts) != 1 or not next(iter(counts)).isdigit():
            raise SourceError(f"{key}: the B column of the two rows holds {sorted(counts)}")
        raw = next(iter(counts))
        return f"{int(raw):,}", raw, CASE03_PATH
    raw = _case03_row(root, key).get("rejection", "")
    if not raw:
        raise SourceError(f"{key}: {CASE03_PATH} has no rejection value")
    return round_percent(raw), raw, CASE03_PATH


def compute_values(root: Path, cards: dict[str, Any]) -> tuple[dict[str, dict], dict[str, str]]:
    """The printed values the cards need, and the reason for each key that is deferred."""
    readme = (root / "README.md").read_text(encoding="utf-8")
    table = _readme_table(readme) if any(k in RATE_SOURCES for k in needed_keys(cards)) else ""
    alts = readme_alts(readme)
    values: dict[str, dict] = {}
    deferred: dict[str, str] = {}
    for key in sorted(needed_keys(cards)):
        try:
            if key in RATE_SOURCES:
                raw, path = _rate_source(root, key)
                text = round_percent(raw)
                if not re.search(rf"(?<![\d.]){re.escape(text)}%", table):
                    raise TwinError(f"{key}: {text}% is not in the README table")
                values[key] = {
                    "value": text,
                    "raw": raw,
                    "source": path,
                    "readme_token": f"{text}%",
                }
            elif key in CHI_SOURCES:
                raw, path = _notebook_value(root, key)
                number, line = _readme_chi_line(readme)
                found = re.search(CHI_README[key], line)
                if not found:
                    raise TwinError(f"{key}: README line {number} does not attribute the value")
                decimals = len(found.group(1).partition(".")[2])
                text = round_half_up(raw, decimals)
                if not re.search(rf"(?<![\d.]){re.escape(text)}(?!\d)", line):
                    raise TwinError(f"{key}: {text} is not in README line {number}")
                values[key] = {"value": text, "raw": raw, "source": path, "readme_token": text}
            elif key in ALT_TWINS:
                printed, raw, path = _new_value(root, key)
                names, shape = ALT_TWINS[key]
                token = shape.format(printed)
                for name in names:
                    if not _shows(token, alts.get(name, "")):
                        raise TwinError(f"{key}: {token!r} is not in the {name} alt text")
                values[key] = {
                    "value": printed,
                    "raw": raw,
                    "source": path,
                    "readme_token": token,
                }
            elif key == "B":
                values[key] = {
                    "value": _replicate_count(root),
                    "raw": _replicate_count(root).replace(",", ""),
                    "source": CSV_PATH,
                    "readme_token": "",
                }
            else:
                raise SourceError(f"{key}: no source is defined")
        except SourceError as exc:
            deferred[key] = str(exc)
    for key, (names, shape) in EXTRA_ALT_TWINS.items():
        if key not in values:
            continue
        token = shape.format(values[key]["value"])
        for name in names:
            if not _shows(token, alts.get(name, "")):
                raise TwinError(f"{key}: {token!r} is not in the {name} alt text")
    return values, deferred


# ----- colour -----


def _linear(channel: int) -> float:
    c = channel / 255
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def luminance(colour: str) -> float:
    r, g, b = (int(colour[i : i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * _linear(r) + 0.7152 * _linear(g) + 0.0722 * _linear(b)


def contrast_ratio(a: str, b: str) -> float:
    """WCAG 2.1 contrast ratio of two ``#rrggbb`` colours."""
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


# ----- text -----


class Metrics:
    """Advance widths, ink extents and glyph coverage of the four font roles."""

    def __init__(self, paths: dict[str, str]) -> None:
        self.paths = paths
        self._t2p = TextToPath()
        self._props: dict[tuple[str, float], FontProperties] = {}
        self._adv: dict[tuple[str, float, str], float] = {}
        self._charmaps: dict[str, dict[int, int]] = {}

    def prop(self, role: str, size: float) -> FontProperties:
        key = (role, size)
        if key not in self._props:
            self._props[key] = FontProperties(fname=self.paths[role], size=size)
        return self._props[key]

    def _width(self, role: str, size: float, text: str) -> float:
        return self._t2p.get_text_width_height_descent(text, self.prop(role, size), False)[0]

    def advance(self, role: str, size: float, text: str) -> float:
        """Advance width, trailing spaces included."""
        key = (role, size, text)
        if key not in self._adv:
            if text == "":
                self._adv[key] = 0.0
            else:
                self._adv[key] = self._width(role, size, text + "|") - self._width(role, size, "|")
        return self._adv[key]

    def path(self, role: str, size: float, text: str) -> TextPath:
        return TextPath((0, 0), text, size=size, prop=self.prop(role, size))

    def cap_height(self, role: str, size: float) -> float:
        return float(self.path(role, size, "H").get_extents().y1)

    def missing(self, role: str, text: str) -> list[str]:
        if role not in self._charmaps:
            self._charmaps[role] = FT2Font(self.paths[role]).get_charmap()
        return sorted({ch for ch in text if ord(ch) not in self._charmaps[role]})

    def wrap(self, role: str, size: float, text: str, width: float) -> list[str]:
        """Greedy wrap on spaces."""
        lines: list[str] = []
        current = ""
        for word in text.split(" "):
            trial = word if not current else f"{current} {word}"
            if current and self.advance(role, size, trial) > width:
                lines.append(current)
                current = word
            else:
                current = trial
        lines.append(current)
        return lines


@dataclass
class Run:
    text: str
    role: str
    size: float
    x: float
    y: float  # baseline
    colour: str  # token name
    background: str  # token name behind it


@dataclass
class Card:
    name: str
    width: int
    height: int
    box: tuple[float, float, float, float]
    label: str
    shapes: list[tuple] = field(default_factory=list)
    runs: list[Run] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    marks: list[tuple[str, str]] = field(default_factory=list)  # colour, background tokens
    bars: list[tuple[float, float, str]] = field(default_factory=list)  # top, width, colour


# ----- card layouts (colour names are tokens; both themes share one layout) -----


def _fill(text: str, values: dict[str, dict]) -> str:
    return text.format_map({k: v["value"] for k, v in values.items()})


def _text(
    card: Card,
    text: str,
    role: str,
    size: float,
    x: float,
    y: float,
    colour: str,
    background: str = "tile",
) -> Run:
    card.runs.append(Run(text, role, size, x, y, colour, background))
    return card.runs[-1]


def _centred(
    card: Card, m: Metrics, text: str, role: str, size: float, cx: float, y: float, colour: str
) -> Run:
    return _text(card, text, role, size, cx - m.advance(role, size, text) / 2, y, colour)


def _paragraph(
    card: Card,
    m: Metrics,
    text: str,
    role: str,
    size: float,
    x: float,
    y: float,
    colour: str,
    *,
    width: float,
    step: float,
    background: str = "tile",
) -> float:
    """Draw ``text`` wrapped at ``width``; return the last baseline."""
    lines = m.wrap(role, size, text, width)
    for i, line in enumerate(lines):
        _inset(m, _text(card, line, role, size, x, y + i * step, colour, background), x)
    return y + (len(lines) - 1) * step


def _tile(
    card: Card, tk: dict, x: float, y: float, w: float, h: float, *, edge: str = "line", dash=None
) -> None:
    card.shapes.append(("rect", x, y, w, h, "tile", edge, tk["border_px"], dash, None))


def _block(
    card: Card, x: float, y: float, w: float, h: float, colour: str, gid: str | None = None
) -> None:
    card.shapes.append(("rect", x, y, w, h, colour, None, 0, None, gid))


def _frame(card: Card, x: float, y: float, w: float, h: float, fill, edge: str, lw: float) -> None:
    card.shapes.append(("rect", x, y, w, h, fill, edge, lw, None, None))


def _mark(card: Card, colour: str, background: str = "tile") -> str:
    """Record a mark that carries meaning, for the non-text contrast check."""
    card.marks.append((colour, background))
    return colour


def _top_rule(card: Card, tk: dict, x: float, w: float, colour: str, gid=None) -> None:
    bw = tk["border_px"]
    _block(card, x + bw, bw, w - 2 * bw, tk["rule_px"], colour, gid)


def _side_bar(card: Card, tk: dict, y: float, height: float, colour: str) -> None:
    bw = tk["border_px"]
    _block(card, bw, y + bw, tk["rule_px"], height - 2 * bw, _mark(card, colour))


def _dashed(card: Card, x: float, top: float, bottom: float) -> None:
    colour = _mark(card, "muted")
    y = top
    while y < bottom:
        _block(card, x - 0.75, y, 1.5, min(4, bottom - y), colour)
        y += 8


def _line_of(card: Card, m: Metrics, x: float, y: float, background: str, pieces: list) -> None:
    """Draw ``(text, role, size, colour)`` pieces one after another on one baseline."""
    for text, role, size, colour in pieces:
        _text(card, text, role, size, x, y, colour, background)
        x += m.advance(role, size, text)


def _inset(m: Metrics, run: Run, left: float) -> None:
    """Move a run right by any negative side bearing, so its ink starts inside ``left``."""
    box = run_box(m, run)
    if box and box[0] < left:
        run.x += left - box[0]


def _within(card: Card, m: Metrics, run: Run, left: float, right: float) -> None:
    box = run_box(m, run)
    if box and (box[0] < left - FIT_TOLERANCE or box[2] > right + FIT_TOLERANCE):
        card.problems.append(f"{card.name}: {run.text!r} leaves x {left:g} to {right:g}")


def layout_banner(c: dict, v: dict, m: Metrics, tk: dict) -> Card:
    card = Card("banner", 1200, 64, (0, 0, 1200, 64), "")
    _block(card, 0, 10, m.advance("mono", 28, c["left"]) + 28, 44, "butter")
    left_y = 32 + m.cap_height("mono", 28) / 2
    _text(card, c["left"], "mono", 28, 14, left_y, "on_accent", "butter")
    x = 1196 - m.advance("sans", 20, c["right"])
    right_y = 32 + m.cap_height("sans", 20) / 2
    _text(card, c["right"], "sans", 20, x, right_y, "muted", "ground")
    _block(card, 0, 64 - tk["border_px"], 1200, tk["border_px"], "ink")
    return card


def layout_banner_narrow(c: dict, v: dict, m: Metrics, tk: dict) -> Card:
    bw = tk["border_px"]
    lines = len(m.wrap("sans", 22, c["right"], 592))
    height = 104 + 30 * (lines - 1)
    card = Card("banner-narrow", 640, height, (0, 0, 640, height), "")
    _block(card, 0, 8, m.advance("mono", 30, c["left"]) + 28, 48, "butter")
    left_y = 32 + m.cap_height("mono", 30) / 2
    _text(card, c["left"], "mono", 30, 14, left_y, "on_accent", "butter")
    _paragraph(
        card, m, c["right"], "sans", 22, 14, 86, "muted", width=592, step=30, background="ground"
    )
    _block(card, 0, height - bw, 640, bw, "ink")
    return card


def layout_hero(c: dict, v: dict, m: Metrics, tk: dict) -> Card:
    bw = tk["border_px"]
    card = Card("hero", 580, CARD_580_H, (24, bw, 556, CARD_580_H - bw), "")
    _tile(card, tk, 0, 0, 580, CARD_580_H, edge="ink")
    cap = m.cap_height("mono", 17)
    _block(card, 24, 24, m.advance("mono", 17, c["chip"]) + 20, cap + 14, "butter")
    _text(card, c["chip"], "mono", 17, 34, 31 + cap, "on_accent", "butter")

    headline = "".join(c["headline"])
    colours = [
        "butter_text" if i == c["accent"] else "ink"
        for i, segment in enumerate(c["headline"])
        for _ in segment
    ]
    offset, y = 0, 112.0
    for i, line in enumerate(m.wrap("serif_bold", 30, headline, 532)):
        y = 112 + i * 30 * tk["leading"]
        pieces = [
            ("".join(ch for ch, _ in group), "serif_bold", 30, colour)
            for colour, group in groupby(
                zip(line, colours[offset : offset + len(line)], strict=True), key=lambda p: p[1]
            )
        ]
        _line_of(card, m, 24, y, "tile", pieces)
        offset += len(line) + 1

    _paragraph(card, m, c["dek"], "sans", 18, 24, y + 34, "body", width=532, step=18 * 1.4)
    dek_box = run_box(m, card.runs[-1])

    cap = m.cap_height("sans_semibold", 18)
    top = 336 - (cap + 18)
    width = m.advance("sans_semibold", 18, c["button"]) + 28
    _block(card, 24, top, width, cap + 18, "butter")
    _text(card, c["button"], "sans_semibold", 18, 38, 327, "on_accent", "butter")
    if dek_box and dek_box[3] > top - 16 + FIT_TOLERANCE:
        card.problems.append(f"hero: the dek ends {top - dek_box[3]:.1f} px above the button")
    return card


def layout_lead_bars(c: dict, v: dict, m: Metrics, tk: dict) -> Card:
    bw, accent, height = tk["border_px"], c["accent"], CARD_580_H
    card = Card("lead-case01", 580, height, (24, bw, 556, height - bw), "")
    _tile(card, tk, 0, 0, 580, height)
    _top_rule(card, tk, 0, 580, accent, "tile-rule")
    _text(card, c["kicker"], "sans_semibold", 17, 24, 40, f"{accent}_text")
    _inset(m, _text(card, _fill(c["headline"], v), "serif_bold", 28, 24, 80, "ink"), 24)
    _text(card, c["sub"], "sans", 17, 24, 110, "body")

    def scaled(value: float) -> float:
        return (470 - 24) * value / c["axis_max"]

    nominal_x = 24 + scaled(c["nominal"])
    _dashed(card, nominal_x, 160, 300)
    for bar, baseline in zip(c["bars"], (152, 224), strict=True):
        _text(card, bar["label"], "sans_semibold", 17, 24, baseline, "body")
        value = v[bar["key"]]["value"]
        top, width = baseline + 12, scaled(float(value))
        card.bars.append((top, width, _mark(card, f"{bar['mark']}_text")))
        _text(card, f"{value}%", "serif_bold", 22, 24 + width + 10, top + 21, "ink")
    _text(card, c["nominal_label"], "sans", 17, nominal_x + 6, 318, "muted")
    _text(card, _fill(c["source"], v), "sans", 17, 24, height - 18, "muted")
    return card


def _axis_x(value: float) -> float:
    return AXIS_X0 + (AXIS_X1 - AXIS_X0) * value / 100.0


def layout_lead(name: str):
    def build(c: dict, v: dict, m: Metrics, tk: dict) -> Card:
        bw, accent, height = tk["border_px"], c["accent"], PAIR2_H
        card = Card(name, 580, height, (24, bw, 556, height - bw), "")
        _tile(card, tk, 0, 0, 580, height)
        _top_rule(card, tk, 0, 580, accent)
        _text(card, c["kicker"], "mono", 17, 24, 40, f"{accent}_text")
        head_y = _paragraph(
            card,
            m,
            _fill(c["headline"], v),
            "serif_bold",
            22,
            24,
            74,
            "ink",
            width=532,
            step=22 * tk["leading"],
        )

        label_y, ends = head_y + 38, 0.0
        for row in c["rows"]:
            label = _fill(row["label"], v)
            if len(m.wrap("sans", 17, label, 532)) > 1:
                card.problems.append(f"{name}: row label {label!r} wraps at 532 px")
            _text(card, label, "sans", 17, 24, label_y, "body")
            cy = label_y + 22
            card.shapes.append(("line", AXIS_X0, cy, AXIS_X1, cy, "muted", bw))
            a, b = v[row["a"]]["value"], v[row["b"]]["value"]
            for value, fill in ((a, "coral_text"), (b, "teal_text")):
                _mark(card, fill)
                card.shapes.append(("circle", _axis_x(float(value)), cy, 6, fill, "tile", bw))
            if row["nominal"] is not None:
                nx = _axis_x(row["nominal"])
                card.shapes.append(("line", nx, cy - 9, nx, cy + 9, _mark(card, "muted"), bw))
            value_run = _text(card, f"{a}% vs {b}%", "mono", 17, 396, cy + 6, "ink")
            box = run_box(m, value_run)
            ends = max(cy + 6 + bw / 2, box[3] if box else 0.0)
            label_y = cy + 34

        items = [
            ("coral_text", c["legend_a"]),
            ("teal_text", c["legend_b"]),
            (None, c["legend_tick"]),
        ]
        widths = [(10 if fill else bw) + 7 + m.advance("sans", 17, t) for fill, t in items]
        wraps = 24 + sum(widths) + 22 * (len(items) - 1) > 556
        x, y = 24.0, height - (76 if wraps else 52)
        legend_top = height
        for i, ((fill, text), width) in enumerate(zip(items, widths, strict=True)):
            if wraps and i == len(items) - 1:
                x, y = 24.0, height - 52
            if fill:
                card.shapes.append(("circle", x + 5, y - 5, 5, _mark(card, fill), "tile", bw))
            else:
                card.shapes.append(("line", x + bw / 2, y - 10, x + bw / 2, y, "muted", bw))
            run = _text(card, text, "sans", 17, x + (10 if fill else bw) + 7, y, "body")
            box = run_box(m, run)
            legend_top = min(legend_top, box[1] if box else height)
            x += width + 22
        if ends > legend_top - 14 + FIT_TOLERANCE:
            card.problems.append(f"{name}: last row ends {legend_top - ends:.1f} px above legend")
        _text(card, _fill(c["source"], v), "mono", 17, 24, height - 26, "muted")
        return card

    return build


def _stat(card: Card, m: Metrics, t: dict, v: dict, x: float, y: float, width: float, s: dict):
    """One stat tile: kicker, big value with its source mark, small print."""
    for key, role in (("kicker", s["kicker_role"]), ("big", "serif_bold")):
        size, baseline = s[key]
        run = _text(
            card, _fill(t[key], v), role, size, x + 18, y + baseline, "on_accent", t["fill"]
        )
        _inset(m, run, x + 18)
        _within(card, m, run, x + 18, x + width - 18)
    mark_x = run.x + m.advance(run.role, run.size, run.text) + 4
    mark = _text(
        card, t["mark"], "mono", s["mark"], mark_x, run.y - s["raise"], "on_accent", t["fill"]
    )
    _within(card, m, mark, x + 18, x + width - 18)
    size, baseline = s["small"]
    start = len(card.runs)
    _paragraph(
        card,
        m,
        _fill(t["small"], v),
        "sans",
        size,
        x + 18,
        y + baseline,
        "on_accent",
        width=width - 36,
        step=28,
        background=t["fill"],
    )
    for run in card.runs[start:]:
        _within(card, m, run, x + 18, x + width - 18)


def layout_stats(c: dict, v: dict, m: Metrics, tk: dict) -> Card:
    bw = tk["border_px"]
    card = Card("stats", 1200, 110, (18, bw, 1182, 110 - bw), "")
    width = (1200 - 3 * 12) / 4
    spec = {"kicker_role": "mono", "kicker": (17, 30), "big": (34, 72), "small": (17, 98)}
    spec |= {"mark": 17, "raise": 16}
    for i, t in enumerate(c["tiles"]):
        x = i * (width + 12)
        _block(card, x, 0, width, 110, t["fill"])
        _stat(card, m, t, v, x, 0, width, spec)
    return card


def layout_stats_narrow(c: dict, v: dict, m: Metrics, tk: dict) -> Card:
    bw = tk["border_px"]
    card = Card("stats-narrow", 640, 272, (18, bw, 622, 272 - bw), "")
    spec = {"kicker_role": "sans_semibold", "kicker": (22, 34), "big": (40, 82), "small": (22, 116)}
    spec |= {"mark": 22, "raise": 18}
    for i, t in enumerate(c["tiles"]):
        x, y = (i % 2) * 326, (i // 2) * 142
        _block(card, x, y, 314, 130, t["fill"])
        _stat(card, m, t, v, x, y, 314, spec)
    return card


def layout_table_head(c: dict, v: dict, m: Metrics, tk: dict) -> Card:
    bw = tk["border_px"]
    card = Card("table-head", 1200, 44, (0, 0, 1200, 44), "")
    _block(card, 0, 0, 1200, tk["rule_px"], "butter")
    for text, x in zip(c["cols"], (28, 520, 900), strict=True):
        _text(card, text, "mono", 17, x, 30, "muted", "ground")
    _block(card, 0, 44 - bw, 1200, bw, "line")
    return card


def layout_table_head_narrow(c: dict, v: dict, m: Metrics, tk: dict) -> Card:
    bw = tk["border_px"]
    card = Card("table-head-narrow", 640, 56, (0, 0, 640, 56), "")
    _block(card, 0, 0, 640, tk["rule_px"], "butter")
    _text(card, ", ".join(c["cols"]), "mono", 22, 24, 38, "muted", "ground")
    _block(card, 0, 56 - bw, 640, bw, "line")
    return card


def _row_values(c: dict, v: dict, size: float) -> list:
    if c["status"] == "planned":
        return [(c["note"], "mono", size, f"{c['accent']}_text")]
    return [
        (f"{v[c['naive']]['value']}%", "mono", size, "coral_text"),
        (" → ", "mono", size, "muted"),
        (f"{v[c['valid']]['value']}%", "mono", size, "teal_text"),
        (f" {c['note']}", "sans", size, "muted"),
    ]


def layout_row(name: str):
    def build(c: dict, v: dict, m: Metrics, tk: dict) -> Card:
        bw, accent, planned = tk["border_px"], c["accent"], c["status"] == "planned"
        card = Card(name, 1200, 64, (24, bw, 1176, 64 - bw), "")
        _tile(card, tk, 0, 0, 1200, 64, dash=(6, 5) if planned else None)
        _side_bar(card, tk, 0, 64, f"{accent}_text")
        _text(card, c["num"], "mono", 17, 24, 39, f"{accent}_text")
        title = _text(card, c["title"], "serif_bold", 19, 62, 39, "muted" if planned else "ink")
        _inset(m, title, 62)
        _within(card, m, title, 62, 500)
        if c["breaks"]:
            _within(card, m, _text(card, c["breaks"], "sans", 17, 520, 39, "body"), 520, 880)
        start = len(card.runs)
        _line_of(card, m, 900, 39, "tile", _row_values(c, v, 17))
        for run in card.runs[start:]:
            _within(card, m, run, 899, 1176)
        return card

    return build


def layout_row_narrow(name: str):
    def build(c: dict, v: dict, m: Metrics, tk: dict) -> Card:
        bw, accent, planned = tk["border_px"], c["accent"], c["status"] == "planned"
        height = 124 if c["breaks"] else 90
        card = Card(f"{name}-narrow", 640, height, (24, bw, 616, height - bw), "")
        _tile(card, tk, 0, 0, 640, height, dash=(6, 5) if planned else None)
        _side_bar(card, tk, 0, height, f"{accent}_text")
        _text(card, c["num"], "mono", 22, 24, 38, f"{accent}_text")
        title = _text(card, c["title"], "serif_bold", 24, 66, 38, "muted" if planned else "ink")
        _inset(m, title, 66)
        if c["breaks"]:
            _text(card, c["breaks"], "sans", 22, 24, 72, "body")
        _line_of(card, m, 24, height - 20, "tile", _row_values(c, v, 22))
        return card

    return build


def layout_chain(c: dict, v: dict, m: Metrics, tk: dict) -> Card:
    bw = tk["border_px"]
    wrapped = [m.wrap("sans_semibold", 17, s["text"], 300) for s in c["steps"]]
    extra = 22 * (max(len(w) for w in wrapped) - 1)
    box_h = 72 + extra
    height = 52 + box_h + 20
    card = Card("chain", 1200, height, (24, bw, 1176, height - bw), "")
    _tile(card, tk, 0, 0, 1200, height)
    _top_rule(card, tk, 0, 1200, "butter")
    _text(card, c["label"], "sans", 17, 24, 36, "muted")
    for i, (step, lines) in enumerate(zip(c["steps"], wrapped, strict=True)):
        x, colour = 24 + 392 * i, f"{step['accent']}_text"
        _mark(card, colour, "tile")
        _frame(card, x, 52, 368, box_h, "ground", _mark(card, colour, "ground"), 1.5)
        _text(card, step["q"], "mono", 17, x + 16, 80, colour, "ground")
        for j, line in enumerate(lines):
            run = _text(card, line, "sans_semibold", 17, x + 52, 80 + 22 * j, "ink", "ground")
            _within(card, m, run, x + 52, x + 352)
        case = _text(card, step["case"], "sans", 17, x + 52, 106 + extra, "muted", "ground")
        _within(card, m, case, x + 52, x + 352)
        if i < 2:
            y, start, end = 52 + box_h / 2, x + 374, x + 386
            card.shapes.append(("stroke", [(start, y), (end, y)], "muted", 1.5))
            head = [(end - 6, y - 5.3), (end, y), (end - 6, y + 5.3)]
            card.shapes.append(("stroke", head, "muted", 1.5))
    return card


def layout_chain_narrow(c: dict, v: dict, m: Metrics, tk: dict) -> Card:
    bw = tk["border_px"]
    wrapped = [m.wrap("sans_semibold", 22, s["text"], 510) for s in c["steps"]]
    extra = 30 * (max(len(w) for w in wrapped) - 1)
    box_h = 88 + extra
    height = 58 + 3 * box_h + 2 * 20 + 20
    card = Card("chain-narrow", 640, height, (24, bw, 616, height - bw), "")
    _tile(card, tk, 0, 0, 640, height)
    _top_rule(card, tk, 0, 640, "butter")
    _text(card, c["label"], "sans", 22, 24, 40, "muted")
    for i, (step, lines) in enumerate(zip(c["steps"], wrapped, strict=True)):
        top, colour = 58 + i * (box_h + 20), f"{step['accent']}_text"
        _mark(card, colour, "tile")
        _frame(card, 24, top, 592, box_h, "ground", _mark(card, colour, "ground"), 1.5)
        _text(card, step["q"], "mono", 22, 40, top + 36, colour, "ground")
        for j, line in enumerate(lines):
            _text(card, line, "sans_semibold", 22, 90, top + 36 + 30 * j, "ink", "ground")
        _text(card, step["case"], "sans", 22, 90, top + 68 + extra, "muted", "ground")
        if i < 2:
            card.shapes.append(
                ("stroke", [(320, top + box_h + 4), (320, top + box_h + 16)], "muted", 1.5)
            )
    return card


def _stamp(card: Card, m: Metrics, c: dict, x: float, top: float, width: float, s: dict) -> None:
    """The verdict box: a square border, the stamp and its lines, all centred."""
    colour = f"{c['accent']}_text"
    height = _stamp_height(c, s)
    _frame(card, x, top, width, height, None, _mark(card, colour), 2.5)
    start = len(card.runs)
    cx = x + width / 2
    _centred(card, m, c["stamp"], "serif_bold", s["big"], cx, top + s["first"], colour)
    for i, line in enumerate(c["stamp_lines"]):
        _centred(card, m, line, "sans", s["small"], cx, top + s["second"] + i * s["step"], "body")
    for run in card.runs[start:]:
        _within(card, m, run, x + 2.5, x + width - 2.5)


def _stamp_height(c: dict, s: dict) -> float:
    return s["pad"] + s["step"] * len(c["stamp_lines"])


STAMP_WIDE = {"big": 24, "small": 17, "first": 34, "second": 58, "step": 22, "pad": 44}
STAMP_NARROW = {"big": 26, "small": 22, "first": 38, "second": 68, "step": 28, "pad": 52}


def layout_case(name: str):
    def build(c: dict, v: dict, m: Metrics, tk: dict) -> Card:
        bw, colour = tk["border_px"], f"{c['accent']}_text"
        column = (1200 - 64) / 3
        values = [m.wrap("sans", 18, _fill(t, v), column - 24) for _, t in c["cols"]]
        height = 198 + 21 * (max(len(x) for x in values) - 1)
        card = Card(name, 1200, height, (24, bw, 1176, height - bw), "")
        _tile(card, tk, 0, 0, 1200, height)
        _side_bar(card, tk, 0, height, colour)
        _text(card, c["kicker"], "sans_semibold", 17, 32, 40, colour)
        finding = _text(card, _fill(c["finding"], v), "serif_bold", 28, 32, 80, "ink")
        _inset(m, finding, 32)
        _within(card, m, finding, 32, 880)
        _stamp(card, m, c, 904, 16, 264, STAMP_WIDE)
        for i, ((label, _), lines) in enumerate(zip(c["cols"], values, strict=True)):
            x = 32 + i * column
            _block(card, x, 123.25, column - 24, 1.5, "line")
            _text(card, label, "sans_semibold", 17, x, 148, "muted")
            for j, line in enumerate(lines):
                run = _text(card, line, "sans", 18, x, 174 + 21 * j, colour if i == 2 else "body")
                _within(card, m, run, x, x + column - 24)
        return card

    return build


def layout_case_narrow(name: str):
    def build(c: dict, v: dict, m: Metrics, tk: dict) -> Card:
        bw, colour = tk["border_px"], f"{c['accent']}_text"
        card = Card(f"{name}-narrow", 640, 0, (24, bw, 616, 0), "")
        y = _paragraph(
            card, m, c["kicker"], "sans_semibold", 22, 24, 44, colour, width=592, step=30
        )
        finding = _fill(c["finding"], v)
        y = _paragraph(card, m, finding, "serif_bold", 32, 24, y + 50, "ink", width=592, step=38)
        _stamp(card, m, c, 24, y + 24, 320, STAMP_NARROW)
        y += 24 + _stamp_height(c, STAMP_NARROW) + 24
        for i, (label, text) in enumerate(c["cols"]):
            _block(card, 24, y, 592, 1.5, "line")
            _text(card, label, "sans_semibold", 22, 24, y + 32, "muted")
            last = _paragraph(
                card,
                m,
                _fill(text, v),
                "sans",
                24,
                24,
                y + 66,
                colour if i == 2 else "body",
                width=592,
                step=30,
            )
            y = last + 20
        card.height = int(y + 8)
        card.box = (24, bw, 616, card.height - bw)
        back = len(card.shapes)
        _tile(card, tk, 0, 0, 640, card.height)
        _side_bar(card, tk, 0, card.height, colour)
        card.shapes = card.shapes[back:] + card.shapes[:back]
        return card

    return build


def layout_oc(c: dict, v: dict, m: Metrics, tk: dict) -> Card:
    card = Card("oc-01", 1200, 236, (0, 0, 1200, 236), "")
    for p, panel in enumerate(c["panels"]):
        x = 408 * p
        _tile(card, tk, x, 0, 384, 190)
        _top_rule(card, tk, x, 384, "butter")
        start = len(card.runs)
        _paragraph(
            card, m, panel["title"], "sans_semibold", 17, x + 18, 36, "ink", width=348, step=22
        )
        for i, (label, key) in enumerate(zip(c["labels"], panel["keys"], strict=True)):
            y, value = 84 + 48 * i, v[key]["value"]
            _text(card, label, "sans", 17, x + 18, y, "body")
            width = float(value) / panel["axis_max"] * 140
            fill = _mark(card, f"{c['marks'][i]}_text")
            _block(card, x + 168, y - 15, width, 20, fill)
            _text(card, f"{value}%", "mono", 17, x + 316, y, "ink")
        if panel["nominal"] is not None:
            nx = x + 168 + panel["nominal"] / panel["axis_max"] * 140
            _dashed(card, nx, 60, 150)
            _centred(card, m, panel["nominal_label"], "sans", 17, nx, 172, "muted")
        for run in card.runs[start:]:
            _within(card, m, run, x + 18, x + 366)
    _inset(m, _text(card, _fill(c["source"], v), "sans", 17, 0, 222, "muted", "ground"), 0)
    return card


def layout_oc_narrow(c: dict, v: dict, m: Metrics, tk: dict) -> Card:
    bw = tk["border_px"]
    source = _fill(c["source"], v)
    height = 3 * 190 + 2 * 16 + 36 + 30 * (len(m.wrap("sans", 22, source, 592)) - 1) + 14
    card = Card("oc-01-narrow", 640, height, (18, 0, 622, height), "")
    for p, panel in enumerate(c["panels"]):
        top = 206 * p
        _tile(card, tk, 0, top, 640, 190)
        _block(card, bw, top + bw, 640 - 2 * bw, tk["rule_px"], "butter")
        _paragraph(
            card, m, panel["title"], "sans_semibold", 22, 18, top + 38, "ink", width=604, step=28
        )
        for i, (label, key) in enumerate(zip(c["labels"], panel["keys"], strict=True)):
            y, value = top + 84 + 44 * i, v[key]["value"]
            _text(card, label, "sans", 22, 18, y, "body")
            width = float(value) / panel["axis_max"] * 220
            fill = _mark(card, f"{c['marks'][i]}_text")
            _block(card, 238, y - 18, width, 22, fill)
            _text(card, f"{value}%", "mono", 22, 476, y, "ink")
        if panel["nominal"] is not None:
            nx = 238 + panel["nominal"] / panel["axis_max"] * 220
            _dashed(card, nx, top + 60, top + 146)
            _centred(card, m, panel["nominal_label"], "sans", 22, nx, top + 174, "muted")
    _paragraph(
        card, m, source, "sans", 22, 18, 638, "muted", width=592, step=30, background="ground"
    )
    return card


def _icon(card: Card, kind: str, x: float, y: float, colour: str) -> None:
    """A 40 by 40 icon with its top left corner at ``x, y``."""
    cx, cy = x + 20, y + 20
    _mark(card, colour)
    if kind == "population":
        card.shapes.append(("ring", cx, cy, 18, colour, 2))
        card.shapes.append(("circle", cx, cy, 7, colour, colour, 0))
    elif kind == "variance":
        card.shapes.append(("stroke", [(x + 2, cy), (x + 38, cy)], colour, 2))
        for end in (x + 2, x + 38):
            card.shapes.append(("stroke", [(end, cy - 6), (end, cy + 6)], colour, 2))
        card.shapes.append(("circle", cx, cy, 4, colour, colour, 0))
    elif kind == "unit":
        _frame(card, x + 1, y + 1, 38, 38, None, colour, 2)
        for dx in (6, 22):
            for dy in (6, 22):
                _block(card, x + dx, y + dy, 12, 12, colour)
    else:
        raise ValueError(f"unknown icon {kind!r}")


def layout_share(c: dict, v: dict, m: Metrics, tk: dict) -> Card:
    card = Card("share", 1200, 116, (0, 0, 1200, 116), "")
    for i, t in enumerate(c["tiles"]):
        x, colour = 404 * i, f"{t['accent']}_text"
        _tile(card, tk, x, 0, 392, 116)
        _top_rule(card, tk, x, 392, t["accent"])
        _icon(card, t["icon"], x + 24, 34, colour)
        start = len(card.runs)
        for j, line in enumerate(t["text"]):
            _text(card, line, "sans_semibold", 17, x + 84, 46 + 22 * j, "ink")
        _text(card, t["case"], "sans", 17, x + 84, 96, colour)
        for run in card.runs[start:]:
            _within(card, m, run, x + 16, x + 376)
    return card


def layout_share_narrow(c: dict, v: dict, m: Metrics, tk: dict) -> Card:
    height = 3 * 122 + 2 * 12
    card = Card("share-narrow", 640, height, (18, 0, 622, height), "")
    for i, t in enumerate(c["tiles"]):
        y, colour = 134 * i, f"{t['accent']}_text"
        _tile(card, tk, 0, y, 640, 122)
        _block(card, tk["border_px"], y + tk["border_px"], tk["rule_px"], 119, t["accent"])
        _icon(card, t["icon"], 24, y + 36, colour)
        for j, line in enumerate(t["text"]):
            _text(card, line, "sans_semibold", 22, 84, y + 36 + 30 * j, "ink")
        _text(card, t["case"], "sans", 22, 84, y + 102, colour)
    return card


def _chips(name: str, width: int, size: float, chip_h: float, baseline: float):
    def build(c: dict, v: dict, m: Metrics, tk: dict) -> Card:
        bw, right = tk["border_px"], width - 24
        card = Card(name, width, 0, (24, bw, right, 0), "")
        _text(card, c["label"], "sans", size, 24, 36 if size < 22 else 42, "muted")
        x, y = 24.0, 54.0 if size < 22 else 62.0
        for item in c["items"]:
            w = m.advance("sans", size, item) + 32
            if x > 24 and x + w > right:
                x, y = 24.0, y + chip_h + 10
            _frame(card, x, y, w, chip_h, "ground", "line", 1.5)
            run = _text(card, item, "sans", size, x + 16, y + baseline, "body", "ground")
            _within(card, m, run, x, right)
            x += w + 10
        card.height = int(y + chip_h + 20)
        card.box = (24, bw, right, card.height - bw)
        back = len(card.shapes)
        _tile(card, tk, 0, 0, width, card.height)
        _top_rule(card, tk, 0, width, "butter")
        card.shapes = card.shapes[back:] + card.shapes[:back]
        return card

    return build


def layout_head(name: str):
    def build(c: dict, v: dict, m: Metrics, tk: dict) -> Card:
        bw, colour = tk["border_px"], f"{c['accent']}_text"
        card = Card(name, 1200, 0, (24, bw, 1176, 0), "")
        _text(card, c["kicker"], "sans_semibold", 18, 32, 52, colour)
        title = _text(card, c["title"], "serif_bold", 40, 32, 104, "ink")
        _inset(m, title, 32)
        _within(card, m, title, 32, 880)
        last = _paragraph(card, m, c["question"], "sans", 20, 32, 142, "body", width=840, step=28)
        band = bw + 10
        stamp = _stamp_height(c, STAMP_WIDE)
        card.height = int(max(170, last + 28, band + stamp + 48))
        card.box = (24, bw, 1176, card.height - bw)
        _stamp(card, m, c, 904, (band + card.height - stamp) / 2, 264, STAMP_WIDE)
        back = len(card.shapes)
        _tile(card, tk, 0, 0, 1200, card.height)
        _block(card, bw, bw, 1200 - 2 * bw, 10, c["accent"])
        card.shapes = card.shapes[-2:] + card.shapes[:back]
        return card

    return build


def layout_head_narrow(name: str):
    def build(c: dict, v: dict, m: Metrics, tk: dict) -> Card:
        bw, colour = tk["border_px"], f"{c['accent']}_text"
        card = Card(f"{name}-narrow", 640, 0, (24, bw, 616, 0), "")
        _text(card, c["kicker"], "sans_semibold", 22, 24, 52, colour)
        y = _paragraph(card, m, c["title"], "serif_bold", 38, 24, 102, "ink", width=592, step=46)
        y = _paragraph(card, m, c["question"], "sans", 24, 24, y + 46, "body", width=592, step=32)
        _stamp(card, m, c, 24, y + 24, 320, STAMP_NARROW)
        card.height = int(y + 24 + _stamp_height(c, STAMP_NARROW) + 24)
        card.box = (24, bw, 616, card.height - bw)
        back = len(card.shapes)
        _tile(card, tk, 0, 0, 640, card.height)
        _block(card, bw, bw, 640 - 2 * bw, 10, c["accent"])
        card.shapes = card.shapes[back:] + card.shapes[:back]
        return card

    return build


CASES = ("01", "02", "03")
ROWS = ("01", "02", "03", "04")
LAYOUTS = {
    "banner": layout_banner,
    "hero": layout_hero,
    "lead-case01": layout_lead_bars,
    **{f"lead-case0{n}": layout_lead(f"lead-case0{n}") for n in (2, 3)},
    "stats": layout_stats,
    "table-head": layout_table_head,
    **{f"row-{n}": layout_row(f"row-{n}") for n in ROWS},
    "chain": layout_chain,
    **{f"case-{n}": layout_case(f"case-{n}") for n in CASES},
    "oc-01": layout_oc,
    "share": layout_share,
    "roadmap": _chips("roadmap", 1200, 17, 38, 25),
    **{f"head-{n}": layout_head(f"head-{n}") for n in CASES},
    "banner-narrow": layout_banner_narrow,
    "stats-narrow": layout_stats_narrow,
    "table-head-narrow": layout_table_head_narrow,
    **{f"row-{n}-narrow": layout_row_narrow(f"row-{n}") for n in ROWS},
    "chain-narrow": layout_chain_narrow,
    **{f"case-{n}-narrow": layout_case_narrow(f"case-{n}") for n in CASES},
    "oc-01-narrow": layout_oc_narrow,
    "share-narrow": layout_share_narrow,
    "roadmap-narrow": _chips("roadmap-narrow", 640, 22, 46, 30),
    **{f"head-{n}-narrow": layout_head_narrow(f"head-{n}") for n in CASES},
}


# ----- checks -----


def run_box(m: Metrics, run: Run) -> tuple[float, float, float, float] | None:
    if not run.text.strip():
        return None
    ext = m.path(run.role, run.size, run.text).get_extents()
    return (run.x + ext.x0, run.y - ext.y1, run.x + ext.x1, run.y - ext.y0)


def fit_problems(m: Metrics, card: Card) -> list[str]:
    problems: list[str] = []
    x0, y0, x1, y1 = card.box
    problems.extend(card.problems)
    boxes: list[tuple[Run, tuple[float, float, float, float]]] = []
    for run in card.runs:
        box = run_box(m, run)
        if box is None:
            continue
        boxes.append((run, box))
        tol = FIT_TOLERANCE
        if box[0] < x0 - tol or box[1] < y0 - tol or box[2] > x1 + tol or box[3] > y1 + tol:
            problems.append(
                f"{card.name}: {run.text!r} ink {tuple(round(b, 1) for b in box)} outside "
                f"{tuple(card.box)}"
            )
    for i, (a, ba) in enumerate(boxes):
        for b, bb in boxes[i + 1 :]:
            if a.y == b.y and abs(a.x + m.advance(a.role, a.size, a.text) - b.x) <= tol:
                continue  # two pieces of one line whose advances abut
            if ba[0] < bb[2] and bb[0] < ba[2] and ba[1] < bb[3] and bb[1] < ba[3]:
                problems.append(f"{card.name}: {a.text!r} overlaps {b.text!r}")
    return problems


def glyph_problems(m: Metrics, card: Card) -> list[str]:
    out = []
    for run in card.runs:
        gone = m.missing(run.role, run.text)
        if gone:
            out.append(f"{card.name}: {run.role} has no glyph for {gone} in {run.text!r}")
    return out


# ----- drawing -----


def _svg(card: Card, theme: dict[str, str], tk: dict, m: Metrics) -> str:
    rcParams["svg.hashsalt"] = "abf-readme-cards"
    rcParams["svg.fonttype"] = "path"
    rcParams["lines.scale_dashes"] = False
    fig = plt.figure(figsize=(card.width / 72, card.height / 72), dpi=72)
    fig.patch.set_alpha(0)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.axis("off")
    ax.set_xlim(0, card.width)
    ax.set_ylim(card.height, 0)

    def add(patch: Any) -> None:
        patch.set_clip_on(False)
        ax.add_patch(patch)

    for shape in card.shapes:
        kind = shape[0]
        if kind == "rect":
            _, x, y, w, h, fill, edge, lw, dash, gid = shape
            if edge:
                add(
                    Rectangle(
                        (x + lw / 2, y + lw / 2),
                        w - lw,
                        h - lw,
                        facecolor=theme[fill] if fill else "none",
                        edgecolor=theme[edge],
                        linewidth=lw,
                        joinstyle="miter",
                        linestyle=(0, dash) if dash else "solid",
                    )
                )
            else:
                rect = Rectangle((x, y), w, h, facecolor=theme[fill], edgecolor="none", linewidth=0)
                rect.set_gid(gid)
                add(rect)
        elif kind == "circle":
            _, cx, cy, r, fill, edge, lw = shape
            add(Circle((cx, cy), r, facecolor=theme[fill], edgecolor=theme[edge], linewidth=lw))
        elif kind == "ring":
            _, cx, cy, r, colour, lw = shape
            add(Circle((cx, cy), r, facecolor="none", edgecolor=theme[colour], linewidth=lw))
        elif kind == "stroke":
            _, points, colour, lw = shape
            line = PathPatch(Path_(points), facecolor="none", edgecolor=theme[colour], linewidth=lw)
            add(line)
        elif kind == "line":
            _, x0, y0, x1, y1, colour, lw = shape
            width = max(lw, 1)
            if x0 == x1:
                add(Rectangle((x0 - width / 2, y0), width, y1 - y0, facecolor=theme[colour], lw=0))
            else:
                add(Rectangle((x0, y0 - width / 2), x1 - x0, width, facecolor=theme[colour], lw=0))
    for run in card.runs:
        if not run.text.strip():
            continue
        path = m.path(run.role, run.size, run.text)
        transform = Affine2D().scale(1, -1).translate(run.x, run.y) + ax.transData
        add(
            PathPatch(
                path, transform=transform, facecolor=theme[run.colour], edgecolor="none", lw=0
            )
        )
    buffer = io.BytesIO()
    fig.savefig(
        buffer,
        format="svg",
        transparent=True,
        metadata={"Date": None, "Creator": None},
    )
    plt.close(fig)
    return buffer.getvalue().decode("utf-8")


_PATH_TOKEN = re.compile(r"[MLQCZz]|-?\d+(?:\.\d+)?")
_PATH_ARITY = {"M": 2, "L": 2, "Q": 4, "C": 6, "Z": 0, "z": 0}


def _tenth(tenths: int) -> str:
    text = f"{abs(tenths) // 10}.{abs(tenths) % 10}".removesuffix(".0")
    return f"-{text}" if tenths < 0 else text


def _join(numbers: list[int]) -> str:
    out = ""
    for tenths in numbers:
        text = _tenth(tenths)
        out += text if not out or text.startswith("-") else f" {text}"
    return out


def _round_path(data: str) -> str:
    """Path data rounded to 0.1 px and written with relative coordinates, which keeps each card
    well under the size limit. Rounding is applied to absolute points, so errors do not add up."""
    tokens = _PATH_TOKEN.findall(data)
    out: list[str] = []
    cur = start = (0, 0)
    i = 0
    while i < len(tokens):
        cmd = tokens[i]
        n = _PATH_ARITY[cmd]
        nums = [round(float(t) * 10) for t in tokens[i + 1 : i + 1 + n]]
        i += 1 + n
        if cmd == "M":
            out.append("M" + _join(nums))
            cur = start = (nums[0], nums[1])
        elif cmd in "LQC":
            rel = [v - cur[k % 2] for k, v in enumerate(nums)]
            out.append(cmd.lower() + _join(rel))
            cur = (nums[-2], nums[-1])
        else:
            out.append("z")
            cur = start
    return "".join(out)


def _number(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


_MOTION = (
    ("1.2s", "0 1;1 1", "0;1", ".2 .7 .2 1"),
    ("1.5s", "0 1;0 1;1 1", "0;0.2;1", "0 0 1 1;.2 .7 .2 1"),
)


def _bars(card: Card, theme: dict[str, str]) -> str:
    """The animated bars; a viewer without SMIL shows them at full width."""
    out = ""
    for (top, width, colour), (dur, values, times, splines) in zip(card.bars, _MOTION, strict=True):
        out += (
            f'<g transform="translate(24 {_number(top)})">'
            f'<rect width="{_number(width)}" height="26" fill="{theme[colour]}">'
            f'<animateTransform attributeName="transform" type="scale" begin="0s" dur="{dur}" '
            f'values="{values}" keyTimes="{times}" calcMode="spline" keySplines="{splines}" '
            'fill="freeze"/></rect></g>\n'
        )
    return out


def clean_svg(text: str, card: Card, theme: dict[str, str]) -> str:
    text = text.replace("\r\n", "\n")
    text = re.sub(r"<!DOCTYPE.*?>\s*", "", text, flags=re.DOTALL)
    text = re.sub(r"<!--.*?-->\s*", "", text, flags=re.DOTALL)
    text = re.sub(r"<metadata>.*?</metadata>\s*", "", text, flags=re.DOTALL)
    text = re.sub(r'<style type="text/css">.*?</style>\s*', "", text, flags=re.DOTALL)
    text = re.sub(r"<defs>\s*</defs>\s*", "", text)
    text = re.sub(r' d="([^"]*)"', lambda m: f' d="{_round_path(m.group(1))}"', text)
    root = re.search(r"<svg[^>]*>", text)
    if root is None:
        raise ValueError(f"{card.name}: no svg root element")
    tag = root.group(0)
    tag = re.sub(r'\swidth="[^"]*"', f' width="{card.width}"', tag, count=1)
    tag = re.sub(r'\sheight="[^"]*"', f' height="{card.height}"', tag, count=1)
    tag = tag[:-1] + f' role="img" aria-label={quoteattr(card.label)}>'
    text = text.replace(root.group(0), tag, 1)
    if card.bars:
        rules = re.findall(r'<g id="tile-rule">.*?</g>\n?', text, flags=re.DOTALL)
        if len(rules) != 1:
            raise ValueError(f"{card.name}: {len(rules)} tile-rule groups")
        text = text.replace(rules[0], rules[0] + _bars(card, theme), 1)
    return text


def forbidden(svg: str, name: str = "") -> list[str]:
    stripped = re.sub(r'xmlns(:\w+)?="[^"]*"', "", svg)
    bad = [
        t for t in ("<text", "<use", "<image", "<script", "<style", "<foreignObject") if t in svg
    ]
    bad += [t for t in ("filter", "http", "url(", "Gradient", "rotate") if t in stripped]
    if name == "lead-case01":
        motion = svg.count("<animateTransform")
        if motion != 2 or len(re.findall(r"<animate|<set\b", svg)) != 2:
            bad.append(f"{motion} <animateTransform")
        if len(re.findall(r'<g transform="translate\(24 [\d.]+\)"><rect ', svg)) != svg.count(
            "<rect"
        ):
            bad.append("<rect")
    else:
        bad += [t for t in ("animate", "<rect") if t in stripped]
    return bad


# ----- build -----


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def build(
    root: Path,
    out: Path,
    *,
    fonts: dict[str, str] | None = None,
    tokens: dict | None = None,
    cards: dict | None = None,
    strict_fit: bool = True,
    report: Any = None,
) -> list[str]:
    """Build every card in ``cards`` (default: cards.json) into ``out``; return deferred cards."""
    root, out = Path(root), Path(out)
    say = report if report is not None else print
    tokens = tokens if tokens is not None else load_json(root / ASSETS / "tokens.json")
    cards = cards if cards is not None else load_json(root / ASSETS / "cards.json")
    paths = dict(tokens["fonts"])
    paths.update(fonts or {})
    metrics = Metrics(paths)
    readme = (root / "README.md").read_text(encoding="utf-8")
    blob = json.dumps(cards, ensure_ascii=False)
    for needle in DESIGN_STRINGS:
        if needle in blob and needle not in readme:
            raise TwinError(f"README.md does not contain {needle!r}")
    readmes = case_readmes(root)
    alts = readme_alts("\n".join((readme, *readmes.values())))
    values, deferred_keys = compute_values(root, cards)
    stamp_twins(cards, readmes)
    deferred: list[str] = []
    built: dict[str, Card] = {}
    jobs = [
        (base, name, floor)
        for base in CARD_ORDER
        if base in cards
        for name, floor in (
            (base, tokens["min_text_px"]),
            (f"{base}-narrow", NARROW_MIN_PX),
        )
        if name == base or base in NARROW
    ]
    for base, name, floor in jobs:
        keys = needed_keys({base: cards[base]})
        blocked = sorted(k for k in keys if k in deferred_keys)
        if blocked:
            say(f"DEFER {name}: {[deferred_keys[k] for k in blocked]}")
            deferred.append(name)
            continue
        card = LAYOUTS[name](cards[base], values, metrics, tokens)
        if base not in alts:
            raise TwinError(f"no README has an img line with alt text for {base}")
        card.label = alts[base]
        small = [r.text for r in card.runs if r.size < floor]
        if small:
            raise ValueError(f"{name}: font size below {floor} px in {small}")
        problems = glyph_problems(metrics, card)
        fit = fit_problems(metrics, card)
        for line in fit:
            say(f"FIT {line}")
        if problems or (fit and strict_fit):
            for line in problems:
                say(f"GLYPH {line}")
            say(f"DEFER {name}")
            deferred.append(name)
            continue
        built[name] = card
    # contrast, both themes: marks that carry meaning first, then every run as laid out
    marks: dict[tuple[str, str, str], float] = {}
    pairs: dict[tuple[str, str, str], float] = {}
    for theme in THEMES:
        colours = tokens[theme]
        for card in built.values():
            for fg, bg in card.marks:
                marks[(theme, fg, bg)] = contrast_ratio(colours[fg], colours[bg])
            for run in card.runs:
                if not run.text.strip():
                    continue
                fg, bg = colours[run.colour], colours[run.background]
                pairs[(theme, run.colour, run.background)] = contrast_ratio(fg, bg)
    for title, table, minimum, prefix in (
        (
            "non-text contrast: theme, mark, background, ratio",
            marks,
            MIN_MARK_CONTRAST,
            "non-text: ",
        ),
        ("contrast: theme, text, background, ratio", pairs, tokens["min_contrast"], ""),
    ):
        say(title)
        low = []
        for (theme, fg, bg), ratio in sorted(table.items()):
            say(f"{theme}\t{fg}\t{bg}\t{ratio:.2f}")
            if ratio < minimum:
                low.append(f"{theme}: {fg} on {bg} is {ratio:.2f}")
        if low:
            raise ContrastError(prefix + "; ".join(low))
    files: dict[Path, str] = {}
    for theme in THEMES:
        for name, card in built.items():
            colours = tokens[theme]
            svg = clean_svg(_svg(card, colours, tokens, metrics), card, colours)
            bad = forbidden(svg, name)
            if bad:
                raise ValueError(f"{theme}/{name}: forbidden content {bad}")
            files[out / theme / f"{name}.svg"] = svg
    total = 0
    for path, svg in files.items():
        size = len(svg.encode("utf-8"))
        total += size
        if size > MAX_CARD_BYTES:
            raise SizeError(f"{path} is {size} bytes")
    if total > MAX_TOTAL_BYTES:
        raise SizeError(f"all outputs are {total} bytes")
    for path, svg in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(svg)
    drawn = needed_keys({n: cards[n] for n in built if n in cards})
    used = {k: v for k, v in values.items() if k in drawn}
    text = json.dumps(used, indent=2, ensure_ascii=False) + "\n"
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "values.json", "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    return deferred


def _compare(a: Path, b: Path) -> list[str]:
    diffs = []
    for path in sorted(p.relative_to(a) for p in a.rglob("*") if p.is_file()):
        other = b / path
        if not other.exists() or other.read_bytes() != (a / path).read_bytes():
            diffs.append(str(path))
    return diffs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the README card images.")
    parser.add_argument("--root", type=Path, default=Path("."), help="repository root")
    parser.add_argument("--out", type=Path, default=ASSETS, help="output folder under the root")
    parser.add_argument("--check", action="store_true", help="rebuild elsewhere and compare bytes")
    parser.add_argument("--check-dir", type=Path, help="scratch folder that --check builds into")
    args = parser.parse_args(argv)
    if args.check and args.check_dir is None:
        parser.error("--check needs --check-dir")
    root = args.root.resolve()
    out = args.out if args.out.is_absolute() else root / args.out
    check_dir = None if args.check_dir is None else args.check_dir.resolve()
    target = check_dir if args.check else out
    try:
        deferred = build(root, target)
    except (ContrastError, TwinError, SizeError, ValueError, OSError) as exc:
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    if args.check:
        diffs = _compare(target, out)
        if diffs:
            print(f"check: files differ: {sorted(set(diffs))}")
            return 1
        print("check: identical")
    if deferred:
        print(f"deferred: {deferred}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
