"""README values guard: every number a case README publishes must trace to a committed artefact.

For each case folder under ``case_studies/`` the script reads ``README.md``, extracts the numeric
tokens that are claims (table rows and sentences; section numbers, dates, years, figure and table
numbers, versions, formula fragments and code spans are excluded by rule, a code span being kept
when the whole span is a number), and looks each one up in
the artefact set: CSV cells and JSON leaves under ``results/<case>/`` and the committed cell outputs
of ``analysis.ipynb`` (read with ``json``, never executed).

Matching is at the README's displayed precision. The artefact value rounded to the token's decimals
must equal the token. A percentage is compared as given and divided by 100, a bare number followed
by a "points" word is also compared divided by 100 (as is a bracketed standard error beside such a
number, or a number in a table whose header says points), thousands separators
and the ASCII hyphen or U+2212 minus are normalised, and scientific notation is compared at the
token's significant digits. A cell under a table header that holds ``%`` or "percent" that matches
nothing as written is compared divided by 100 as well, and the values of HTML tag attributes
other than ``alt`` and ``title`` are not claims. Seeds are matched as exact integers.

A rounded hit alone is weak evidence: in a results set that is dense in rates, a number with its
last digit changed usually still lands on some other cell. A token is therefore accepted on
accumulated evidence, counted in decimal orders of magnitude ("bits"): how rare the hit is against
its neighbouring values, how many other tokens of the same sentence or table row hit inside the same
artefact record, whether a bracketed standard error sits in a standard-error column of its
partner's record, and the words the sentence shares with the artefact's column names. A README
table row or column is explained by at most ``MAX_ANCHORS`` record groups, and every cell has to
match inside one of them.
Anything below the threshold is reported as unmatched with the reason in the review report.

Residual prose numbers live in ``scripts/readme_values_allow/<case>.txt``, one entry per line:
``<token>  # reason`` or ``<token> | <line fragment>  # reason``. An entry that nothing uses fails
the check, so the list cannot rot.

With ``--doc decision_memo.md`` the same check runs on each case's decision memo against the
same artefacts, with its own allow list ``<case>.memo.txt``: a number that the README and the memo
both state then traces to one artefact place, so the two documents cannot drift apart unnoticed.
"""

from __future__ import annotations

import argparse
import contextlib
import copy
import csv
import html
import json
import math
import re
import sys
from bisect import bisect_left, bisect_right
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path

MINUS = "\u2212"
SUPERSCRIPTS = str.maketrans(
    "\u2070\u00b9\u00b2\u00b3\u2074\u2075\u2076\u2077\u2078\u2079\u207b\u207a", "0123456789-+"
)
MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
SKIP_SECTION = re.compile(r"^(sources|references|names in the code)", re.IGNORECASE)
REPEAT_INT = 100  # an integer below this is not accepted as a repeat of an earlier match
WIDE = None
ACCEPT_BITS = 2.5  # evidence a token needs, in decimal orders of magnitude
INT_BITS = 3.0  # an exact integer that none of its neighbours match anywhere
ISOLATED_BITS = 2.5  # a precise, non-round value that none of its neighbours match anywhere
PROBES = 10  # neighbour steps tried on each side of a token
WORD_BITS = 0.5  # per content word shared with the artefact's column names and labels
WORD_CAP = 3  # most shared words that count
PAIR_BITS = 1.0  # a standard error in the column that extends its partner's column name
MISS_BITS = 0.5  # cost of a README token that an anchoring record does not hold
MAX_ANCHORS = 6  # most record groups that may explain one README row or column
KEY_BITS = 2.5  # evidence an explained token needs to serve as the key shared by several records
SERIES_MIN = 3  # distinct cells a labelled CSV series must hold to support a table column
COLUMN_SHARE = 0.6  # share of a README column one record must hold to anchor it
STOPWORDS = frozenset(
    "the and for with that this from per are was were not its all our into than then when which "
    "while both each more most only same such over under against about across between among has "
    "have had can will would should may less also but one two three their these those there".split()
)

_NUM = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
_SCI = (
    r"(?:\s*[\u00d7x]\s*10\s*[\u207b\u207a]?[\u2070\u00b9\u00b2\u00b3\u2074-\u2079]+"
    r"|[eE][+\-\u2212]?\d+)"
)
NUMBER_RE = re.compile(
    rf"(?<![\w.,])(?P<sign>[+\-{MINUS}])?(?P<num>{_NUM})(?P<sci>{_SCI})?(?P<pct>%)?(?![A-Za-z_\d])"
)
SEED_RE = re.compile(
    r"(?i:\bseeds?\b)[^0-9\n]{0,15}?(?P<seed>\d{6,})(?![\d,.]\d)|(?<![\d,.])(?P<bare>\d{8})(?![\d,.])"
)
CODE_RE = re.compile(r"`([^`]*)`")
IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
LINK_URL_RE = re.compile(r"\]\([^)]*\)")
VERSION_RE = re.compile(r"\d+\.\d+\.\d+(?:\.\d+)*")
OS_RE = re.compile(r"\b(?:Windows|Ubuntu|macOS)\s+\d+(?:\.\d+)*")
LIST_MARKER_RE = re.compile(r"^\s*(?:[-*+]\s+)?\d+[.)]\s+")
DATE_RES = (
    re.compile(rf"\b\d{{1,2}}(?:\s*(?:to|and|-)\s*\d{{1,2}})?\s+(?:{MONTHS})\b(?:\s+\d{{4}})?"),
    re.compile(rf"\b(?:{MONTHS})\s+\d{{1,2}}\b(?:,?\s+\d{{4}})?"),
    re.compile(r"\b\d{4}-\d{2}-\d{2}\b"),
    re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?\b"),
)
YEAR_RE = re.compile(r"\b(?:[A-Z][A-Za-z\u00c0-\u017f]+|al\.)(?:,?\s+)((?:19|20)\d{2})\b")
LABEL_RE = re.compile(
    r"\b(?:[Ss]ections?|[Cc]lauses?|[Ff]igures?|[Ff]igs?\.?|[Tt]ables?|[Rr]ows?|[Rr]ules?"
    r"|[Ss]teps?|[Pp]hase|[Cc]ase|[Ss]cenarios?|[Bb]atch(?:es)?|[Ll]ines?|[Aa]ppendix)[\s\-]+"
    r"\d+(?:\.\d+)*(?:\s*(?:,|and|to|-|\u2013)\s*\d+(?:\.\d+)*)*"
)
FORMULA_RES = (
    re.compile(r"(?<=[A-Za-z])\(\s*\d+\s*\)"),
    re.compile(r"\(\s*1\s*[+\u2212\-]\s*[A-Za-z\u03b1-\u03c9]\s*\)"),
    re.compile(r"\b(?:Gamma|Binomial|Normal|Beta|Poisson)\([^)]*\)"),
    re.compile(r"\bsqrt\([^)]*\)"),
)
SENTENCE_RE = re.compile(r"[.!?]\s+(?=[A-Z(\[`])")
POINTS_AFTER_RE = re.compile(
    r"^(?:\s*(?:to|and|or)\s*[+\-\u2212]?\d[\d.,]*)?\s*(?:percentage\s+)?points?\b|^\s*pp\b",
    re.IGNORECASE,
)
POINTS_TABLE_RE = re.compile(r"\bpoints?\b|percentage", re.IGNORECASE)
PERCENT_HEADER_RE = re.compile(r"%|\bpercent\b", re.IGNORECASE)
TAG_OPEN_RE = re.compile(r"<[A-Za-z]")
ATTR_NAME_RE = re.compile(r"([A-Za-z_:][\w:.\-]*)\s*=\s*")
BARE_VALUE_RE = re.compile(r"[^\s>]+")
CLAIM_ATTRS = frozenset({"alt", "title"})  # attribute text that is prose and stays tokenised
PAREN_WORDS_RE = re.compile(r"^\(\s*(?:[A-Za-z\- ]{0,25})$")
PAREN_SE_RE = re.compile(r"^\(\s*(?:[A-Za-z\- ]{0,20}\bSE\s*)?$")
SE_COLUMN_RE = re.compile(r"(?:^|_)se$")
MATE_SPAN = 100  # characters within which prose tokens count as mates
MATE_CAP = 1.3
PROSE_WORDS = 4  # words that make a table cell a sentence
TAG_RE = re.compile(r"<[^>]+>")


@dataclass(frozen=True)
class Source:
    """One numeric value found in an artefact."""

    value: Decimal
    dec: int | None  # decimals the source displays; None when the value is stored in full
    sig: int | None  # significant digits displayed (text sources only)
    artefact: str
    where: str
    record: str
    shown: str
    col: str = ""
    words: frozenset[str] = frozenset()
    series: str = ""

    @property
    def flt(self) -> float:
        return float(self.value)

    def describe(self) -> str:
        return f"{self.artefact} {self.where} = {self.shown}"


