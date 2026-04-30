#!/usr/bin/env python3
"""Correctness checks on phase-1 derived CSVs (pandas / numpy version).

Streams the large CSVs in chunks; uses vectorised arithmetic with numpy.
Floats round-trip from the Decimal-exact strings with sub-ULP error, so
comparisons use np.isclose(rtol=1e-9, atol=1e-6) -- well below cents-level
tolerance for monthly premiums.

Invariants verified:

  (A) age_curve: every state has exactly one row per age 0..64; factor[21] = 1
      in every state.
  (B) denormalized: PK (plan_id, fips, zip, plan_year) is unique.
  (C) col_per_age: PK unique; PK set == denormalized PK set; every age_N cell
      ~= denorm.base_premium * age_curve[state, N].
  (D) row_per_age: row count == denorm * 65; (PK, age) unique; every PK has
      all ages 0..64; base_premium ~= denorm.base_premium * age_curve[state, age].
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
from tqdm import tqdm

ROOT = Path(__file__).resolve().parent.parent
DERIVED = ROOT / "data" / "derived"
CURVE = DERIVED / "age_curve.csv"
DENORM = DERIVED / "denormalized.csv"
ROW = DERIVED / "row_per_age.csv"
COL = DERIVED / "col_per_age.csv"

MIN_AGE, MAX_AGE = 0, 64
N_AGES = MAX_AGE - MIN_AGE + 1
AGE_COLS = [f"age_{a}" for a in range(MIN_AGE, MAX_AGE + 1)]
FACTOR_COLS = [f"factor_age_{a}" for a in range(MIN_AGE, MAX_AGE + 1)]
ALL_AGES_MASK = (1 << N_AGES) - 1

PK_COLS = ["plan_id", "fips_code", "zip_code", "plan_year"]

COL_CHUNK = 500_000
ROW_CHUNK = 2_000_000

# Premiums are O($10-$10000); the underlying Decimal product has at most 5
# fractional digits, which round-trips through float64 with <<1 ULP error.
RTOL = 1e-9
ATOL = 1e-6


def fail(msg: str) -> None:
    print(f"FAIL: {msg}", file=sys.stderr)
    sys.exit(1)


def ok(msg: str) -> None:
    print(f"  OK  {msg}")


def check_age_curve() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Returns (long-form curve df: state/age/factor, wide-form curve df: state/factor_age_*)."""
    print("[A] age_curve invariants")
    df = pd.read_csv(CURVE, dtype={"state": "string", "age": "int32"})
    df["factor"] = df["factor"].astype("float64")

    if df.duplicated(subset=["state", "age"]).any():
        fail("duplicate (state, age) rows in age_curve")

    counts = df.groupby("state")["age"].nunique()
    if (counts != N_AGES).any():
        bad = counts[counts != N_AGES].index.tolist()[:5]
        fail(f"states with != 65 distinct ages: {bad}")
    if df["age"].min() != MIN_AGE or df["age"].max() != MAX_AGE:
        fail(f"age range out of [0,64]: [{df['age'].min()}, {df['age'].max()}]")

    f21 = df[df["age"] == 21].set_index("state")["factor"]
    bad21 = f21[~np.isclose(f21, 1.0, rtol=RTOL, atol=ATOL)]
    if not bad21.empty:
        fail(f"states where factor[21] != 1: {bad21.head().to_dict()}")
    ok(f"{counts.size} states; ages 0..64 in every state; factor[21]=1 in every state")

    wide = df.pivot(index="state", columns="age", values="factor")
    wide.columns = [f"factor_age_{c}" for c in wide.columns]
    wide = wide.reset_index()
    return df, wide


