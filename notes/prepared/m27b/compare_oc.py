"""M27-B step 5: comparison T1 of CR-47 item (1) (draft v4), levels R, D and F, between a record run and an oc.yml re-run.

Quoted rule (plan-2026-11-09-cases-03-04.md line 117, case-03.md line 189): same keys and rows, exact integers and labels,
floats within the declared tolerance, seed and B equal. CR-47 declares the tolerance; rel and every class list are read from
the frozen file tolerance.json (written once from the record alone by `--freeze`), and the tool STOPs when its own constants differ.
Exit 0 AGREE, 1 DISAGREE, 2 STOP, 3 AGREE with the year manifests not compared.
The guard bypass exists only through the environment variable ABF_COMPARE_SELFTEST=1 (set by selftest.py); every verdict line then ends SELFTEST MODE.
ABF_COMPARE_SKIP_PROVENANCE=1 skips guards G1 and G2; the final verdict line then contains "provenance guards skipped", and such a run never counts for a milestone.
CR-55: a units[*].key that differs counts as equal only when the two sidecar specs differ in load_sha256 alone, each key
recomputes exactly from its own sidecar, and the rerun spec with the record's load_sha256 recomputes the record key.
"""
import argparse
import csv
import glob
import hashlib
import json
import math
import os
import re
import sys

import numpy as np
import pandas as pd
from scipy import stats

REL = 2e-9
KEYS = {
    "oc_aa.csv": "series cell L k w delta rho outcome estimator method".split(),
    "oc_effect.csv": "series cell L k w delta rho outcome estimator method".split(),
    "oc_robustness.csv": "series cell L k w delta rho outcome estimator method".split(),
    "oc_truths.csv": "L k w delta rho estimator".split(),
}
EXACT_TEXT = ("series cell L k w delta rho outcome estimator method estimand extension rule_registered rejection_kind "
              "epochs B n_used n_fallback n_no_variance n_undefined n_below_min flag_bias flag_coverage flag_rejection").split()
EXACT_10SIG = "excluded_share coverage rejection ship hold continue".split()
FLOAT_F = ("truth bias bias_mc_se coverage_mc_se rejection_mc_se ship_mc_se hold_mc_se continue_mc_se mean_half_width "
           "mean_qualifying_first mean_qualifying_second coverage_p_exact rejection_p_exact").split()
TRUTH_F = "truth ref_tau_0 ref_tau_p ref_tau_1 gap".split()
BH = ["coverage_q_bh", "rejection_q_bh"]
DECISIONS = "covers reject status branch nq_first nq_second".split()
META_EXACT = "case oc_seed replicates grid settings epochs abforensics_version code_sha256 source_sha256".split()
R_REQUIRED = ("unit role grid seed replicates exact_replicates resamples min_qualifying series_seed "
              "abforensics_version code_sha256").split()
R_PRINTED = ["library_versions", "load_sha256", "baseline_sha256"]
META_PRINTED = ["library_versions", "run.machine", "run.python", "run.seconds", "run.jobs", "run.units", "complete", "only"]
META_ENTRY = ["series", "source"]
META_MAPS = ["series_seed", "slices", "units"]
META_SUMS = ["tables", "flags"]
SELFTEST = os.environ.get("ABF_COMPARE_SELFTEST") == "1"
SFX = ": SELFTEST MODE" if SELFTEST else ""
TABLES = ["oc_aa.csv", "oc_effect.csv", "oc_robustness.csv", "oc_truths.csv"]


class Stop(Exception):
    pass


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def parts_of(folder):
    out = {}
    for f in sorted(glob.glob(os.path.join(folder, "parts", "*.parquet"))):
        m = re.match(r"(.+)_([0-9a-f]{16})\.parquet$", os.path.basename(f))
        if m:
            if m.group(1) in out:
                raise Stop(f"two parts files for unit {m.group(1)} in {folder}")
            out[m.group(1)] = (m.group(2), f)
    return out