@dataclass
class Token:
    """One numeric token taken from a README."""

    text: str
    path: str
    line: int
    start: int
    value: Decimal
    decimals: int
    signed: bool
    pct: bool
    sci: bool
    sig: int
    exponent: int
    seed: bool
    unit: tuple[int, int]
    line_text: str
    hint100: bool = False
    column_hint: bool = False  # hint100 comes from a percent column header alone
    words: frozenset[str] = frozenset()
    table: int | None = None
    row: int = 0
    cell: int = 0
    order: int = 0
    partner: int | None = None
    cands: list[tuple[Source, str, int]] = field(default_factory=list)
    probes: int = 0
    probe_any: int = 0
    probe_hits: dict[str, int] = field(default_factory=dict)
    rec_bits: dict[str, float] = field(default_factory=dict)
    scored: list[Scored] = field(default_factory=list)
    by_rec: dict[str, list[Source]] | None = None  # candidates by record, built for pair_ok
    paired_out: bool = False
    anchors: list[tuple[str, float, str]] = field(default_factory=list)
    series: str = ""
    columns: set[tuple[str, str]] = field(default_factory=set)
    status: str = "unmatched"
    basis: str = ""
    source: str = ""
    chosen: Source | None = None
    allow_line: int = 0

    @property
    def context(self) -> str:
        lo = max(0, self.start - 20)
        return " ".join(self.line_text[lo : self.start + len(self.text) + 20].split())


@dataclass(slots=True)
class Scored:
    """One candidate source for a token with the evidence behind it."""

    bits: float
    cand: tuple[Source, str, int]
    value: float
    mates: float
    pair: float
    words: float

    def describe(self) -> str:
        return (
            f"evidence {self.bits:.1f} bits (value {self.value:.1f}, mates {self.mates:.1f}, "
            f"pair {self.pair:.1f}, words {self.words:.1f})"
        )


@dataclass
class AllowEntry:
    key: str
    fragment: str
    reason: str
    line: int
    used: bool = False


@dataclass
class CaseResult:
    case_id: str
    readme: str
    tokens: list[Token]
    allow: list[AllowEntry]
    allow_path: str
    missing: list[str] = field(default_factory=list)

    def count(self, status: str) -> int:
        return sum(1 for t in self.tokens if t.status == status)

    @property
    def unused(self) -> list[AllowEntry]:
        return [a for a in self.allow if not a.used]


# ---------------------------------------------------------------------------------------------
# README tokenisation
# ---------------------------------------------------------------------------------------------


def canon(text: str) -> str:
    """Canonical token text for allow-list keys: ASCII minus, no thousands separators."""
    return text.replace(MINUS, "-").replace(",", "").strip()


def sig_digits(num: str) -> int:
    digits = num.replace(",", "").replace(".", "").lstrip("0")
    return len(digits) if "." in num else len(digits.rstrip("0"))


def blank(text: str, pattern: re.Pattern[str], group: int = 0) -> str:
    """Replace every match (or one group of it) by spaces so offsets stay aligned."""
    chars = list(text)
    for m in pattern.finditer(text):
        lo, hi = m.span(group)
        chars[lo:hi] = " " * (hi - lo)
    return "".join(chars)


def _blank_code(text: str) -> str:
    def repl(m: re.Match[str]) -> str:
        inner = m.group(1).strip()
        whole = NUMBER_RE.fullmatch(inner)
        return " " + m.group(1) + " " if whole else " " * len(m.group(0))

    return CODE_RE.sub(repl, text)


def mask_dates(text: str) -> str:
    for pattern in DATE_RES:
        text = blank(text, pattern)
    return blank(text, YEAR_RE, 1)


TagState = tuple[bool, str, str]  # inside a tag, the open quote character, the attribute name


def attribute_spans(
    raw: str, state: TagState = (False, "", "")
) -> tuple[list[tuple[int, int]], TagState]:
    """Spans of the HTML attribute values on one line, except those of ``alt`` and ``title``.

    A tag starts at ``<`` and a letter and ends at the next ``>``; the returned state carries a tag
    (or a quoted value) that is still open at the end of the line into the next one.
    """
    in_tag, quote, attr = state
    spans: list[tuple[int, int]] = []
    i, n = 0, len(raw)
    while i < n:
        if not in_tag:
            m = TAG_OPEN_RE.search(raw, i)
            if m is None:
                break
            in_tag, attr, i = True, "", m.end()
        elif quote:
            j = raw.find(quote, i)
            end = n if j < 0 else j
            if attr not in CLAIM_ATTRS and end > i:
                spans.append((i, end))
            quote, i = ("", j + 1) if j >= 0 else (quote, n)
        elif raw[i] == ">":
            in_tag, i = False, i + 1
        elif raw[i] in "\"'":
            quote, i = raw[i], i + 1
        elif m := ATTR_NAME_RE.match(raw, i):
            attr, i = m.group(1).lower(), m.end()
            bare = BARE_VALUE_RE.match(raw, i) if i < n and raw[i] not in "\"'" else None
            if bare:
                if attr not in CLAIM_ATTRS:
                    spans.append(bare.span())
                i = bare.end()
        else:
            i += 1
    return spans, (in_tag, quote, attr)


def mask_line(raw: str, attrs: Sequence[tuple[int, int]] = ()) -> str:
    """Blank every span that is not a claim, keeping character offsets."""
    text = _blank_code(raw)
    for pattern in (IMAGE_RE, LINK_URL_RE, VERSION_RE, OS_RE, LABEL_RE, *FORMULA_RES):
        text = blank(text, pattern)
    for lo, hi in attrs:
        text = text[:lo] + " " * (hi - lo) + text[hi:]
    text = mask_dates(text)
    return blank(text, LIST_MARKER_RE)


def parse_number(m: re.Match[str]) -> tuple[Decimal, int, int, int]:
    """Return value, decimals, significant digits and exponent of a number match."""
    num = m.group("num").replace(",", "")
    value = Decimal(num)
    exponent = 0
    if m.group("sci"):
        raw = m.group("sci").strip().translate(SUPERSCRIPTS).replace(MINUS, "-")
        raw = re.sub(r"^[\u00d7x]\s*10\s*", "", raw)
        raw = re.sub(r"^[eE]", "", raw)
        exponent = int(raw.replace("+", ""))
        value = value.scaleb(exponent)
    if m.group("sign") in ("-", MINUS):
        value = -value
    decimals = len(num.split(".")[1]) if "." in num else 0
    return value, decimals, sig_digits(num), exponent


def sentence_edges(raw: str, is_table: bool) -> list[int]:
    if is_table:
        return [0, len(raw)]
    return [0] + [m.end() for m in SENTENCE_RE.finditer(raw)] + [len(raw)]


def own_hint(masked: str, m: re.Match[str]) -> bool:
    return bool(m.group("pct")) or bool(POINTS_AFTER_RE.match(masked[m.end() : m.end() + 24]))


def bracket_partner(masked: str, m: re.Match[str]) -> tuple[int, int] | None:
    """For a bare number in ``(SE 0.4)`` or ``(0.3)``: the opening bracket and its position."""
    depth = 0
    for i in range(m.start() - 1, -1, -1):
        ch = masked[i]
        if ch == ")":
            depth += 1
        elif ch == "(" and depth == 0:
            return (i, i) if PAREN_WORDS_RE.match(masked[i : m.start()]) else None
        elif ch == "(":
            depth -= 1
    return None


def partner_of(
    masked: str, m: re.Match[str], earlier: list[tuple[re.Match[str], bool]]
) -> tuple[int | None, bool, bool]:
    """The token just before the bracket that holds ``m``, whether it carries a points hint, and
    whether the bracket reads as a standard error (``(0.3)`` or ``(... SE 0.4)``)."""
    bracket = bracket_partner(masked, m)
    if bracket is None:
        return None, False, False
    for prev, hinted in reversed(earlier):
        if masked[: prev.start()].rstrip().endswith("="):
            continue  # a parameter ("alpha = 0.05") is not what a standard error belongs to
        if re.fullmatch(r"\d[\d,]{2,}", prev.group("num")) and not prev.group("pct"):
            continue  # a count or size ("57,600 per arm") has no standard error in brackets
        if prev.end() <= bracket[0]:
            near = bracket[0] - prev.end() <= 40
            is_se = bool(PAREN_SE_RE.match(masked[bracket[0] : m.start()]))
            close = masked.find(")", m.end())
            if close > 0 and NUMBER_RE.search(masked, m.end(), close):
                is_se = False  # an interval "(a to b)", not a single standard error
            return (prev.start() if near else None), (hinted and near), is_se and near
    return None, False, False