def load_denorm() -> pd.DataFrame:
    print("[B] denormalized PK uniqueness + load")
    df = pd.read_csv(
        DENORM,
        dtype={
            "state_code": "string",
            "fips_code": "int64",
            "zip_code": "int64",
            "plan_id": "string",
            "rating_area": "string",
            "plan_year": "int32",
        },
    )
    df["base_premium"] = df["base_premium"].astype("float64")
    if df.duplicated(subset=PK_COLS).any():
        n = int(df.duplicated(subset=PK_COLS).sum())
        fail(f"denormalized has {n} duplicate PK rows")
    ok(f"denormalized: {len(df):,} unique PKs loaded")
    return df


def check_col_per_age(denorm: pd.DataFrame, curve_wide: pd.DataFrame) -> None:
    print("[C] col_per_age vs denorm * factor (chunked, vectorised)")

    denom_flat = denorm[PK_COLS + ["state_code", "base_premium"]].rename(
        columns={"state_code": "state_code_denorm", "base_premium": "base_premium_denorm"}
    )

    seen_pks: set = set()
    n_rows = 0
    n_bad_cells = 0

    dtype: dict[str, str] = {
        "plan_id": "string",
        "fips_code": "int64",
        "zip_code": "int64",
        "plan_year": "int32",
        "state_code": "string",
        "rating_area": "string",
    }
    for c in AGE_COLS:
        dtype[c] = "float64"

    expected_chunks = max(1, (len(denorm) + COL_CHUNK - 1) // COL_CHUNK)
    pbar = tqdm(
        pd.read_csv(COL, chunksize=COL_CHUNK, dtype=dtype),
        total=expected_chunks,
        desc="col_per_age",
        unit="chunk",
    )
    for chunk in pbar:
        n_rows += len(chunk)

        pk_tuples = list(zip(
            chunk["plan_id"].to_numpy(),
            chunk["fips_code"].to_numpy(),
            chunk["zip_code"].to_numpy(),
            chunk["plan_year"].to_numpy(),
        ))
        pre = len(seen_pks)
        seen_pks.update(pk_tuples)
        if len(seen_pks) - pre != len(chunk):
            fail("duplicate PK detected in col_per_age (within or across chunks)")

        joined = chunk.merge(denom_flat, on=PK_COLS, how="left")
        if joined["base_premium_denorm"].isna().any():
            fail("col_per_age has PKs missing from denormalized")
        if (joined["state_code"] != joined["state_code_denorm"]).any():
            fail("col_per_age.state_code disagrees with denormalized.state_code for some PKs")

        joined = joined.merge(curve_wide, how="left", left_on="state_code_denorm", right_on="state")
        if joined[FACTOR_COLS].isna().any().any():
            fail("col_per_age has states missing from age_curve")

        actual = joined[AGE_COLS].to_numpy(dtype="float64")
        base = joined["base_premium_denorm"].to_numpy(dtype="float64")
        factors = joined[FACTOR_COLS].to_numpy(dtype="float64")
        expected = base[:, None] * factors

        bad_mask = ~np.isclose(actual, expected, rtol=RTOL, atol=ATOL)
        bad_cnt = int(bad_mask.sum())
        if bad_cnt:
            n_bad_cells += bad_cnt
            ridx, aidx = np.where(bad_mask)
            r0, a0 = int(ridx[0]), int(aidx[0])
            print(
                f"    sample mismatch: pk={pk_tuples[r0]} age={a0} "
                f"got={actual[r0,a0]} expected={expected[r0,a0]}",
                file=sys.stderr,
            )
            fail(f"{n_bad_cells} mismatched cells in col_per_age")

    if n_rows != len(denorm):
        fail(f"col_per_age has {n_rows:,} rows but denormalized has {len(denorm):,}")
    if len(seen_pks) != len(denorm):
        fail(f"col_per_age distinct PKs {len(seen_pks):,} != denormalized {len(denorm):,}")
    ok(f"col_per_age: {n_rows:,} rows, PKs unique and matching denormalized")
    ok(f"every age_N cell == base * age_curve[state, N] (within tol)")
    del seen_pks


def check_row_per_age(denorm: pd.DataFrame, curve_long: pd.DataFrame) -> None:
    print("[D] row_per_age vs denorm * factor (chunked, vectorised)")

    denom_flat = denorm[PK_COLS + ["state_code", "base_premium"]].rename(
        columns={"state_code": "state_code_denorm", "base_premium": "base_premium_denorm"}
    )
    curve_renamed = curve_long.rename(columns={"state": "state_code_denorm"})

    age_mask: dict[tuple, int] = {}
    n_rows = 0

    dtype = {
        "plan_id": "string",
        "fips_code": "int64",
        "zip_code": "int64",
        "plan_year": "int32",
        "age": "int32",
        "base_premium": "float64",
        "state_code": "string",
        "rating_area": "string",
    }

    expected_total = len(denorm) * N_AGES
    expected_chunks = max(1, (expected_total + ROW_CHUNK - 1) // ROW_CHUNK)
    pbar = tqdm(
        pd.read_csv(ROW, chunksize=ROW_CHUNK, dtype=dtype),
        total=expected_chunks,
        desc="row_per_age",
        unit="chunk",
    )
    for chunk in pbar:
        n_rows += len(chunk)

        ages_arr = chunk["age"].to_numpy()
        if (ages_arr < MIN_AGE).any() or (ages_arr > MAX_AGE).any():
            fail("row_per_age has age outside [0,64]")

        pk_arr = list(zip(
            chunk["plan_id"].to_numpy(),
            chunk["fips_code"].to_numpy(),
            chunk["zip_code"].to_numpy(),
            chunk["plan_year"].to_numpy(),
        ))
        for pk, a in zip(pk_arr, ages_arr):
            bit = 1 << int(a)
            cur = age_mask.get(pk, 0)
            if cur & bit:
                fail(f"duplicate (PK, age) in row_per_age: pk={pk} age={int(a)}")
            age_mask[pk] = cur | bit

        joined = chunk.merge(denom_flat, on=PK_COLS, how="left")
        if joined["base_premium_denorm"].isna().any():
            fail("row_per_age has PKs missing from denormalized")
        if (joined["state_code"] != joined["state_code_denorm"]).any():
            fail("row_per_age.state_code disagrees with denormalized.state_code for some PKs")

        joined = joined.merge(curve_renamed, how="left", on=["state_code_denorm", "age"])
        if joined["factor"].isna().any():
            fail("row_per_age has (state, age) pairs missing from age_curve")

        actual = joined["base_premium"].to_numpy(dtype="float64")
        expected = (
            joined["base_premium_denorm"].to_numpy(dtype="float64")
            * joined["factor"].to_numpy(dtype="float64")
        )
        bad = ~np.isclose(actual, expected, rtol=RTOL, atol=ATOL)
        if bad.any():
            i = int(np.argmax(bad))
            print(
                f"    sample mismatch: pk={pk_arr[i]} age={int(ages_arr[i])} "
                f"got={actual[i]} expected={expected[i]}",
                file=sys.stderr,
            )
            fail(f"{int(bad.sum())} mismatched values in row_per_age")

    if n_rows != expected_total:
        fail(f"row_per_age has {n_rows:,} rows, expected {expected_total:,} (denorm * 65)")
    incomplete = sum(1 for m in age_mask.values() if m != ALL_AGES_MASK)
    if incomplete:
        fail(f"{incomplete} PKs missing some ages 0..64")
    if len(age_mask) != len(denorm):
        fail(f"row_per_age PK count {len(age_mask):,} != denorm {len(denorm):,}")
    ok(f"row_per_age: {n_rows:,} rows == denorm * 65")
    ok(f"every PK has all 65 ages 0..64; (PK, age) unique")
    ok(f"row_per_age.base_premium == base * age_curve[state, age] (within tol)")


def main() -> None:
    for p in (CURVE, DENORM, ROW, COL):
        if not p.exists():
            fail(f"missing derived CSV: {p}")
    curve_long, curve_wide = check_age_curve()
    denorm = load_denorm()
    check_col_per_age(denorm, curve_wide)
    check_row_per_age(denorm, curve_long)
    print()
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    main()
