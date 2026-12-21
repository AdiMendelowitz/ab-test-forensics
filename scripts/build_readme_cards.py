"""Build the SVG cards of the root README, a dark and a light twin of each.

Inputs, all read under ``--root``: ``.github/readme/tokens.json`` (colours, font files, sizes),
``.github/readme/cards.json`` (every word drawn), ``README.md`` (the printed numbers the cards must
repeat), ``results/case01/oc_scenarios.csv`` (the six rates and the replicate count) and the Case 01
notebook outputs (the two chi-square values). Result numbers are never typed here: each is read from
its source, rounded to the precision the README prints, checked against the README text, and written
to ``.github/readme/values.json`` before it is drawn.

Every text run is one path made from a font file at build time, so an output holds no font and no
text element. The build is deterministic: two runs give identical bytes.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import re
import sys
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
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
    "lead-case01",
    "stats-case01",
    "case-01",
    "case-02",
    "case-03",
    "case-04",
)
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
    """Value keys that the cards draw: ``{key}`` placeholders and the dot-plot row keys."""
    keys = set(re.findall(r"\{(\w+)\}", json.dumps(cards, ensure_ascii=False)))
    for row in cards.get("lead-case01", {}).get("rows", []):
        keys.update({row["dash"], row["itt"]})
    return keys


def compute_values(root: Path, cards: dict[str, Any]) -> tuple[dict[str, dict], dict[str, str]]:
    """The printed values the cards need, and the reason for each key that is deferred."""
    readme = (root / "README.md").read_text(encoding="utf-8")
    table = _readme_table(readme) if any(k in RATE_SOURCES for k in needed_keys(cards)) else ""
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
    card: Card, tk: dict, x: float, y: float, w: float, h: float, fill: str, dash=None
) -> None:
    card.shapes.append(("rect", x, y, w, h, fill, "line", tk["border_px"], dash))


def _rule(card: Card, tk: dict, x: float, y: float, w: float, colour: str) -> None:
    card.shapes.append(("rect", x, y, w, tk["rule_px"], colour, None, 0, None))


def layout_banner(c: dict, v: dict, m: Metrics, tk: dict) -> Card:
    card = Card("banner", 1200, 64, (0, 0, 1200, 60), f"{c['left']}. {c['right']}")
    cap_l, cap_r = m.cap_height("mono", 30), m.cap_height("sans", 20)
    card.runs.append(Run(c["left"], "mono", 30, 4, 30 + cap_l / 2, "ink", "ground"))
    width = m.advance("sans", 20, c["right"])
    card.runs.append(Run(c["right"], "sans", 20, 1196 - width, 30 + cap_r / 2, "muted", "ground"))
    _rule(card, tk, 0, 60, 1200, "butter")
    return card


AXIS_X0, AXIS_X1 = 520.0, 1000.0


def _axis_x(value: float) -> float:
    return AXIS_X0 + (AXIS_X1 - AXIS_X0) * value / 100.0


def layout_lead(c: dict, v: dict, m: Metrics, tk: dict) -> Card:
    lead, bw = tk["leading"], tk["border_px"]
    headline = _fill(c["headline"], v)
    label = (
        f"{headline} Dot plot of three rates for the dashboard reading and intent-to-treat; "
        "the numbers are in the Case 01 operating characteristics table below."
    )
    lines = _lines(m, "serif_bold", 26, headline, 1144)
    last_head = 76 + (len(lines) - 1) * 26 * lead
    centres = [last_head + 44 + 40 * i for i in range(3)]
    legend = centres[-1] + 60
    source_y = legend + 26
    height = math.ceil(source_y + 0.25 * 17 + tk["pad_px"] + bw)
    card = Card("lead-case01", 1200, height, (28, bw, 1172, height - bw), label)
    _tile(card, tk, 0, 0, 1200, height, "tile")
    _rule(card, tk, bw, bw, 1200 - 2 * bw, "coral")
    card.runs.append(Run(c["kicker"], "mono", 17, 28, 40, "coral_text", "tile"))
    for i, line in enumerate(lines):
        card.runs.append(Run(line, "serif_bold", 26, 28, 76 + i * 26 * lead, "ink", "tile"))
    for row, cy in zip(c["rows"], centres, strict=True):
        if len(m.wrap("sans", 18, row["label"], 480)) > 1:
            card.problems.append(f"lead-case01: row label {row['label']!r} wraps at 480 px")
        card.runs.append(Run(row["label"], "sans", 18, 28, cy + 6, "ink", "tile"))
        card.shapes.append(("line", AXIS_X0, cy, AXIS_X1, cy, "muted", bw))
        dash, itt = v[row["dash"]]["value"], v[row["itt"]]["value"]
        for value, fill in ((dash, "coral"), (itt, "teal")):
            card.shapes.append(("circle", _axis_x(float(value)), cy, 7, fill, "tile", bw))
        if row["nominal"] is not None:
            nx = _axis_x(row["nominal"])
            card.shapes.append(("line", nx, cy - 12, nx, cy + 12, "muted", bw))
        card.runs.append(Run(f"{dash}% vs {itt}%", "mono", 17, 1020, cy + 6, "ink", "tile"))
    last = centres[-1]
    for value in (0, 50, 100):
        x = _axis_x(value)
        card.shapes.append(("line", x, last + 10, x, last + 16, "muted", bw))
        width = m.advance("mono", 17, str(value))
        card.runs.append(Run(str(value), "mono", 17, x - width / 2, last + 30, "muted", "tile"))
    x = 28.0
    for fill, key in (("coral", "legend_dash"), ("teal", "legend_itt"), (None, "legend_tick")):
        if fill is None:
            card.shapes.append(
                ("line", x + bw / 2, legend - 11, x + bw / 2, legend - 1, "muted", bw)
            )
            x += bw
        else:
            card.shapes.append(("circle", x + 6, legend - 6, 6, fill, "tile", bw))
            x += 12
        card.runs.append(Run(c[key], "sans", 17, x + 8, legend, "body", "tile"))
        x += 8 + m.advance("sans", 17, c[key]) + 28
    card.runs.append(Run(_fill(c["source"], v), "mono", 17, 28, source_y, "muted", "tile"))
    return card


def layout_stats(c: dict, v: dict, m: Metrics, tk: dict) -> Card:
    bw = tk["border_px"]
    tiles = [{**t, "big": _fill(t["big"], v), "small": _fill(t["small"], v)} for t in c["tiles"]]
    label = "; ".join(f"{t['big']} {t['small']}".replace("χ²", "chi-square") for t in tiles)
    card = Card("stats-case01", 1200, 92, (0, 0, 1200, 92), label)
    width = (1200 - 3 * 12) / 4
    for i, t in enumerate(tiles):
        x = i * (width + 12)
        _tile(card, tk, x, 0, width, 92, "tile")
        card.shapes.append(
            ("rect", x + bw, bw, tk["rule_px"], 92 - 2 * bw, t["fill"], None, 0, None)
        )
        big = Run(t["big"], "serif_bold", 30, x + 20.5, 42, f"{t['fill']}_text", "tile")
        small = Run(t["small"], "sans", 17, x + 20.5, 72, "body", "tile")
        card.runs += [big, small]
        if len(m.wrap("sans", 17, t["small"], width - 40)) > 1:
            card.problems.append(f"stats-case01: {t['small']!r} wraps at {width - 40:g} px")
        for run in (big, small):
            box = run_box(m, run)
            if box and (box[0] < x + 20 - FIT_TOLERANCE or box[2] > x + width - 20 + FIT_TOLERANCE):
                card.problems.append(f"stats-case01: {run.text!r} leaves its tile minus 20 px")
    return card


def layout_case(name: str):
    def build(c: dict, v: dict, m: Metrics, tk: dict) -> Card:
        lead, bw = tk["leading"], tk["border_px"]
        question, planned = c["question"], c["status"] == "planned"
        label = f"Case {c['num']}: {c['title']}. {question}".strip()
        card = Card(name, 300, 132, (18, bw, 282, 132 - bw), label)
        _tile(card, tk, 0, 0, 300, 132, "tile", (6, 5) if planned else None)
        _rule(card, tk, bw, bw, 300 - 2 * bw, c["accent"])
        card.runs.append(Run(c["num"], "mono", 17, 18, 30, f"{c['accent']}_text", "tile"))
        lines = _lines(m, "serif_bold", 20, c["title"], 264)
        if len(lines) > 2:
            card.problems.append(f"{name}: the title wraps to {len(lines)} lines")
        colour = "muted" if planned else "ink"
        for i, line in enumerate(lines):
            card.runs.append(Run(line, "serif_bold", 20, 18.5, 56 + i * 20 * lead, colour, "tile"))
        last = 56 + (len(lines) - 1) * 20 * lead
        for i, line in enumerate(_lines(m, "sans", 17, question, 264) if question else []):
            card.runs.append(Run(line, "sans", 17, 18.5, last + 22 + i * 17 * lead, "body", "tile"))
        return card

    return build


LAYOUTS = {
    "banner": layout_banner,
    "lead-case01": layout_lead,
    "stats-case01": layout_stats,
    "case-01": layout_case("case-01"),
    "case-02": layout_case("case-02"),
    "case-03": layout_case("case-03"),
    "case-04": layout_case("case-04"),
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
    values, deferred_keys = compute_values(root, cards)
    deferred: list[str] = []
    built: dict[str, Card] = {}
    for name in CARD_ORDER:
        if name not in cards:
            continue
        keys = (
            needed_keys({name: cards[name]})
            if name != "lead-case01"
            else needed_keys({"lead-case01": cards[name]})
        )
        blocked = sorted(k for k in keys if k in deferred_keys)
        if blocked:
            say(f"DEFER {name}: {[deferred_keys[k] for k in blocked]}")
            deferred.append(name)
            continue
        card = LAYOUTS[name](cards[name], values, metrics, tokens)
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