@dataclass
class Layout:
    """Where a README line sits: prose, or a cell of a Markdown table."""

    table: int | None = None
    row: int = 0
    header_text: str = ""
    points: bool = False
    percent_cols: frozenset[int] = frozenset()  # cells whose column header holds % or "percent"


def make_token(raw: str, m: re.Match[str], no: int, rel: str, unit: tuple[int, int]) -> Token:
    value, decimals, sig, exponent = parse_number(m)
    return Token(
        text=m.group(0).strip(),
        path=rel,
        line=no,
        start=m.start(),
        value=value,
        decimals=decimals,
        signed=m.group("sign") is not None,
        pct=bool(m.group("pct")),
        sci=bool(m.group("sci")),
        sig=sig,
        exponent=exponent,
        seed=False,
        unit=unit,
        line_text=raw,
    )


def seed_tokens(raw: str, no: int, rel: str) -> tuple[str, list[Token]]:
    """Pull seed numbers out of a line: they are checked as exact integers, not rounded."""
    seeds = []
    chars = list(raw)
    for m in SEED_RE.finditer(raw):
        group = "seed" if m.group("seed") else "bare"
        lo, hi = m.span(group)
        num = m.group(group)
        seed = Token(
            num, rel, no, lo, Decimal(num), 0, False, False, False, len(num), 0, True, (no, 0), raw
        )
        seeds.append(seed)
        chars[lo:hi] = " " * (hi - lo)
    return "".join(chars), seeds


def prose_cells(raw: str) -> list[tuple[int, int]]:
    """The span of a table row's last cell when it holds a sentence rather than a value."""
    cells = raw.rstrip().rstrip("|").split("|")
    if len(cells) < 3 or len(re.findall(r"[A-Za-z]{3,}", cells[-1])) < PROSE_WORDS:
        return []
    lo = len(raw.rstrip().rstrip("|")) - len(cells[-1])
    return [(lo, lo + len(cells[-1]))]


def line_tokens(
    raw: str, no: int, rel: str, layout: Layout, attrs: Sequence[tuple[int, int]] | None = None
) -> list[Token]:
    stripped, seeds = seed_tokens(raw, no, rel)
    if attrs is None:  # a line read on its own: any tag it holds opens and closes on it
        attrs = attribute_spans(_blank_code(raw))[0]
    masked = mask_line(stripped, attrs)
    is_table = layout.table is not None
    edges = sentence_edges(raw, is_table)
    spans = prose_cells(raw) if is_table else []
    found: list[tuple[re.Match[str], bool]] = []
    tokens: list[Token] = []
    seen: dict[int, int] = {}
    for m in NUMBER_RE.finditer(masked):
        partner, inherited, is_se = partner_of(masked, m, found)
        hinted = own_hint(masked, m) or inherited
        found.append((m, hinted))
        cell = next((k for k, (lo, hi) in enumerate(spans) if lo <= m.start() < hi), None)
        if cell is not None:  # a sentence inside a table cell is judged as prose
            part, text = cell + 1, raw[spans[cell][0] : spans[cell][1]]
        else:
            part = max(i for i, e in enumerate(edges[:-1]) if e <= m.start())
            text = raw[edges[part] : edges[part + 1]]
        tok = make_token(raw, m, no, rel, (no, part))
        tok.hint100 = hinted or layout.points
        tok.partner = partner if is_se else None
        tok.words = stems(text + " " + layout.header_text)
        if is_table and cell is None:
            attach_cell(tok, raw, layout, seen)
            if tok.row > 0 and tok.cell in layout.percent_cols and not tok.hint100:
                tok.hint100 = tok.column_hint = True  # a header describes the cells below it
            if is_label_number(tok, raw):
                seen[tok.cell] -= 1  # a label does not take a place in the cell's value order
                continue
        tokens.append(tok)
    for seed in seeds:
        seed.unit = (no, max(i for i, e in enumerate(edges[:-1]) if e <= seed.start))
    return (tokens if is_table else drop_clause_numbers(raw, edges, tokens)) + seeds


def is_label_number(tok: Token, raw: str) -> bool:
    """A plain integer that numbers a table row or sits in its label ("day 14")."""
    cells = raw.split("|")
    cell = cells[tok.cell]
    plain = tok.decimals == 0 and not (tok.pct or tok.sci or tok.signed)
    if plain and tok.cell == 1 and cell.strip() == tok.text and tok.value == tok.row:
        return True  # the running number of a numbered table (rule rows 1 to 5)
    cell_start = sum(len(c) + 1 for c in cells[: tok.cell])
    before = cell[: tok.start - cell_start]
    return plain and re.search(r"\bdays?\s+$", before, re.IGNORECASE) is not None


def attach_cell(tok: Token, raw: str, layout: Layout, seen: dict[int, int]) -> None:
    tok.table = layout.table
    tok.row = layout.row
    tok.cell = raw[: tok.start].count("|")
    seen[tok.cell] = seen.get(tok.cell, 0) + 1
    tok.order = seen[tok.cell]


def drop_clause_numbers(raw: str, edges: list[int], tokens: list[Token]) -> list[Token]:
    """In a sentence that cites licence clauses, a bare d.d token is a clause number."""
    kept = []
    for t in tokens:
        sentence = raw[edges[t.unit[1]] : edges[t.unit[1] + 1]]
        clause_like = t.decimals == 1 and not (t.pct or t.signed or t.sci) and t.value < 10
        if not (re.search(r"\bclauses?\b", sentence, re.IGNORECASE) and clause_like):
            kept.append(t)
    return kept


def table_layouts(lines: list[str]) -> dict[int, Layout]:
    """Line number to its table layout, for every Markdown table line."""
    layouts: dict[int, Layout] = {}
    block: list[int] = []

    def close() -> None:
        text = " ".join(lines[n - 1] for n in block)
        points = bool(POINTS_TABLE_RE.search(text))
        head = lines[block[0] - 1].split("|")
        percent = frozenset(k for k, cell in enumerate(head) if PERCENT_HEADER_RE.search(cell))
        rows = [n for n in block if not is_table_separator(lines[n - 1])]
        for row, n in enumerate(rows):
            layouts[n] = Layout(block[0], row, lines[block[0] - 1], points, percent)
        block.clear()

    for no, raw in enumerate(lines, 1):
        if raw.lstrip().startswith("|"):
            block.append(no)
        elif block:
            close()
    if block:
        close()
    return layouts


def is_table_separator(raw: str) -> bool:
    cells = [c.strip() for c in raw.strip().strip("|").split("|")]
    return raw.lstrip().startswith("|") and all(re.fullmatch(r":?-{3,}:?", c) for c in cells)


def readme_tokens(path: Path, rel: str) -> list[Token]:
    lines = path.read_text(encoding="utf-8").splitlines()
    layouts = table_layouts(lines)
    tokens: list[Token] = []
    section = ""
    in_fence = False
    tag: TagState = (False, "", "")
    for no, raw in enumerate(lines, 1):
        if raw.lstrip().startswith("```"):
            in_fence = not in_fence
            tag = (False, "", "")
        elif in_fence or not raw.strip():
            tag = (False, "", "")
        elif raw.startswith("#"):
            section = raw.lstrip("#").strip()
            tag = (False, "", "")
        else:
            attrs, tag = attribute_spans(_blank_code(raw), tag)
            if not SKIP_SECTION.match(section) and not is_table_separator(raw):
                tokens.extend(line_tokens(raw, no, rel, layouts.get(no, Layout()), attrs))
    return tokens


# ---------------------------------------------------------------------------------------------
# Artefact sources
# ---------------------------------------------------------------------------------------------


def to_decimal(text: str) -> Decimal | None:
    try:
        value = Decimal(text.strip())
    except InvalidOperation:
        return None
    return value if value.is_finite() and text.strip() else None


def csv_sources(path: Path, rel: str) -> list[Source]:
    out = []
    with path.open(newline="", encoding="utf-8-sig") as handle:
        rows = list(csv.reader(handle))
    header = rows[0] if rows else []
    for r_no, row in enumerate(rows[1:], 2):
        names = " ".join(c for c in row if to_decimal(c) is None)
        labels = stems(path.stem + " " + names)
        for c_no, cell in enumerate(row):
            name = header[c_no] if c_no < len(header) else str(c_no)
            for part in cell.split(";"):
                value = to_decimal(part)
                if value is not None:
                    where = f"row {r_no} column {name}"
                    out.append(
                        Source(
                            value,
                            WIDE,
                            WIDE,
                            rel,
                            where,
                            f"{rel}#r{r_no}",
                            part.strip(),
                            name,
                            labels | stems(name),
                            f"{rel}|{names}|{name}",
                        )
                    )
    return out


