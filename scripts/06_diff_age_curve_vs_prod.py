#!/usr/bin/env python3
"""Diff data/derived/age_curve.csv against a prod dump of sf_premium_age_factor.

Why this exists: 01_build_age_curve.py reads the seed CSV in zorro-ts. The
audit script (05_audit_source_vs_curve.py) then attributes any per-age
disagreement to "carriers' filed CMS rates diverge from prod's curve". That
attribution is only valid if our derived curve actually matches what's loaded
in the prod database. Curves drift (state overrides updated, hotfix patches,
seed CSV edited post-deploy). This diff catches that drift.

Usage:

    # 1. Dump prod's sf_premium_age_factor to CSV. From a psql session
    #    connected to whichever DB you consider authoritative:
    #
    #    \copy (
    #        SELECT state_code, age, premium_factor
    #        FROM sf_premium_age_factor
    #        ORDER BY state_code, age
    #    ) TO 'prod_age_factor.csv' WITH CSV HEADER
    #
    #    (or via shell:)
    #    psql "$DATABASE_URL" -c "\\copy (SELECT state_code, age, premium_factor \
    #        FROM sf_premium_age_factor ORDER BY state_code, age) \
    #        TO 'prod_age_factor.csv' WITH CSV HEADER"
    #
    # 2. Run this:
    #    python3 scripts/06_diff_age_curve_vs_prod.py path/to/prod_age_factor.csv

The dump must have at minimum the columns `state_code`, `age`, and one of
`premium_factor` / `premium_coef`. Extra columns are ignored.

Decimal-exact comparison; any non-zero diff is real, not float drift.
"""

from __future__ import annotations

import csv
import sys
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OURS_PATH = ROOT / "data" / "derived" / "age_curve.csv"


def load_ours() -> dict[tuple[str, int], Decimal]:
    out: dict[tuple[str, int], Decimal] = {}
    with OURS_PATH.open() as fh:
        for row in csv.DictReader(fh):
            out[(row["state"].strip(), int(row["age"]))] = Decimal(row["factor"])
    return out


def load_prod(path: Path) -> dict[tuple[str, int], Decimal]:
    out: dict[tuple[str, int], Decimal] = {}
    with path.open() as fh:
        reader = csv.DictReader(fh)
        cols = {c.lower(): c for c in (reader.fieldnames or [])}
        try:
            state_col = cols["state_code"]
        except KeyError:
            raise SystemExit(f"prod dump missing 'state_code' column: cols={list(cols)}")
        try:
            age_col = cols["age"]
        except KeyError:
            raise SystemExit(f"prod dump missing 'age' column: cols={list(cols)}")
        # accept either premium_factor or premium_coef
        if "premium_factor" in cols:
            factor_col = cols["premium_factor"]
        elif "premium_coef" in cols:
            factor_col = cols["premium_coef"]
        else:
            raise SystemExit(
                f"prod dump missing 'premium_factor'/'premium_coef' column: cols={list(cols)}"
            )

        for row in reader:
            try:
                state = row[state_col].strip()
                age = int(row[age_col])
                factor = Decimal(row[factor_col])
            except (KeyError, ValueError, TypeError) as e:
                print(f"WARN: skipping bad row {row!r}: {e}", file=sys.stderr)
                continue
            out[(state, age)] = factor
    return out


def main() -> None:
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        raise SystemExit(2)

    prod_path = Path(sys.argv[1])
    if not prod_path.exists():
        raise SystemExit(f"prod dump not found: {prod_path}")

    ours = load_ours()
    prod = load_prod(prod_path)

    ours_keys = set(ours)
    prod_keys = set(prod)
    only_ours = ours_keys - prod_keys
    only_prod = prod_keys - ours_keys
    both = ours_keys & prod_keys

    mismatches: list[tuple[str, int, Decimal, Decimal, Decimal]] = []
    # (state, age, ours, prod, diff_ours_minus_prod)
    for k in both:
        if ours[k] != prod[k]:
            mismatches.append((k[0], k[1], ours[k], prod[k], ours[k] - prod[k]))

    # ---- per-state summary ----
    state_stat: dict[str, dict[str, int]] = defaultdict(lambda: {"both": 0, "match": 0, "diff": 0})
    for k in both:
        s = k[0]
        state_stat[s]["both"] += 1
        if ours[k] == prod[k]:
            state_stat[s]["match"] += 1
        else:
            state_stat[s]["diff"] += 1

    print("=" * 78)
    print("Diff: data/derived/age_curve.csv  vs.  prod sf_premium_age_factor")
    print(f"  ours: {OURS_PATH}")
    print(f"  prod: {prod_path}")
    print("=" * 78)
    print()
    print("Coverage:")
    print(f"  ours total keys           : {len(ours_keys)}")
    print(f"  prod total keys           : {len(prod_keys)}")
    print(f"  intersection              : {len(both)}")
    print(f"  only in ours              : {len(only_ours)}")
    print(f"  only in prod              : {len(only_prod)}")
    print()
    print("Value comparison (intersection only):")
    print(f"  exact match               : {len(both) - len(mismatches)}")
    print(f"  decimal mismatch          : {len(mismatches)}")
    if both:
        pct = 100.0 * (len(both) - len(mismatches)) / len(both)
        print(f"  exact-match %             : {pct:.4f}%")
    print()

    if only_ours:
        print(f"--- keys ONLY in ours ({len(only_ours)} — sample 20) ---")
        for k in sorted(only_ours)[:20]:
            print(f"  {k[0]}, age={k[1]}, factor={ours[k]}")
        print()

    if only_prod:
        print(f"--- keys ONLY in prod ({len(only_prod)} — sample 20) ---")
        for k in sorted(only_prod)[:20]:
            print(f"  {k[0]}, age={k[1]}, factor={prod[k]}")
        print()

    if mismatches:
        # Group mismatches by state for the per-state breakdown
        states_with_diff = sorted({s for s, *_ in mismatches})
        print(f"--- per-state breakdown ({len(states_with_diff)} states with mismatches) ---")
        print(f"{'state':<6} {'both':>6} {'match':>6} {'diff':>6} {'diff%':>8}")
        for s in sorted(state_stat, key=lambda x: (-state_stat[x]["diff"], x)):
            st = state_stat[s]
            if st["diff"] == 0:
                continue
            pct = 100.0 * st["diff"] / st["both"]
            print(f"{s:<6} {st['both']:>6} {st['match']:>6} {st['diff']:>6} {pct:>7.2f}%")
        print()

        # Largest absolute diffs
        mismatches_sorted = sorted(mismatches, key=lambda t: -abs(t[4]))
        print(f"--- top-30 largest |ours - prod| ---")
        print(f"{'state':<6} {'age':>4} {'ours':>20} {'prod':>20} {'diff':>20}")
        for s, a, ours_v, prod_v, d in mismatches_sorted[:30]:
            print(f"{s:<6} {a:>4} {str(ours_v):>20} {str(prod_v):>20} {str(d):>20}")
        print()

    if not mismatches and not only_ours and not only_prod:
        print("VERDICT: identical. Our derived curve matches prod sf_premium_age_factor exactly.")
    elif not mismatches:
        print("VERDICT: values match for every shared key, but coverage differs (see above).")
    else:
        print("VERDICT: value mismatches found. The audit's 'meaningful disagreement' bucket is")
        print("partially attributable to curve drift between the seed CSV and prod's loaded table.")


if __name__ == "__main__":
    main()