def only_label(units, rec_units):
    """The --only label of a set of units: L<n> for one 2019 unit, robustness for every non-2019 unit, all for every unit; else None."""
    if len(units) == 1 and re.fullmatch(r"opsd_2019_L[0-9]+", next(iter(units))):
        return next(iter(units)).split("_")[-1]
    if units == set(rec_units):
        return "all"
    if units == {u for u in rec_units if not u.startswith("opsd_2019_")}:
        return "robustness"
    return None


def provenance_guard(d, m, rec_meta, rec_sha, rec_parts, unit):
    """G2 (the folder is a fresh run) then G1 (its meta names the units it holds); a failure is a STOP."""
    if sha(os.path.join(d, "oc_meta.json")) == rec_sha or m.get("run") == rec_meta.get("run"):
        raise Stop(f"provenance: {d}/oc_meta.json repeats the record oc_meta.json or its run block, so it is not a fresh run")
    have = set(parts_of(d))
    label = only_label(have, set(rec_parts))
    if label is None or set(m.get("units", {})) != have or m.get("only") != label or (unit != "all" and m.get("only") != unit):
        raise Stop(f"provenance: {d}/oc_meta.json only={m.get('only')!r} units={sorted(m.get('units', {}))} but its parts files "
                   f"are {sorted(have)} (label {label!r}) and --unit is {unit!r}")


def freeze(record, out):
    units = {}
    for name, (key, f) in parts_of(record).items():
        d = pd.read_parquet(f, columns=["estimate", "half_width"])
        units[name] = {}
        for c in ("estimate", "half_width"):
            v = np.abs(d[c].to_numpy(dtype=float))
            v = v[np.isfinite(v)]
            units[name][c] = float(np.median(v)) if len(v) else 0.0
    obj = {
        "id": "T1 of CR-47 item (1)", "rel": REL, "frozen_from": "record only: " + record,
        "scale_rules": {
            "estimate,half_width": "s = per-unit median absolute value in the record (fmax semantics)",
            "bias": "s = max(|truth|, bias_mc_se * sqrt(n_used))",
            "gap": "s = max(|truth|, |ref_tau_0|, |ref_tau_p|, |ref_tau_1|) of the row",
            "p_exact,q_bh": "s = 1", "other class F": "s = 0"},
        "classes": {"exact_text": EXACT_TEXT, "exact_10_significant_digits": EXACT_10SIG, "float_F": FLOAT_F,
                    "truths_float_F": TRUTH_F, "bh_recomputed": BH, "decisions": DECISIONS},
        "keys": KEYS, "meta_exact": META_EXACT, "meta_printed": META_PRINTED, "meta_entry": META_ENTRY,
        "meta_maps": META_MAPS, "meta_sums": META_SUMS, "units": units,
        "level_r_required": R_REQUIRED, "level_r_printed": R_PRINTED,
        "record_sha256": {
            "parts_parquet": {n: sha(f) for n, (k, f) in sorted(parts_of(record).items())},
            "parts_json": {n: sha(f[:-8] + ".json") for n, (k, f) in sorted(parts_of(record).items())},
            "tables": {t: sha(os.path.join(record, t)) for t in TABLES + ["oc_meta.json"]},
        },
    }
    text = json.dumps(obj, indent=2, sort_keys=True) + "\n"
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    print(f"FROZEN {out} units={len(units)} sha256={sha(out)}")


def read_table(path):
    if not os.path.exists(path):
        return None
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def num(s):
    return np.array([float(x) if x != "" else np.nan for x in s], dtype=float)


def unit_of(df, name):
    if name == "oc_truths.csv":
        return None
    return (df["series"] + "_L" + df["L"]).to_numpy()


def within(a, b, s):
    """|a-b| <= REL * max(|a|,|b|,s) with fmax semantics; NaN agrees only with NaN. Returns ok mask and share of tolerance."""
    na, nb = np.isnan(a), np.isnan(b)
    scale = np.fmax(np.fmax(np.abs(a), np.abs(b)), s)
    scale = np.where(np.isnan(scale), 0.0, scale)
    diff = np.where(na | nb, 0.0, np.abs(a - b))
    tol = REL * scale
    ok = (na & nb) | (~na & ~nb & (diff <= tol))
    with np.errstate(divide="ignore", invalid="ignore"):
        share = np.where(na | nb, 0.0, np.where(tol > 0, diff / tol, np.where(diff > 0, np.inf, 0.0)))
    return ok, share