def json_sources(path: Path, rel: str) -> list[Source]:
    out: list[Source] = []

    def walk(node: object, trail: str, parent: str) -> None:
        if isinstance(node, dict):
            for key, child in node.items():
                walk(child, f"{trail}.{key}" if trail else str(key), trail)
        elif isinstance(node, list):
            for i, child in enumerate(node):
                walk(child, f"{trail}[{i}]", trail)
        elif isinstance(node, bool) or node is None:
            return
        else:
            text = repr(node) if isinstance(node, float) else str(node)
            value = to_decimal(text)
            if value is not None:
                name = trail.rsplit(".", 1)[-1]
                words = stems(path.stem + " " + trail)
                out.append(
                    Source(
                        value, WIDE, WIDE, rel, f"key {trail}", f"{rel}#{parent}", text, name, words
                    )
                )

    walk(json.loads(path.read_text(encoding="utf-8")), "", "")
    return out


def output_text(output: dict) -> list[str]:
    """Plain text of one notebook output, from the stream, text/plain, text/html and markdown."""
    texts = []
    if output.get("output_type") == "stream":
        texts.append(output.get("text", ""))
    for mime in ("text/plain", "text/html", "text/markdown"):
        if mime in output.get("data", {}):
            texts.append(output["data"][mime])
    flat = ["".join(t) if isinstance(t, list) else t for t in texts]
    return [html.unescape(TAG_RE.sub(" ", t)) if "<" in t else t for t in flat]


def text_line_sources(line: str, rel: str, where: str, record: str) -> list[Source]:
    out = []
    masked = blank(VERSION_RE.sub(lambda m: " " * len(m.group(0)), line), DATE_RES[2])
    masked = blank(masked, DATE_RES[3])
    words = stems(line)
    for m in NUMBER_RE.finditer(masked):
        value, decimals, sig, exponent = parse_number(m)
        dec = max(0, sig - 1 - exponent) if m.group("sci") else decimals
        shown = " ".join(line.split())[:90]
        out.append(Source(value, dec, sig, rel, where, record, shown, "", words))
        if m.group("pct"):
            out.append(Source(value / 100, dec + 2, sig, rel, where, record, shown, "", words))
    return out


def code_seed_sources(cell: dict, rel: str, c_no: int) -> list[Source]:
    """Seeds are configuration: eight-digit integers in a code cell count as committed values."""
    out = []
    for l_no, line in enumerate("".join(cell.get("source", [])).splitlines()):
        for m in re.finditer(r"(?<![\w.])\d{8}(?![\w.])", line):
            shown = " ".join(line.split())[:90]
            where = f"cell {c_no} code line {l_no}"
            out.append(Source(Decimal(m.group(0)), 0, 8, rel, where, f"{rel}#k{c_no}", shown))
    return out


def notebook_sources(path: Path, rel: str) -> list[Source]:
    out = []
    for c_no, cell in enumerate(json.loads(path.read_text(encoding="utf-8")).get("cells", [])):
        if cell.get("cell_type") == "code":
            out.extend(code_seed_sources(cell, rel, c_no))
        for o_no, output in enumerate(cell.get("outputs", [])):
            for t_no, text in enumerate(output_text(output)):
                for l_no, line in enumerate(text.splitlines()):
                    where = f"cell {c_no} output {o_no} line {l_no}"
                    record = f"{rel}#c{c_no}.{o_no}.{t_no}.{l_no}"
                    out.extend(text_line_sources(line, rel, where, record))
    return out


def collect_sources(root: Path, case_dir: Path, case_id: str) -> list[Source]:
    sources: list[Source] = []
    results = root / "results" / case_id
    for pattern, loader in (("*.csv", csv_sources), ("*.json", json_sources)):
        paths = results.rglob(pattern) if results.is_dir() else []
        for path in sorted(paths, key=lambda p: p.as_posix()):
            sources.extend(loader(path, path.relative_to(root).as_posix()))
    notebook = case_dir / "analysis.ipynb"
    if notebook.is_file():
        sources.extend(notebook_sources(notebook, notebook.relative_to(root).as_posix()))
    return sources


class SourceIndex:
    """Sources sorted by value so a token's candidates are found by bisection."""

    def __init__(self, sources: list[Source]) -> None:
        self.items = sorted(sources, key=lambda s: s.flt)
        self.keys = [s.flt for s in self.items]
        self.records = [s.record for s in self.items]
        self.nonwide = [i for i, s in enumerate(self.items) if s.dec is not None]
        # One shared (source, kind, k) tuple per source, kind and scale: a token keeps pointers.
        self.shared = {
            (kind, k): [(s, kind, k) for s in self.items] for kind in "ER" for k in (1, 100)
        }
        self.by_value: dict[Decimal, list[int]] | None = None
        self.total = len(self.items)
        self.sizes: dict[str, int] = {}
        for src in self.items:
            self.sizes[src.record] = self.sizes.get(src.record, 0) + 1

    def size(self, record: str) -> int:
        return self.sizes.get(record, 1)

    def positions_of(self, value: Decimal) -> list[int]:
        """Positions of the sources whose value equals ``value`` exactly, in index order."""
        if self.by_value is None:
            self.by_value = {}
            for pos, src in enumerate(self.items):
                self.by_value.setdefault(src.value, []).append(pos)
        return self.by_value.get(value, [])

    def window(self, lo: float, hi: float) -> list[Source]:
        return self.items[bisect_left(self.keys, lo) : bisect_right(self.keys, hi)]


# ---------------------------------------------------------------------------------------------
# Matching
# ---------------------------------------------------------------------------------------------


def match_kind(tok: Token, src: Source, k: int) -> str | None:
    """Return 'E' (equal), 'R' (equal after rounding to the token's precision) or None.

    A source that displays fewer digits than it holds (a notebook line) only pins its value to
    within half a unit of its last digit, so it matches when that interval meets the token's
    own rounding cell: README +8.6% agrees with a printed 8.65%.
    """
    sv = src.value * k
    if not tok.signed:
        sv = abs(sv)
    if tok.sci:
        return match_scientific(tok, src, sv)
    sdec = None if src.dec is None else max(src.dec - (2 if k == 100 else 0), 0)
    if sdec is not None and sdec < tok.decimals:
        return None
    if sv == tok.value:
        return "E"
    if tok.decimals == 0 and not tok.pct and k == 1:
        return None
    if sdec is not None:
        reach = Decimal("0.5").scaleb(-sdec) + Decimal("0.5").scaleb(-tok.decimals)
        return "R" if abs(sv - tok.value) < reach else None
    quantum = Decimal(1).scaleb(-tok.decimals)
    try:
        rounded = {sv.quantize(quantum, rounding=mode) for mode in (ROUND_HALF_UP, ROUND_HALF_EVEN)}
    except InvalidOperation:
        return None
    return "R" if tok.value in rounded else None


def match_scientific(tok: Token, src: Source, sv: Decimal) -> str | None:
    if sv == 0 or (src.sig is not None and src.sig < tok.sig):
        return None
    if sv == tok.value:
        return "E"
    return "R" if Decimal(f"{sv:.{tok.sig - 1}e}") == tok.value else None


def search_bounds(tok: Token, k: int) -> list[tuple[float, float]]:
    """Source-value intervals that can satisfy the token under scale k."""
    tv = float(tok.value)
    if tok.sci:
        half = abs(tv) * 0.6 * 10.0 ** -(tok.sig - 1)
    elif tok.decimals == 0 and not tok.pct and k == 1:
        half = 0.0
    else:
        half = 0.5 * 10.0**-tok.decimals
    slack = abs(tv) * 1e-9 + 1e-12
    centres = [tv] if tok.signed else [tv, -tv]
    return [((c - half - slack) / k, (c + half + slack) / k) for c in centres]


Run = tuple[Sequence[int], str, int]  # positions in the index, kind and scale of matching sources


def scan(
    tok: Token, index: SourceIndex, k: int, positions: Iterable[int], bound: tuple[float, float]
) -> Iterator[Run]:
    """Match the listed positions one by one, in order.

    A source stored in full (a CSV cell or JSON leaf) is decided without ``match_kind`` where its
    float value is clearly inside the token's rounding cell and clearly off the token's own value
    ("R"), or exactly equal ("E"); float error is below 1e-15 relative and the margins are 1e-12
    and 4e-9, so ``match_kind`` runs only for sources near the cell edge or near equality.
    """
    tv = float(tok.value)
    equal, inside = bound
    point = tok.decimals == 0 and not tok.pct and k == 1
    items, keys = index.items, index.keys
    for pos in positions:
        src = items[pos]
        if src.dec is None and not tok.sci:
            f = keys[pos] * k
            gap = abs((f if tok.signed else abs(f)) - tv)
            if gap > equal:
                if point:
                    continue
                if gap < inside:
                    yield range(pos, pos + 1), "R", k
                    continue
            else:
                sv = src.value * k
                if (sv if tok.signed else abs(sv)) == tok.value:
                    yield range(pos, pos + 1), "E", k
                    continue
        kind = match_kind(tok, src, k)
        if kind:
            yield range(pos, pos + 1), kind, k


