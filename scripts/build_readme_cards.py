"""Build the SVG cards of the root README, a dark and a light twin of each.

Inputs, all read under ``--root``: ``.github/readme/tokens.json`` (colours, font files, sizes),
``.github/readme/cards.json`` (every word drawn), ``README.md`` (the printed numbers the cards must
repeat, and the alt text of every card), ``results/case01/oc_scenarios.csv`` (the six rates and the
replicate count), the Case 01 notebook outputs (the two chi-square values),
``results/case02/aa_splits_small.json`` and ``results/case03/oc_aa.csv``. Result numbers are never
typed here: each is read from its source, rounded to the precision the README prints, checked
against the README text, and written to ``.github/readme/values.json`` before it is drawn.

Every text run is one path made from a font file at build time, so an output holds no font and no
text element. The build is deterministic: two runs give identical bytes.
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
)
CARD_580_H = 360  # hero and the Case 01 lead share one height
PAIR2_H = 280  # the second pair shares a shorter height
AXIS_X0, AXIS_X1 = 24.0, 380.0
FIT_TOLERANCE = 0.01  # px, float noise only
MAX_CARD_BYTES = 200_000
MAX_TOTAL_BYTES = 2_000_000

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
    "c03_hour": (("lead-case03", "row-03"), "{}%"),
    "c03_jack": (("lead-case03", "row-03"), "{}%"),
    "c03_B": (("lead-case03",), "{} draws"),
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
    # image alt text may name the table too; the heading line has no alt attribute
    start = next(
        (i for i, ln in enumerate(lines) if TABLE_HEADING in ln and 'alt="' not in ln), None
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
    return keys


def readme_alts(readme: str) -> dict[str, str]:
    """Card name to the alt text of its light-theme img line."""
    pattern = r'<img src="\.github/readme/light/([\w-]+)\.svg"[^>]*? alt="([^"]*)"'
    return {name: html.unescape(alt) for name, alt in re.findall(pattern, readme)}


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
                    if not re.search(rf"(?<![\d.,]){re.escape(token)}", alts.get(name, "")):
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


def _lines(m: Metrics, role: str, size: float, text: str, width: float) -> list[str]:
    return m.wrap(role, size, text, width)


# ----- card layouts (colour names are tokens; both themes share one layout) -----


def _fill(text: str, values: dict[str, dict]) -> str:
    return text.format_map({k: v["value"] for k, v in values.items()})


def _tile(
    card: Card, tk: dict, x: float, y: float, w: float, h: float, *, edge: str = "line", dash=None
) -> None:
    card.shapes.append(("rect", x, y, w, h, "tile", edge, tk["border_px"], dash))


def _block(card: Card, x: float, y: float, w: float, h: float, colour: str) -> None:
    card.shapes.append(("rect", x, y, w, h, colour, None, 0, None))


def _line_of(card: Card, m: Metrics, x: float, y: float, background: str, pieces: list) -> None:
    """Draw ``(text, role, size, colour)`` pieces one after another on one baseline."""
    for text, role, size, colour in pieces:
        card.runs.append(Run(text, role, size, x, y, colour, background))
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
    card.runs.append(Run(c["left"], "mono", 28, 14, left_y, "on_accent", "butter"))
    x = 1196 - m.advance("sans", 20, c["right"])
    right_y = 32 + m.cap_height("sans", 20) / 2
    card.runs.append(Run(c["right"], "sans", 20, x, right_y, "muted", "ground"))
    _block(card, 0, 64 - tk["border_px"], 1200, tk["border_px"], "ink")
    return card


def layout_hero(c: dict, v: dict, m: Metrics, tk: dict) -> Card:
    bw = tk["border_px"]
    card = Card("hero", 580, CARD_580_H, (24, bw, 556, CARD_580_H - bw), "")
    _tile(card, tk, 0, 0, 580, CARD_580_H, edge="ink")
    cap = m.cap_height("mono", 17)
    _block(card, 24, 24, m.advance("mono", 17, c["chip"]) + 20, cap + 14, "butter")
    card.runs.append(Run(c["chip"], "mono", 17, 34, 31 + cap, "on_accent", "butter"))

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

    first = y + 34
    for i, line in enumerate(m.wrap("sans", 18, c["dek"], 532)):
        card.runs.append(Run(line, "sans", 18, 24, first + i * 18 * 1.4, "body", "tile"))
    dek_box = run_box(m, card.runs[-1])

    cap = m.cap_height("sans_semibold", 18)
    top = 336 - (cap + 18)
    width = m.advance("sans_semibold", 18, c["button"]) + 28
    _block(card, 24, top, width, cap + 18, "butter")
    card.runs.append(Run(c["button"], "sans_semibold", 18, 38, 327, "on_accent", "butter"))
    if dek_box and dek_box[3] > top - 16 + FIT_TOLERANCE:
        card.problems.append(f"hero: the dek ends {top - dek_box[3]:.1f} px above the button")
    return card


def _axis_x(value: float) -> float:
    return AXIS_X0 + (AXIS_X1 - AXIS_X0) * value / 100.0


def layout_lead(name: str):
    def build(c: dict, v: dict, m: Metrics, tk: dict) -> Card:
        bw, accent = tk["border_px"], c["accent"]
        height = CARD_580_H if name == "lead-case01" else PAIR2_H
        card = Card(name, 580, height, (24, bw, 556, height - bw), "")
        _tile(card, tk, 0, 0, 580, height)
        _block(card, bw, bw, 580 - 2 * bw, tk["rule_px"], accent)
        card.runs.append(Run(c["kicker"], "mono", 17, 24, 40, f"{accent}_text", "tile"))
        head_y = 74.0
        for i, line in enumerate(m.wrap("serif_bold", 22, _fill(c["headline"], v), 532)):
            head_y = 74 + i * 22 * tk["leading"]
            card.runs.append(Run(line, "serif_bold", 22, 24, head_y, "ink", "tile"))
            _inset(m, card.runs[-1], 24)

        label_y, ends = head_y + 38, 0.0
        for row in c["rows"]:
            label = _fill(row["label"], v)
            if len(m.wrap("sans", 17, label, 532)) > 1:
                card.problems.append(f"{name}: row label {label!r} wraps at 532 px")
            card.runs.append(Run(label, "sans", 17, 24, label_y, "body", "tile"))
            cy = label_y + 22
            card.shapes.append(("line", AXIS_X0, cy, AXIS_X1, cy, "muted", bw))
            a, b = v[row["a"]]["value"], v[row["b"]]["value"]
            for value, fill in ((a, "coral"), (b, "teal")):
                card.shapes.append(("circle", _axis_x(float(value)), cy, 6, fill, "tile", bw))
            if row["nominal"] is not None:
                nx = _axis_x(row["nominal"])
                card.shapes.append(("line", nx, cy - 9, nx, cy + 9, "muted", bw))
            value_run = Run(f"{a}% vs {b}%", "mono", 17, 396, cy + 6, "ink", "tile")
            card.runs.append(value_run)
            box = run_box(m, value_run)
            ends = max(cy + 6 + bw / 2, box[3] if box else 0.0)
            label_y = cy + 34

        items = [
            ("coral", c["legend_a"]),
            ("teal", c["legend_b"]),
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
                card.shapes.append(("circle", x + 5, y - 5, 5, fill, "tile", bw))
            else:
                card.shapes.append(("line", x + bw / 2, y - 10, x + bw / 2, y, "muted", bw))
            run = Run(text, "sans", 17, x + (10 if fill else bw) + 7, y, "body", "tile")
            card.runs.append(run)
            box = run_box(m, run)
            legend_top = min(legend_top, box[1] if box else height)
            x += width + 22
        if ends > legend_top - 14 + FIT_TOLERANCE:
            card.problems.append(f"{name}: last row ends {legend_top - ends:.1f} px above legend")
        source = _fill(c["source"], v)
        card.runs.append(Run(source, "mono", 17, 24, height - 26, "muted", "tile"))
        return card

    return build


def layout_stats(c: dict, v: dict, m: Metrics, tk: dict) -> Card:
    bw = tk["border_px"]
    card = Card("stats", 1200, 110, (18, bw, 1182, 110 - bw), "")
    width = (1200 - 3 * 12) / 4
    for i, t in enumerate(c["tiles"]):
        x = i * (width + 12)
        _block(card, x, 0, width, 110, t["fill"])
        for text, role, size, y in (
            (t["kicker"], "mono", 17, 30),
            (t["big"], "serif_bold", 34, 72),
            (t["small"], "sans", 17, 98),
        ):
            run = Run(_fill(text, v), role, size, x + 18, y, "on_accent", t["fill"])
            card.runs.append(run)
            _inset(m, run, x + 18)
            _within(card, m, run, x + 18, x + width - 18)
    return card


def layout_table_head(c: dict, v: dict, m: Metrics, tk: dict) -> Card:
    bw = tk["border_px"]
    card = Card("table-head", 1200, 44, (0, 0, 1200, 44), "")
    _block(card, 0, 0, 1200, tk["rule_px"], "butter")
    for text, x in zip(c["cols"], (28, 520, 900), strict=True):
        card.runs.append(Run(text, "mono", 17, x, 30, "muted", "ground"))
    _block(card, 0, 44 - bw, 1200, bw, "line")
    return card


def layout_row(name: str):
    def build(c: dict, v: dict, m: Metrics, tk: dict) -> Card:
        bw, accent, planned = tk["border_px"], c["accent"], c["status"] == "planned"
        card = Card(name, 1200, 64, (24, bw, 1176, 64 - bw), "")
        _tile(card, tk, 0, 0, 1200, 64, dash=(6, 5) if planned else None)
        _block(card, bw, bw, tk["rule_px"], 64 - 2 * bw, accent)
        card.runs.append(Run(c["num"], "mono", 17, 24, 39, f"{accent}_text", "tile"))
        title = Run(c["title"], "serif_bold", 19, 62, 39, "muted" if planned else "ink", "tile")
        card.runs.append(title)
        _inset(m, title, 62)
        _within(card, m, title, 62, 500)
        if c["breaks"]:
            breaks = Run(c["breaks"], "sans", 17, 520, 39, "body", "tile")
            card.runs.append(breaks)
            _within(card, m, breaks, 520, 880)
        if planned:
            pieces = [(c["note"], "mono", 17, f"{accent}_text")]
        else:
            pieces = [
                (f"{v[c['naive']]['value']}%", "mono", 17, "coral_text"),
                (" → ", "mono", 17, "muted"),
                (f"{v[c['valid']]['value']}%", "mono", 17, "teal_text"),
                (f" {c['note']}", "sans", 17, "muted"),
            ]
        start = len(card.runs)
        _line_of(card, m, 900, 39, "tile", pieces)
        for run in card.runs[start:]:
            _within(card, m, run, 899, 1176)
        return card

    return build


LAYOUTS = {
    "banner": layout_banner,
    "hero": layout_hero,
    **{f"lead-case0{n}": layout_lead(f"lead-case0{n}") for n in (1, 2, 3)},
    "stats": layout_stats,
    "table-head": layout_table_head,
    **{f"row-0{n}": layout_row(f"row-0{n}") for n in (1, 2, 3, 4)},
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
            _, x, y, w, h, fill, edge, lw, dash = shape
            if edge:
                add(
                    Rectangle(
                        (x + lw / 2, y + lw / 2),
                        w - lw,
                        h - lw,
                        facecolor=theme[fill],
                        edgecolor=theme[edge],
                        linewidth=lw,
                        joinstyle="miter",
                        linestyle=(0, dash) if dash else "solid",
                    )
                )
            else:
                add(Rectangle((x, y), w, h, facecolor=theme[fill], edgecolor="none", linewidth=0))
        elif kind == "circle":
            _, cx, cy, r, fill, edge, lw = shape
            add(Circle((cx, cy), r, facecolor=theme[fill], edgecolor=theme[edge], linewidth=lw))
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


def clean_svg(text: str, card: Card) -> str:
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
    return text.replace(root.group(0), tag, 1)


def forbidden(svg: str) -> list[str]:
    stripped = re.sub(r'xmlns(:\w+)?="[^"]*"', "", svg)
    bad = [
        t for t in ("<text", "<use", "<image", "<script", "<style", "<foreignObject") if t in svg
    ]
    bad += [t for t in ("filter", "http", "url(", "Gradient") if t in stripped]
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
    alts = readme_alts(readme)
    values, deferred_keys = compute_values(root, cards)
    deferred: list[str] = []
    built: dict[str, Card] = {}
    for name in CARD_ORDER:
        if name not in cards:
            continue
        keys = needed_keys({name: cards[name]})
        blocked = sorted(k for k in keys if k in deferred_keys)
        if blocked:
            say(f"DEFER {name}: {[deferred_keys[k] for k in blocked]}")
            deferred.append(name)
            continue
        card = LAYOUTS[name](cards[name], values, metrics, tokens)
        if name not in alts:
            raise TwinError(f"README.md has no img line with alt text for {name}")
        card.label = alts[name]
        small = [r.text for r in card.runs if r.size < tokens["min_text_px"]]
        if small:
            raise ValueError(f"{name}: font size below {tokens['min_text_px']} px in {small}")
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
    # contrast, both themes, for every run as laid out
    pairs: dict[tuple[str, str, str], float] = {}
    for theme in THEMES:
        colours = tokens[theme]
        for card in built.values():
            for run in card.runs:
                if not run.text.strip():
                    continue
                fg, bg = colours[run.colour], colours[run.background]
                pairs[(theme, run.colour, run.background)] = contrast_ratio(fg, bg)
    low = []
    say("contrast: theme, text, background, ratio")
    for (theme, fg, bg), ratio in sorted(pairs.items()):
        say(f"{theme}\t{fg}\t{bg}\t{ratio:.2f}")
        if ratio < tokens["min_contrast"]:
            low.append(f"{theme}: {fg} on {bg} is {ratio:.2f}")
    if low:
        raise ContrastError("; ".join(low))
    files: dict[Path, str] = {}
    for theme in THEMES:
        for name, card in built.items():
            svg = clean_svg(_svg(card, tokens[theme], tokens, metrics), card)
            bad = forbidden(svg)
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
    used = {k: v for k, v in values.items() if any(k in needed_keys({n: cards[n]}) for n in built)}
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