def bind_constants(tol, path):
    """STOP when a constant of this code differs from the frozen file; otherwise take every value from the file."""
    code = {"rel": REL, "keys": KEYS, "meta_exact": META_EXACT, "meta_printed": META_PRINTED, "meta_entry": META_ENTRY,
            "meta_maps": META_MAPS, "meta_sums": META_SUMS, "level_r_required": R_REQUIRED, "level_r_printed": R_PRINTED,
            "classes": {"exact_text": EXACT_TEXT, "exact_10_significant_digits": EXACT_10SIG, "float_F": FLOAT_F,
                        "truths_float_F": TRUTH_F, "bh_recomputed": BH, "decisions": DECISIONS}}
    for k, v in code.items():
        if json.loads(json.dumps(v)) != tol.get(k):
            raise Stop(f"constant {k!r} of the code differs from {path}")
    g = globals()
    g["REL"], g["KEYS"] = tol["rel"], tol["keys"]
    g["META_EXACT"], g["META_PRINTED"] = tol["meta_exact"], tol["meta_printed"]
    g["META_ENTRY"], g["META_MAPS"], g["META_SUMS"] = tol["meta_entry"], tol["meta_maps"], tol["meta_sums"]
    g["R_REQUIRED"], g["R_PRINTED"] = tol["level_r_required"], tol["level_r_printed"]
    c = tol["classes"]
    g["EXACT_TEXT"], g["EXACT_10SIG"], g["FLOAT_F"] = c["exact_text"], c["exact_10_significant_digits"], c["float_F"]
    g["TRUTH_F"], g["BH"], g["DECISIONS"] = c["truths_float_F"], c["bh_recomputed"], c["decisions"]