def bulk(
    tok: Token, index: SourceIndex, k: int, first: int, last: int, bound: tuple[float, float]
) -> Iterator[Run]:
    """Positions known to match by rounding, as ranges; other sources are matched one by one."""
    at = first
    nonwide = index.nonwide
    for n in nonwide[bisect_left(nonwide, first) : bisect_left(nonwide, last)]:
        if at < n:
            yield range(at, n), "R", k
        yield from scan(tok, index, k, (n,), bound)
        at = n + 1
    if at < last:
        yield range(at, last), "R", k


def near_value(
    tok: Token,
    index: SourceIndex,
    k: int,
    span: tuple[int, int],
    target: Decimal,
    bound: tuple[float, float],
) -> Iterator[Run]:
    """Positions within float error of the token's value. The sources whose value equals the
    target exactly sit in one block there, matched as "E"; the few others go through ``scan``."""
    first, last = span
    exact = index.positions_of(target)
    i, j = bisect_left(exact, first), bisect_left(exact, last)
    if not (i < j and exact[j - 1] - exact[i] + 1 == j - i):
        yield from scan(tok, index, k, range(first, last), bound)
        return
    start, end = exact[i], exact[j - 1] + 1
    yield from scan(tok, index, k, range(first, start), bound)
    at = start
    nonwide = index.nonwide
    for n in nonwide[bisect_left(nonwide, start) : bisect_left(nonwide, end)]:
        if at < n:
            yield range(at, n), "E", k
        yield from scan(tok, index, k, (n,), bound)  # a source not stored in full is matched alone
        at = n + 1
    if at < end:
        yield range(at, end), "E", k
    yield from scan(tok, index, k, range(end, last), bound)


def window_runs(
    tok: Token, index: SourceIndex, k: int, span: tuple[int, int], bound: tuple[float, float]
) -> Iterator[Run]:
    """Runs for the sources of one search window (positions ``span``), in index order.

    A source of one sign has a distance to the token's value (``m``, a signed value, in the units
    the token is written in) that its float value fixes to within 1e-15 relative. The sources
    between 2e-12 and 4e-9 short of half a unit of the token's last digit all match by rounding,
    and they sit side by side in the sorted index: they are returned as one range. The sources
    within 2e-12 of ``m`` are the near-value block, and the rest go through ``scan``.
    """
    first, last = span
    equal, inside = bound
    keys = index.keys
    if tok.sci or inside <= 4 * equal:
        yield from scan(tok, index, k, range(first, last), bound)
        return
    if tok.signed:
        parts = [(first, last, tok.value)]
    else:  # an unsigned token is compared to the magnitude of a source: split at zero
        zero = min(max(bisect_left(keys, 0.0), first), last)
        parts = [(first, zero, -tok.value), (zero, last, tok.value)]
    for lo, hi, m_dec in parts:
        if lo >= hi:
            continue
        m = float(m_dec)
        cut = [
            min(max(c, lo), hi)
            for c in (
                bisect_right(keys, (m - inside) / k),
                bisect_left(keys, (m - 2 * equal) / k),
                bisect_right(keys, (m + 2 * equal) / k),
                bisect_left(keys, (m + inside) / k),
            )
        ]
        yield from scan(tok, index, k, range(lo, cut[0]), bound)
        yield from bulk(tok, index, k, cut[0], cut[1], bound)
        target = m_dec.scaleb(-2) if k == 100 else m_dec
        yield from near_value(tok, index, k, (cut[1], cut[2]), target, bound)
        yield from bulk(tok, index, k, cut[2], cut[3], bound)
        yield from scan(tok, index, k, range(cut[3], hi), bound)


def hit_runs(tok: Token, index: SourceIndex) -> Iterator[Run]:
    """Runs of the sources that match the token, in the order the match loop would list them.

    A whole number read as it stands (no percent sign, no x100 route) matches only a source of
    that exact value, which the index keeps in a list per value. The other tokens go through
    ``window_runs``, one search window at a time.
    """
    scales = (1, 100) if (tok.pct or tok.hint100) and not tok.sci else (1,)
    tv = float(tok.value)
    equal = 1e-12 * (1.0 + abs(tv))
    margin = 4e-9 * abs(tv) + 4e-12
    keys = index.keys
    targets = [tok.value] if tok.signed else [tok.value, -tok.value]
    for k in scales:
        point = tok.decimals == 0 and not tok.pct and k == 1
        bound = (equal, 0.5 * 10.0**-tok.decimals - margin)
        for (lo, hi), target in zip(search_bounds(tok, k), targets, strict=True):
            if point and not tok.sci:
                yield index.positions_of(target), "E", k
                continue
            span = (bisect_left(keys, min(lo, hi)), bisect_right(keys, max(lo, hi)))
            yield from window_runs(tok, index, k, span, bound)


def hit_records(tok: Token, index: SourceIndex) -> set[str]:
    """The artefact records that hold at least one source matching the token."""
    records: set[str] = set()
    for positions, _, _ in hit_runs(tok, index):
        if isinstance(positions, range):
            records.update(index.records[positions.start : positions.stop])
        else:
            records.update([index.records[p] for p in positions])
    return records


def candidates(tok: Token, index: SourceIndex) -> list[tuple[Source, str, int]]:
    found: list[tuple[Source, str, int]] = []
    for positions, kind, k in hit_runs(tok, index):
        shared = index.shared[kind, k]
        if isinstance(positions, range):
            found.extend(shared[positions.start : positions.stop])
        else:
            found.extend([shared[p] for p in positions])
    return found


def seed_candidates(tok: Token, index: SourceIndex) -> list[tuple[Source, str, int]]:
    hits = index.window(float(tok.value) - 0.5, float(tok.value) + 0.5)
    hits = [s for s in hits if s.value == tok.value]
    hits.sort(key=lambda s: (not s.artefact.endswith("oc_meta.json"), s.artefact))
    return [(s, "E", 1) for s in hits]


def route(k: int) -> str:
    return " (x100 route)" if k == 100 else ""


# ---------------------------------------------------------------------------------------------
# Evidence
#
# A rounded value hit proves little when the artefact set holds thousands of rates: a README
# number with its last digit changed usually still lands on some other cell. A token is therefore
# accepted on accumulated evidence, counted in decimal orders of magnitude ("bits"):
#   value   log10 of how much rarer a hit for the token is than a hit for its neighbours (the
#           same number with the last digit moved by up to ten steps) inside the same artefact
#           record; an exact integer that none of its neighbours match anywhere earns the most
#   mates   the same measure for the other tokens of the sentence or row that match inside the
#           same artefact record (a CSV row, a JSON object, a notebook output line)
#   pair    a bracketed standard error whose column extends its partner's column name
#   words   content words shared by the sentence or row and the artefact's column and labels
# In a README table the row (or the column, for a transposed table) is explained by at most
# MAX_ANCHORS record groups, and every cell has to match inside one of them.
# ---------------------------------------------------------------------------------------------


def stems(text: str) -> frozenset[str]:
    words = re.findall(r"[a-z]{3,}", text.lower().replace("_", " "))
    return frozenset(w.rstrip("s") for w in words if w not in STOPWORDS)


def neighbour_values(tok: Token) -> list[Decimal]:
    if tok.sci:
        step = Decimal(1).scaleb(tok.exponent - tok.sig + 1)
    else:
        step = Decimal(1).scaleb(-tok.decimals)
    values = [tok.value + step * n for n in range(-PROBES, PROBES + 1) if n]
    return [v for v in values if tok.signed or v >= 0]


def probe(tok: Token, index: SourceIndex) -> None:
    """Count, per artefact record, how many neighbouring values also match something there."""
    tok.probe_hits = {}
    tok.rec_bits = {}
    tok.probe_any = 0
    probes = neighbour_values(tok)
    tok.probes = len(probes)
    for value in probes:
        twin = copy.copy(tok)
        twin.value = value
        records = hit_records(twin, index)
        tok.probe_any += bool(records)
        for rec in records:
            tok.probe_hits[rec] = tok.probe_hits.get(rec, 0) + 1
    by_hits: dict[int, float] = {}  # value_bits depends on a record only through its hit count
    for cand in tok.cands:
        rec = cand[0].record
        count = tok.probe_hits.get(rec, 0)
        if count not in by_hits:
            by_hits[count] = value_bits(tok, rec)
        tok.rec_bits[rec] = by_hits[count]
    tok.probe_hits = {}  # only value_bits reads it, and it has just been used


def value_bits(tok: Token, rec: str) -> float:
    if tok.decimals == 0 and not (tok.pct or tok.sci) and tok.probe_any == 0:
        return INT_BITS
    if tok.probes == 0:
        return 0.0
    precise = tok.decimals >= 2 or (tok.sci and tok.sig >= 3)
    mantissa = re.split(r"[eE\u00d7x\s]", tok.text.rstrip("%"))[0]
    if tok.probe_any == 0 and precise and not mantissa.endswith("0"):
        return ISOLATED_BITS
    return math.log10((tok.probes + 1) / (tok.probe_hits.get(rec, 0) + 1))


def pair_ok(col: str, record: str, partner: Token) -> float:
    """Bits for a bracketed standard error: its column extends the partner's column name
    (``coverage`` then ``coverage_mc_se``), or is some standard-error column of the same record."""
    best = 0.0
    if partner.by_rec is None:
        partner.by_rec = {}
        for other in partner.cands:
            partner.by_rec.setdefault(other[0].record, []).append(other[0])
    for src in partner.by_rec.get(record, ()):
        if not src.col or not col or col == src.col:
            continue
        if col.startswith(src.col):
            return PAIR_BITS
        if SE_COLUMN_RE.search(col) and not SE_COLUMN_RE.search(src.col):
            best = PAIR_BITS / 2
    return best


def near(unit: list[Token], i: int, j: int) -> bool:
    if unit[i].table is not None:
        return True
    return abs(unit[i].start - unit[j].start) <= MATE_SPAN


def score_unit(unit: list[Token]) -> None:
    """Score every candidate of every token in a sentence or table row."""
    by_record: dict[str, dict[int, float]] = {}
    for i, tok in enumerate(unit):
        for rec, bits in tok.rec_bits.items():
            by_record.setdefault(rec, {})[i] = bits
    capped = {
        rec: [(j, min(b, MATE_CAP)) for j, b in held.items()] for rec, held in by_record.items()
    }
    for i, tok in enumerate(unit):
        tok.scored = []
        partner = next((t for t in unit if t.start == tok.partner and t.cands), None)
        mate_ok = [near(unit, i, j) for j in range(len(unit))]
        # What a candidate adds depends on its record, its column and its word set, not on the
        # candidate itself: each is worked out once per token.
        mates_of: dict[str, float] = {}
        words_of: dict[frozenset[str], float] = {}
        pairs: dict[tuple[str, str], float] = {}
        for cand in tok.cands:
            src = cand[0]
            pair = 0.0
            if partner is not None:
                pair = pairs.get((src.col, src.record))
                if pair is None:
                    pair = pairs[src.col, src.record] = pair_ok(src.col, src.record, partner)
                if not pair:
                    continue
            own = tok.rec_bits.get(src.record, 0.0)
            mates = mates_of.get(src.record)
            if mates is None:
                held = capped[src.record]
                mates = mates_of[src.record] = sum(c for j, c in held if j != i and mate_ok[j])
            words = words_of.get(src.words)
            if words is None:
                shared = min(len(tok.words & src.words), WORD_CAP)
                words = words_of[src.words] = WORD_BITS * shared
            tok.scored.append(Scored(own + mates + words + pair, cand, own, mates, pair, words))
        tok.paired_out = partner is not None and not tok.scored
    for tok in unit:
        tok.by_rec = None


def anchor_groups(tokens: list[Token]) -> dict[tuple, list[Token]]:
    groups: dict[tuple, list[Token]] = {}
    for tok in tokens:
        if tok.table is not None and tok.cands:
            groups.setdefault(("row", tok.table, tok.row), []).append(tok)
            groups.setdefault(("col", tok.table, tok.cell), []).append(tok)
    return groups


def usable_bits(held: dict[int, float], left: set[int], keys: set[int]) -> dict[int, float]:
    """The tokens of one record that count: unexplained so far, or exact enough to be a key."""
    return {i: b for i, b in held.items() if i in left or (i in keys and b >= KEY_BITS)}


def record_rank(held: dict[int, float], left: set[int], keys: set[int]) -> float:
    return sum(usable_bits(held, left, keys).values()) - MISS_BITS * len(left - set(held))


def record_anchors(group: list[Token], min_share: float) -> list[tuple[str, float, list[int]]]:
    """Artefact records that explain a README row or column: record, bits, token indices.

    Records are ranked by the evidence of the tokens they hold minus a penalty for every token
    still unexplained that they lack, so a large record that holds most of the row beats a tiny
    one that holds a few. A row can need several records (one per estimator, say): tokens already
    explained stay in the sum as the shared key, but each new anchor must explain a new token.
    """
    by_record: dict[str, dict[int, float]] = {}
    for i, tok in enumerate(group):
        for rec, bits in tok.rec_bits.items():
            by_record.setdefault(rec, {})[i] = bits
    left = set(range(len(group)))
    keys: set[int] = set()  # tokens already explained that are exact enough to join records
    anchors: list[tuple[str, float, list[int]]] = []
    needed = max(2, min_share * len(group))
    rounds = 0
    while left and rounds < MAX_ANCHORS:
        fresh = [r for r in by_record if left & set(by_record[r])]
        if not fresh:
            break
        rec = max(fresh, key=lambda r: record_rank(by_record[r], left, keys))
        held = usable_bits(by_record[rec], left, keys)
        later_ok = not rounds or any(i in keys for i in held)
        weak = len(held) < needed or sum(held.values()) < ACCEPT_BITS
        if weak or record_rank(by_record[rec], left, keys) <= 0 or not later_ok:
            break
        rounds += 1
        for twin in by_record:  # records tied with the best one (replicates share rows by design)
            twin_held = usable_bits(by_record[twin], left, keys)
            if twin == rec or held.keys() <= twin_held.keys():
                anchors.append((twin, sum(twin_held.values()), sorted(held)))
        keys |= {i for i, b in held.items() if b >= KEY_BITS}
        left -= set(held)
    return anchors


def series_worth(cells: dict[str, tuple[float, list[int]]], left: set[int]) -> tuple[int, float]:
    fresh = [v for v in cells.values() if left & set(v[1])]
    return len(fresh), sum(v[0] for v in fresh)


def series_anchors(group: list[Token]) -> list[tuple[str, list[int]]]:
    """Series (one column of a labelled run of CSV rows) that hold three or more distinct cells."""
    members: dict[str, dict[str, tuple[float, list[int]]]] = {}
    for i, tok in enumerate(group):
        for cand in tok.cands:
            if cand[0].series:
                bits = tok.rec_bits.get(cand[0].record, 0.0)
                held = members.setdefault(cand[0].series, {})
                old = held.get(tok.text, (0.0, []))
                held[tok.text] = (max(old[0], bits), old[1] + [i])
    left = set(range(len(group)))
    found = []
    while left and members and len(found) < MAX_ANCHORS:
        best = max(members, key=lambda k: series_worth(members[k], left))
        count, bits = series_worth(members[best], left)
        if count < SERIES_MIN or bits < ACCEPT_BITS:
            break
        held = sorted({i for _, idx in members[best].values() for i in idx})
        found.append((best, held))
        left -= set(held)
    return found


def anchor_tables(tokens: list[Token]) -> None:
    """Tie the cells of each README table to artefact records, and judge each cell by them.

    A README row (or column) must be explained by artefact records or by a series; a cell of a
    row-anchored table must also sit in the (file, column) that the rest of its README column
    agrees on, when such a column exists, so a mistyped value cannot pass by landing on some other
    cell of the same record.
    """
    for key, members in anchor_groups(tokens).items():
        if len(members) < 2:
            continue
        distinct = len({t.text for t in members}) == len(members)
        if key[0] == "row" or distinct:
            for rec, bits, held in record_anchors(
                members, 0.0 if key[0] == "row" else COLUMN_SHARE
            ):
                for i in held:
                    members[i].anchors.append((rec, bits, key[0]))
        for series, held in series_anchors(members):
            for i in held:
                members[i].series = series
    agree_columns(tokens)


def agree_columns(tokens: list[Token]) -> None:
    """Record, for each row-anchored cell, the (file, column) pairs its README column agrees on."""
    lines: dict[tuple, list[Token]] = {}
    for tok in tokens:
        if tok.table is not None and tok.row > 0 and any(a[2] == "row" for a in tok.anchors):
            lines.setdefault((tok.table, tok.cell, tok.order), []).append(tok)
    for members in lines.values():
        votes: dict[tuple[str, str], int] = {}
        for tok in members:
            recs = {a[0] for a in tok.anchors if a[2] == "row"}
            for pair in {(c[0].artefact, c[0].col) for c in tok.cands if c[0].record in recs}:
                votes[pair] = votes.get(pair, 0) + 1
        agreed = {p for p, n in votes.items() if n >= 2 and n >= len(members) / 3 and p[1]}
        for tok in members:
            tok.columns = agreed