def check_meta_keys(m, who):
    known = set(META_EXACT) | set(META_ENTRY) | set(META_MAPS) | set(META_SUMS) | {p.split(".")[0] for p in META_PRINTED}
    extra = sorted(set(m) - known)
    if extra:
        raise Stop(f"unclassified meta key(s) {extra} in {who}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--record")
    ap.add_argument("--rerun", nargs="+")
    ap.add_argument("--unit", default="all")
    ap.add_argument("--tolerance", default="notes/prepared/m27b/tolerance.json")
    ap.add_argument("--rerun-manifests")
    ap.add_argument("--record-manifests", default="data/manifests")
    ap.add_argument("--freeze")
    ap.add_argument("--rerun-logs", nargs="*", default=[])
    a = ap.parse_args()
    if a.freeze:
        return freeze(a.record, a.freeze) or 0
    tol = json.load(open(a.tolerance, encoding="utf-8"))
    bind_constants(tol, a.tolerance)
    print(f"tolerance file {a.tolerance} sha256={sha(a.tolerance)} rel={tol['rel']}")
    fails = []

    def bad(msg):
        fails.append(msg)
        print("DISAGREE " + msg)

    rec_parts = parts_of(a.record)

    def spec_key(spec):
        return hashlib.sha256(json.dumps(spec, sort_keys=True).encode("utf-8")).hexdigest()

    def load_only(d, name, rr_key, rec_key):
        """CR-55: True when the unit's two sidecar specs differ in load_sha256 alone and every key recomputes exactly."""
        rp, wp = rec_parts.get(name), parts_of(d).get(name)
        if rp is None or wp is None:
            return False
        s1 = json.load(open(rp[1][:-8] + ".json", encoding="utf-8"))
        s2 = json.load(open(wp[1][:-8] + ".json", encoding="utf-8"))
        s1.pop("run", None)
        s2.pop("run", None)
        if sorted(q for q in set(s1) | set(s2) if s1.get(q) != s2.get(q)) != ["load_sha256"]:
            return False
        if spec_key(s1) != rec_key or spec_key(s2) != rr_key:
            return False
        return spec_key({**s2, "load_sha256": s1["load_sha256"]}) == rec_key

    rr_parts = {}
    for d in a.rerun:
        for k, v in parts_of(d).items():
            if k in rr_parts:
                raise Stop(f"unit {k} appears in two rerun folders")
            rr_parts[k] = v
    if not rr_parts:
        raise Stop("no parts files in the rerun folders")
    sel = {"all": None, "robustness": lambda u: not u.startswith("opsd_2019_")}.get(a.unit, "L")
    if sel == "L":
        want = a.unit
        sel = lambda u: u == f"opsd_2019_{want}"  # noqa: E731
    allowed = sorted(u for u in rr_parts if sel is None or sel(u))
    if not allowed:
        raise Stop(f"no rerun unit matches --unit {a.unit}")
    missing = [u for u in allowed if u not in rec_parts]
    if missing:
        raise Stop(f"units in the rerun and not in the record: {missing}")
    print(f"units compared ({len(allowed)}): {' '.join(allowed)}")
    claimed_L = {u.split("_L")[1] for u in allowed if u.startswith("opsd_2019_")}  # before the guard drops units (G4)

    frozen = tol["record_sha256"]
    for n, (k, f) in rec_parts.items():
        if sha(f) != frozen["parts_parquet"].get(n) or sha(f[:-8] + ".json") != frozen["parts_json"].get(n):
            raise Stop(f"record parts of {n} differ from the sha256 frozen in {a.tolerance}")
    for t, h in frozen["tables"].items():
        if sha(os.path.join(a.record, t)) != h:
            raise Stop(f"record {t} differs from the sha256 frozen in {a.tolerance}")
    print(f"record hashes: {len(rec_parts)} parquet, {len(rec_parts)} json, {len(frozen['tables'])} tables equal the frozen values")

    # guard: a unit counts only from a non-Windows machine and with no "cached" line in its run log
    logs = []
    for lf in a.rerun_logs:
        logs += open(lf, encoding="utf-8", errors="replace").read().splitlines()
    counted = []
    if SELFTEST:
        print("SELFTEST MODE: Windows and cached-unit guard skipped")
    elif not a.rerun_logs:
        print("DISAGREE guard: no --rerun-logs given, the cached-unit guard cannot be applied")
        fails.append("guard: no run log")
    for u in allowed:
        side2 = json.load(open(rr_parts[u][1][:-8] + ".json", encoding="utf-8"))
        machine = str(side2.get("run", {}).get("machine", ""))
        cached = [l for l in logs if re.search(rf"case03: {re.escape(u)} cached", l)]
        if SELFTEST or (a.rerun_logs and not machine.startswith("Windows") and not cached):
            counted.append(u)
        elif a.rerun_logs:
            bad(f"guard {u}: not counted (run.machine={machine!r}, cached lines={len(cached)})")
    allowed = counted
    full = len(allowed) == len(rec_parts) and a.unit == "all"
    # LEVEL R: units paired by name; required sidecar items equal; derived digests printed
    for u in allowed:
        s1 = json.load(open(rec_parts[u][1][:-8] + ".json", encoding="utf-8"))
        s2 = json.load(open(rr_parts[u][1][:-8] + ".json", encoding="utf-8"))
        diffs = [k for k in tol["level_r_required"] if s1.get(k) != s2.get(k)]
        if diffs:
            bad(f"R {u}: provenance differs in {diffs}: " + "; ".join(
                f"{k} record={json.dumps(s1.get(k))[:60]} rerun={json.dumps(s2.get(k))[:60]}" for k in diffs))
        else:
            print(f"R {u}: {len(tol['level_r_required'])} required sidecar items equal (file keys {rec_parts[u][0]} / {rr_parts[u][0]})")
        for k in tol["level_r_printed"]:
            print(f"R printed {u} {k}: {'equal' if s1.get(k) == s2.get(k) else 'DIFFERENT'} record={json.dumps(s1.get(k))[:90]} "
                  f"rerun={json.dumps(s2.get(k))[:90]}")
    if a.rerun_manifests:
        for f in sorted(glob.glob(os.path.join(a.record_manifests, "case03_*.json"))):
            g = os.path.join(a.rerun_manifests, os.path.basename(f))
            if not os.path.exists(g):
                bad(f"R manifest {os.path.basename(f)} missing in the rerun folder")
            elif json.load(open(f, encoding="utf-8")) != json.load(open(g, encoding="utf-8")):
                bad(f"R manifest {os.path.basename(f)} differs")
            else:
                print(f"R manifest {os.path.basename(f)} equal")
    else:
        print("R manifests: not compared (no --rerun-manifests)")

    # meta, each run against the record; union and sums over the runs
    rec_meta = json.load(open(os.path.join(a.record, "oc_meta.json"), encoding="utf-8"))
    runs = [(d, json.load(open(os.path.join(d, "oc_meta.json"), encoding="utf-8"))) for d in a.rerun]
    check_meta_keys(rec_meta, "the record oc_meta.json")
    for d, m in runs:
        check_meta_keys(m, f"{d}/oc_meta.json")
    skipped = os.environ.get("ABF_COMPARE_SKIP_PROVENANCE") == "1"
    sfx = (": provenance guards skipped" if skipped else "") + SFX
    if skipped:
        print("provenance guards skipped")
    else:
        rec_meta_sha = sha(os.path.join(a.record, "oc_meta.json"))
        for d, m in runs:
            provenance_guard(d, m, rec_meta, rec_meta_sha, rec_parts, a.unit)

    def get(x, path):
        for p in path.split("."):
            x = x.get(p, {}) if isinstance(x, dict) else {}
        return x

    for d, m in runs:
        for k in tol["meta_exact"]:
            if rec_meta.get(k) != m.get(k):
                bad(f"META {d}: {k} differs: record={json.dumps(rec_meta.get(k))[:80]} rerun={json.dumps(m.get(k))[:80]}")
        for k in META_ENTRY:
            extra = sorted(set(m.get(k, [])) - set(rec_meta.get(k, [])))
            if extra:
                bad(f"META {d}: {k} has entries not in the record: {extra}")
        for k in META_MAPS:
            for name, v in m.get(k, {}).items():
                r = rec_meta.get(k, {}).get(name, "<absent>")
                if k == "units":
                    v, r = ({q: v.get(q) for q in ("key", "replicates")}, {q: r.get(q) for q in ("key", "replicates")} if isinstance(r, dict) else r)
                    if v != r and isinstance(r, dict) and v["replicates"] == r["replicates"] and load_only(d, name, v["key"], r["key"]):
                        print(f"META {d}: units[{name}] key differs only through load_sha256; both keys recomputed exactly (CR-55)")
                        continue
                if v != r:
                    bad(f"META {d}: {k}[{name}] differs from the record")
        for k in tol["meta_printed"]:
            print(f"META printed {d} {k}: record={json.dumps(get(rec_meta, k))[:120]} rerun={json.dumps(get(m, k))[:120]}")
    if full:
        for k in META_ENTRY:
            if set().union(*[set(m.get(k, [])) for _, m in runs]) != set(rec_meta[k]):
                bad(f"META union of {k} over the runs differs from the record")
        for k in META_MAPS:
            if set().union(*[set(m.get(k, {})) for _, m in runs]) != set(rec_meta[k]):
                bad(f"META union of {k} over the runs differs from the record")
        for t, v in rec_meta["tables"].items():
            sm = sum(m["tables"].get(t, 0) for _, m in runs)
            if sm != v:
                bad(f"META tables[{t}] sum over the runs {sm} vs record {v}")
        for t, v in rec_meta["flags"].items():
            for q in ("tests", "flagged"):
                sm = sum(m["flags"][t][q] for _, m in runs)
                if sm != v[q]:
                    bad(f"META flags[{t}].{q} sum over the runs {sm} vs record {v[q]}")
            ok, share = within(np.array([sum(m["flags"][t]["expected_false_flags_if_nominal"] for _, m in runs)]),
                               np.array([v["expected_false_flags_if_nominal"]]), 0.0)
            print(f"META flags[{t}].expected_false_flags_if_nominal summed: {share[0]:.4g} of tolerance")
            if not ok.all():
                bad(f"META flags[{t}].expected_false_flags_if_nominal sum outside tolerance")
    else:
        print("META unions and sums: not compared (partial rerun)")
    versions_differ = any(m.get("library_versions") != rec_meta.get("library_versions") for _, m in runs)

    # LEVEL D and F on the parts files
    worst = {}
    for u in allowed:
        r = pd.read_parquet(rec_parts[u][1]).sort_values(["replicate", "key"], ignore_index=True)
        n = pd.read_parquet(rr_parts[u][1]).sort_values(["replicate", "key"], ignore_index=True)
        if len(r) != len(n) or not (r[["replicate", "key"]].to_numpy() == n[["replicate", "key"]].to_numpy()).all():
            bad(f"D {u}: (replicate, key) sets differ: record {len(r)} rows, rerun {len(n)} rows")
            continue
        nd = 0
        for c in DECISIONS:
            ne = np.nonzero(r[c].to_numpy() != n[c].to_numpy())[0]
            nd += len(ne)
            if len(ne):
                ex = [(int(r.replicate[i]), int(r.key[i]), int(r[c][i]), int(n[c][i])) for i in ne[:5]]
                bad(f"D {u}: {c} differs in {len(ne)} (replicate,key) rows; first (replicate, key, record, rerun): {ex}")
        if not nd:
            print(f"D {u}: {len(r)} (replicate,key) rows, six decision fields equal")
        for c in ("estimate", "half_width"):
            s = tol["units"][u][c]
            ok, share = within(r[c].to_numpy(), n[c].to_numpy(), s)
            worst[(u, "parts." + c)] = float(share.max())
            if not ok.all():
                i = int(np.nonzero(~ok)[0][0])
                bad(f"F {u}: {c} outside tolerance in {int((~ok).sum())} rows; first replicate {int(r.replicate[i])} "
                    f"key {int(r.key[i])}: record {r[c][i]!r} rerun {n[c][i]!r} (scale s={s:.6g})")
            else:
                print(f"F {u}: {c} max deviation {share.max():.4g} of tolerance (s={s:.6g})")

    # written tables
    tabs_rr = {}
    for name in TABLES:
        frames = [t for t in (read_table(os.path.join(d, name)) for d in a.rerun) if t is not None]
        tabs_rr[name] = pd.concat(frames, ignore_index=True) if frames else None
    main_L = {u.split("_L")[1] for u in allowed if u.startswith("opsd_2019_")}
    for name in TABLES:
        rec = read_table(os.path.join(a.record, name))
        rr = tabs_rr[name]
        if rec is None or rr is None:
            raise Stop(f"{name} missing in the record or the rerun")
        known = set(KEYS[name]) | set(EXACT_TEXT) | set(EXACT_10SIG) | set(FLOAT_F) | set(TRUTH_F) | set(BH)
        for who, t in (("record", rec), ("rerun", rr)):
            extra = [c for c in t.columns if c not in known]
            if extra:
                raise Stop(f"unclassified column(s) {extra} in {name} ({who})")
        if list(rec.columns) != list(rr.columns):
            bad(f"T {name}: column lists differ")
            continue
        k = KEYS[name]
        for who, t in (("record", rec), ("rerun", rr)):
            if t.duplicated(k).any():
                raise Stop(f"duplicate keys in {name} ({who}): {t[t.duplicated(k, keep=False)][k].head(3).values.tolist()}")
        if name == "oc_truths.csv":
            rec_L = {u.split("_L")[1] for u in rec_parts}
            stray = sorted(set(rr["L"]) - rec_L)
            if stray:
                bad(f"T {name}: rerun rows with L {stray} not in any record unit")
            outside = sorted((set(rr["L"]) & rec_L) - claimed_L)
            if outside:
                bad(f"T {name}: rerun rows with L {outside} outside the compared units")
            rec, rr = rec[rec["L"].isin(main_L)], rr[rr["L"].isin(main_L)]
        else:
            keepr, keepn = np.isin(unit_of(rec, name), allowed), np.isin(unit_of(rr, name), allowed)
            stray = sorted(set(unit_of(rr, name)[~keepn]) - set(rr_parts))
            if stray:
                bad(f"T {name}: rerun rows of units with no parts file: {stray}")
            rec, rr = rec[keepr], rr[keepn]
        m = rec.merge(rr, on=k, how="outer", suffixes=("_r", "_n"), indicator=True)
        lo, ro = m[m["_merge"] == "left_only"], m[m["_merge"] == "right_only"]
        if len(lo) or len(ro):
            bad(f"T {name}: {len(lo)} record rows missing in the rerun (first {lo[k].head(2).values.tolist()}), "
                f"{len(ro)} rerun rows not in the record (first {ro[k].head(2).values.tolist()})")
        m = m[m["_merge"] == "both"].reset_index(drop=True)
        print(f"T {name}: {len(m)} rows matched on key {','.join(k)}")
        for c in [c for c in rec.columns if c not in k]:
            x, y = m[c + "_r"], m[c + "_n"]
            if c in EXACT_TEXT or c in EXACT_10SIG:
                ne = np.nonzero((x != y).to_numpy())[0]
                if len(ne):
                    bad(f"T {name}.{c}: {len(ne)} rows differ as written; first key {m.loc[ne[0], k].tolist()}: "
                        f"record {x[ne[0]]!r} rerun {y[ne[0]]!r}")
            elif c in FLOAT_F or c in TRUTH_F:
                A, B = num(x), num(y)
                if c == "bias":
                    s = np.fmax(np.abs(num(m["truth_r"])), num(m["bias_mc_se_r"]) * np.sqrt(num(m["n_used_r"])))
                elif c == "gap":
                    s = np.fmax.reduce([np.abs(num(m[q + "_r"])) for q in ("truth", "ref_tau_0", "ref_tau_p", "ref_tau_1")])
                elif c.endswith("p_exact"):
                    s = 1.0
                else:
                    s = 0.0
                ok, share = within(A, B, s)
                worst[(name, c)] = float(share.max()) if len(share) else 0.0
                if not ok.all():
                    i = int(np.nonzero(~ok)[0][0])
                    bad(f"T {name}.{c}: {int((~ok).sum())} rows outside tolerance; first key {m.loc[i, k].tolist()}: "
                        f"record {x[i]!r} rerun {y[i]!r}")
        # q-values
        if name != "oc_truths.csv":
            if full:
                tab = tabs_rr[name]
                p = np.concatenate([num(tab[n + "_p_exact"]) for n in ("coverage", "rejection")])
                q = np.full(p.shape, np.nan)
                h = np.isfinite(p)
                if h.any():
                    q[h] = stats.false_discovery_control(p[h], method="bh")
                recfull = read_table(os.path.join(a.record, name))
                for i, n in enumerate(("coverage", "rejection")):
                    qn = pd.Series(q[i * len(tab):(i + 1) * len(tab)])
                    t2 = tab[KEYS[name]].copy()
                    t2["qn"] = qn.to_numpy()
                    mm = recfull[KEYS[name] + [n + "_q_bh"]].merge(t2, on=KEYS[name], how="outer")
                    ok, share = within(num(mm[n + "_q_bh"]), mm["qn"].to_numpy(dtype=float), 1.0)
                    print(f"T {name}.{n}_q_bh recomputed from rerun p-values: max deviation {share.max():.4g} of tolerance")
                    if not ok.all():
                        bad(f"T {name}.{n}_q_bh: {int((~ok).sum())} rows outside tolerance after recomputation")
            else:
                print(f"T {name}.q_bh: not compared (rerun covers {len(allowed)} of {len(rec_parts)} units; "
                      "recomputed only over the concatenated seven runs)")
    for (u, c), v in sorted(worst.items()):
        print(f"MAXDEV {u} {c} {v:.4g}")
    for u in allowed:
        mine = [f for f in fails if re.search(rf"(?<![A-Za-z0-9_]){re.escape(u)}(?![A-Za-z0-9_])", f)]
        print("VERDICT " + json.dumps({"unit": u, "verdict": "DISAGREE" if mine else "AGREE", "findings": len(mine)}))
    if fails:
        if versions_differ:
            print("library versions differ between record and rerun (see META printed)")
        print(f"DISAGREE ({len(fails)} findings){sfx}")
        return 1
    if not a.rerun_manifests:
        print(f"AGREE (manifests not compared){sfx}")
        return 3
    print(f"AGREE{sfx}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Stop as e:
        print(f"STOP: {e}{SFX}")
        sys.exit(2)