def table_support(tok: Token) -> tuple[Scored, str] | None:
    """The best way a table cell is tied to the artefacts, if it is: the first anchor record
    that holds a scored candidate, else the first candidate of the cell's series."""
    by_record: dict[str, list[Scored]] | None = None
    for rec, bits, axis in tok.anchors:
        if by_record is None:
            by_record = {}
            for s in tok.scored:
                by_record.setdefault(s.cand[0].record, []).append(s)
        cands = by_record.get(rec, [])
        if axis == "row" and tok.columns:
            cands = [s for s in cands if (s.cand[0].artefact, s.cand[0].col) in tok.columns]
        if cands:
            return max(
                cands, key=lambda s: s.bits
            ), f"table {axis} tied to one record ({bits:.1f} bits)"
    for s in tok.scored:
        if tok.series and s.cand[0].series == tok.series:
            return s, "table cells share one labelled series of the artefact"
    return None


def decide(tok: Token) -> None:
    if not tok.cands:
        tok.basis = "no artefact value rounds to this token"
        return
    if tok.anchors or tok.series:
        found = table_support(tok)
        if found:
            accept(tok, found[0], found[1])
        else:
            tok.basis = (
                "matches, but not in the record and column its table row and column agree on"
            )
        return
    if tok.paired_out:
        tok.basis = "bracketed value is not in the standard-error column of its partner"
        return
    best = max(tok.scored, key=lambda s: s.bits)
    if tok.table is not None and tok.row > 0:
        tok.basis = f"table cell with no table-level support: {best.describe()}"
    elif best.bits >= ACCEPT_BITS:
        accept(tok, best, best.describe())
    else:
        tok.basis = f"weak evidence: {best.describe()}"


def accept(tok: Token, best: Scored, basis: str) -> None:
    tok.status = "matched"
    tok.basis = basis
    tok.chosen = best.cand[0]
    tok.source = best.cand[0].describe() + route(best.cand[2])


def accept_repeats(tokens: list[Token]) -> None:
    """A value repeated verbatim is accepted where it can come from the source it was matched to.

    A figure quoted in the summary and again in a later section has its corroborating numbers
    only in the first place; the repeat adds none, but it must not be weaker than the original.
    """
    first: dict[tuple[str, bool], Token] = {}
    for tok in tokens:
        key = (canon(tok.text).lstrip("+-"), tok.hint100)
        if tok.status == "matched" and tok.chosen is not None and not tok.seed:
            first.setdefault(key, tok)
    for tok in tokens:
        twin = first.get((canon(tok.text).lstrip("+-"), tok.hint100))
        precise = tok.decimals >= 1 or abs(tok.value) >= REPEAT_INT
        if tok.status != "unmatched" or twin is None or twin.chosen is None or not precise:
            continue
        if any(
            c[0].record == twin.chosen.record and c[0].col == twin.chosen.col for c in tok.cands
        ):
            tok.status = "matched"
            tok.basis = f"repeats the value matched at line {twin.line}"
            tok.source = twin.source
            tok.chosen = twin.chosen


def collapse_private(tok: Token, holders: dict[str, int]) -> None:
    """Keep one candidate for each set of candidates that nothing can tell apart.

    A record that no other token of the document holds cannot anchor a table row or column, give
    a mate to another token or pair with a partner. Its candidates then reach the decision only
    through their evidence (own bits, the capped count of words shared with the token), their
    file, column and series, kind and scale. Of several such candidates with the same values the
    first in candidate order is kept, which is the one that wins a tie, so the winner, the
    anchors, the series and the record order of ``rec_bits`` are those of the full list.
    """
    kept: list[tuple[Source, str, int]] = []
    seen: set[tuple] = set()
    for cand in tok.cands:
        src = cand[0]
        if holders[src.record] == 1:
            shared = min(len(tok.words & src.words), WORD_CAP)
            key = (
                tok.rec_bits[src.record],
                shared,
                src.artefact,
                src.col,
                src.series,
                cand[1],
                cand[2],
            )
            if key in seen:
                continue
            seen.add(key)
        kept.append(cand)
    tok.cands = kept
    live = {c[0].record for c in kept}
    tok.rec_bits = {rec: bits for rec, bits in tok.rec_bits.items() if rec in live}


def solve(part: list[list[Token]], index: SourceIndex, holders: dict[str, int] | None) -> None:
    """Decide the tokens of one component, a table or a sentence, given as its units."""
    members = [tok for unit in part for tok in unit]
    for tok in members:
        if tok.seed:
            tok.rec_bits = {c[0].record: 0.0 for c in tok.cands}
        else:
            probe(tok, index)
            if holders is not None:
                collapse_private(tok, holders)
    anchor_tables(members)  # reads candidates and record bits only, never the scores
    for unit in part:
        score_unit(unit)
        for tok in unit:
            if tok.seed and tok.cands:
                accept(
                    tok,
                    Scored(0.0, tok.cands[0], 0.0, 0.0, 0.0, 0.0),
                    "seed equals an artefact integer",
                )
            else:
                decide(tok)
            tok.scored = []
    for tok in members:
        tok.rec_bits = {}


def retry_percent_columns(part: list[list[Token]], index: SourceIndex) -> None:
    """Read the cells of a percent column that matched nothing as written as percentages.

    A cell under a ``%`` header is first read as written, like any other cell, so that no cell
    that matched before can change its artefact. The table is then decided again in a copy in
    which every such column has the x100 route on, and each cell that is still unmatched takes
    the copy's match if the copy found one: a level cell of a row that the percentage cell kept
    from anchoring to its artefact record is matched with it.
    """
    twins: dict[int, Token] = {}
    twin_part: list[list[Token]] = []
    for unit in part:
        twin_unit = []
        for tok in unit:
            twin = copy.copy(tok)
            twin.hint100 = tok.hint100 or tok.column_hint
            twin.cands = seed_candidates(twin, index) if twin.seed else candidates(twin, index)
            twin.status, twin.basis, twin.source, twin.chosen = "unmatched", "", "", None
            twin.anchors, twin.columns, twin.series = [], set(), ""
            twin.scored, twin.rec_bits, twin.by_rec, twin.paired_out = [], {}, None, False
            twins[id(tok)] = twin
            twin_unit.append(twin)
        twin_part.append(twin_unit)
    solve(twin_part, index, None)
    for tok in (t for unit in part for t in unit):
        twin = twins[id(tok)]
        if tok.status != "unmatched":
            continue
        if tok.column_hint:
            tok.cands = twin.cands  # a later repeat of a match reads the candidates it was given
        if twin.status == "matched":
            tok.status, tok.basis, tok.source, tok.chosen = (
                twin.status,
                twin.basis,
                twin.source,
                twin.chosen,
            )


def resolve(tokens: list[Token], index: SourceIndex) -> None:
    units: dict[tuple[str, int, int], list[Token]] = {}
    holders: dict[str, int] = {}  # how many tokens of the document hold each artefact record
    for tok in tokens:
        tok.hint100 = tok.hint100 and not tok.column_hint  # percent columns: see the retry below
        tok.cands = seed_candidates(tok, index) if tok.seed else candidates(tok, index)
        for rec in {c[0].record for c in tok.cands}:
            holders[rec] = holders.get(rec, 0) + 1
        units.setdefault((tok.path, *tok.unit), []).append(tok)
    # A table is decided as a whole (rows and columns anchor each other) and every other sentence
    # on its own, so the record bits and scores of one component are dropped before the next.
    parts: dict[tuple, list[list[Token]]] = {}
    for key, unit in units.items():
        table = next((t.table for t in unit if t.table is not None), None)
        parts.setdefault(key if table is None else ("table", key[0], table), []).append(unit)
    for part in parts.values():
        solve(part, index, holders)
    accept_repeats(tokens)
    for part in parts.values():
        if any(t.column_hint and t.status == "unmatched" for unit in part for t in unit):
            retry_percent_columns(part, index)
    for tok in tokens:
        tok.hint100 = tok.hint100 or tok.column_hint  # as tokenised again: repeats compare on it
    accept_repeats(tokens)  # a repeat of a value that a percent column has just matched


# ---------------------------------------------------------------------------------------------
# Allow lists
# ---------------------------------------------------------------------------------------------


def load_allow(path: Path) -> list[AllowEntry]:
    entries: list[AllowEntry] = []
    if not path.is_file():
        return entries
    for no, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        spec, _, reason = raw.partition("#")
        if not reason.strip():
            raise ValueError(f"{path}:{no}: allow entry without a reason")
        key, _, fragment = spec.partition("|")
        entries.append(AllowEntry(canon(key), fragment.strip().lower(), reason.strip(), no))
    return entries


def apply_allow(tokens: list[Token], entries: list[AllowEntry]) -> None:
    for tok in tokens:
        if tok.status == "matched":
            continue
        for entry in entries:
            same = entry.key == canon(tok.text)
            if same and (not entry.fragment or entry.fragment in tok.line_text.lower()):
                entry.used = True
                tok.allow_line = entry.line
                tok.status = "allowed"
                tok.source = f"allow list line {entry.line}: {entry.reason}"
                break


# ---------------------------------------------------------------------------------------------
# Cases, output and command line
# ---------------------------------------------------------------------------------------------


def case_id_of(folder: str) -> str:
    m = re.match(r"(\d+)", folder)
    return f"case{int(m.group(1)):02d}" if m else folder


def select_cases(root: Path, wanted: list[str] | None, doc: str = "README.md") -> list[Path]:
    base = root / "case_studies"
    folders = sorted(p for p in base.iterdir() if p.is_dir() and (p / doc).is_file())
    if not wanted:
        return folders
    chosen = []
    for want in wanted:
        digits = want.lower().removeprefix("case")
        hits = [
            p
            for p in folders
            if want in (p.name, case_id_of(p.name))
            or (digits.isdigit() and case_id_of(p.name) == f"case{int(digits):02d}")
        ]
        if not hits:
            raise SystemExit(f"readme values check: no case folder matches {want!r}")
        chosen.extend(hits)
    return chosen


def missing_artefacts(root: Path, case_dir: Path, case_id: str) -> list[str]:
    """Artefact locations the checker reads that are absent: the results folder (or one without a
    CSV or JSON file) and the committed notebook."""
    missing = []
    results = root / "results" / case_id
    if not (results.is_dir() and (any(results.rglob("*.csv")) or any(results.rglob("*.json")))):
        missing.append(results.relative_to(root).as_posix())
    notebook = case_dir / "analysis.ipynb"
    if not notebook.is_file():
        missing.append(notebook.relative_to(root).as_posix())
    return missing


def check_case(root: Path, case_dir: Path, allow_dir: Path, doc: str = "README.md") -> CaseResult:
    """Check one case document. The README uses <case>.txt as its allow list and the decision
    memo uses <case>.memo.txt, so a README entry never excuses a memo number."""
    case_id = case_id_of(case_dir.name)
    readme = (case_dir / doc).relative_to(root).as_posix()
    tokens = readme_tokens(case_dir / doc, readme)
    resolve(tokens, SourceIndex(collect_sources(root, case_dir, case_id)))
    suffix = ".txt" if doc == "README.md" else ".memo.txt"
    allow_path = allow_dir / f"{case_id}{suffix}"
    entries = load_allow(allow_path)
    apply_allow(tokens, entries)
    missing = missing_artefacts(root, case_dir, case_id)
    return CaseResult(case_id, readme, tokens, entries, allow_path.as_posix(), missing)


def doc_label(result: CaseResult) -> str:
    """Empty for a README, so its summary line keeps its wording; the file name otherwise."""
    name = Path(result.readme).name
    return "" if name == "README.md" else f" ({name})"


def print_case(result: CaseResult, verbose: bool) -> None:
    for tok in result.tokens:
        if tok.status == "unmatched":
            print(f"{tok.path}:{tok.line}: {tok.text} ({tok.context})")
        elif verbose:
            print(f"{tok.path}:{tok.line}: {tok.text} -> {tok.status} [{tok.basis}] {tok.source}")
    for entry in result.unused:
        print(f"{result.allow_path}:{entry.line}: unused allow entry {entry.key} ({entry.reason})")
    counts = {name: result.count(name) for name in ("matched", "allowed", "unmatched")}
    print(
        f"readme values check: {counts['matched']} matched, {counts['allowed']} allowed, "
        f"{counts['unmatched']} unmatched in {result.case_id}{doc_label(result)}"
    )


def md_cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def write_report(path: Path, results: list[CaseResult]) -> None:
    lines = ["# README values review report", ""]
    for r in results:
        lines += [f"## {r.case_id}: `{r.readme}`", ""]
        lines += [
            f"{len(r.tokens)} tokens: {r.count('matched')} matched, {r.count('allowed')} allowed, "
            f"{r.count('unmatched')} unmatched, {len(r.unused)} unused allow entries.",
            "",
            "| Line | Token | Status | Basis | Source or reason | Context |",
            "|---|---|---|---|---|---|",
        ]
        for t in r.tokens:
            detail = t.source or t.basis
            lines.append(
                f"| {t.line} | `{md_cell(t.text)}` | {t.status} | {md_cell(t.basis)} | "
                f"{md_cell(detail)} | {md_cell(t.context)} |"
            )
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


CLAIMS_HEADER = (
    "case",
    "token",
    "readme_line",
    "source_kind",
    "artefact",
    "locator",
    "status",
    "source_shown",
)


def tsv_field(value: object) -> str:
    return " ".join(str(value).split())


def matched_kind(tok: Token, src: Source) -> str:
    """Kind of artefact place that produced a matched token."""
    if src.artefact.endswith(".ipynb"):
        return "notebook-output"
    if src.artefact.endswith(".json"):
        return "json-key"
    by_series = bool(tok.series) and src.series == tok.series
    by_column = by_series or (src.artefact, src.col) in tok.columns
    return "results-column" if by_column else "csv-cell"


def claim_row(root: Path, result: CaseResult, tok: Token) -> tuple[str, ...]:
    """One claims-map row: where a README token comes from, or why that is not known."""
    head = (result.case_id, tok.text, str(tok.line))
    if tok.status == "allowed":
        allow = Path(result.allow_path).resolve()
        inside = allow.is_relative_to(root)
        shown = allow.relative_to(root).as_posix() if inside else allow.as_posix()
        reason = tok.source.partition(": ")[2]
        return (*head, "allow-list", shown, f"line {tok.allow_line}", "allowed", reason)
    src = tok.chosen
    if tok.status == "matched" and src is not None:
        if not (root / src.artefact).is_file():
            return (*head, "unmatched", src.artefact, src.where, "artefact missing", src.shown)
        kind = matched_kind(tok, src)
        return (*head, kind, src.artefact, src.where, "matched", src.shown)
    if result.missing:
        return (*head, "unmatched", ";".join(result.missing), "", "artefact missing", tok.basis)
    return (*head, "unmatched", "", "", "unmatched", tok.basis)


def claims_rows(root: Path, results: list[CaseResult]) -> list[tuple[str, ...]]:
    return [claim_row(root, r, t) for r in results for t in r.tokens]


def write_claims_map(root: Path, results: list[CaseResult], out: Path | None) -> None:
    lines = ["\t".join(CLAIMS_HEADER)]
    lines += ["\t".join(tsv_field(c) for c in row) for row in claims_rows(root, results)]
    text = "\n".join(lines) + "\n"
    if out is None:
        sys.stdout.write(text)
    else:
        out.write_text(text, encoding="utf-8", newline="")


def build_parser(default_root: Path) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Trace README numbers to committed artefacts.")
    parser.add_argument(
        "--case", action="append", help="case folder, id (case01) or number; repeatable"
    )
    parser.add_argument("--root", type=Path, default=default_root, help="repository root")
    parser.add_argument(
        "--allow-dir", type=Path, help="default: <root>/scripts/readme_values_allow"
    )
    parser.add_argument("--verbose", action="store_true", help="print each match and its artefact")
    parser.add_argument("--write-report", type=Path, help="write a Markdown review table")
    parser.add_argument(
        "--claims-map",
        action="store_true",
        help="emit one TSV row per README number with the artefact place it comes from; "
        "the usual summary goes to stderr",
    )
    parser.add_argument("--out", type=Path, help="with --claims-map: write the TSV here")
    parser.add_argument(
        "--doc",
        choices=("README.md", "decision_memo.md"),
        default="README.md",
        help="case document to check; the memo's allow list is <case>.memo.txt",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    default_root = Path(__file__).resolve().parents[1]
    parser = build_parser(default_root)
    args = parser.parse_args(argv)
    if args.out and not args.claims_map:
        parser.error("--out needs --claims-map")
    root = args.root.resolve()
    allow_dir = args.allow_dir or root / "scripts" / "readme_values_allow"
    try:
        cases = select_cases(root, args.case, args.doc)
        results = [check_case(root, c, allow_dir, args.doc) for c in cases]
    except ValueError as error:
        print(f"readme values check: {error}", file=sys.stderr)
        return 2
    with contextlib.redirect_stdout(sys.stderr) if args.claims_map else contextlib.nullcontext():
        for result in results:
            print_case(result, args.verbose)
    if args.claims_map:
        write_claims_map(root, results, args.out)
    if args.write_report:
        write_report(args.write_report, results)
    failed = any(r.count("unmatched") or r.unused for r in results)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
