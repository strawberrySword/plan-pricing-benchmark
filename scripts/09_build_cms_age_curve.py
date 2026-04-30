#!/usr/bin/env python3
"""Build data/derived/cms_age_curve.csv from the CMS PDF
(data/raw/StateSpecAgeCrv053117.pdf, "State Specific Age Curve Variations").

The PDF is a 65-row x 9-column table:
  Default Premium Ratio | Alabama (Individual) | District of Columbia |
  Massachusetts | Minnesota | Mississippi | New Jersey (Small Group) |
  Oregon | Utah

We hard-code those 9 columns here (parsed from the PDF) and expand them out to
one row per (state, age, factor) so the output has the same shape as
data/derived/age_curve.csv (the prod-seed copy).

Normalization: the prod model is `age_21 × factor[state, age]`, which forces
`factor[state, 21] == 1.0` by construction. The PDF's DC column is anchored
at 0.727 (age 21) and MA at 1.183 (age 21). For each curve we therefore
divide every factor by that curve's own age-21 value before emitting, putting
all 9 columns on the same age-21 anchor. The Default/AL/MN/MS/OR/UT columns
already have age 21 = 1.000, so this is a no-op for them.

State -> curve mapping (individual-market view, since cdc_pricings is
individual-market data):
  AL -> Alabama
  DC -> DC
  MA -> Massachusetts
  MN -> Minnesota
  MS -> Mississippi
  OR -> Oregon
  UT -> Utah
  NJ -> Default  (the PDF only lists NJ for the small-group market; NJ
                  individual ACA uses the federal default)
  every other state -> Default

A `curve_source` column records which named PDF curve produced each row, so
later comparison scripts can collapse 51 states to 9 unique curves cheaply.

Output: data/derived/cms_age_curve.csv  (state, age, factor, curve_source)
"""

from __future__ import annotations

import csv
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEED = ROOT / "data" / "derived" / "age_curve.csv"
DST = ROOT / "data" / "derived" / "cms_age_curve.csv"

AGES = list(range(0, 65))


# Each curve is age -> factor (Decimal-safe strings). Where a state-specific
# curve matches the federal default for some age range, we still spell it out
# so the file is self-documenting.
DEFAULT = {
    **{a: "0.765" for a in range(0, 15)},
    15: "0.833", 16: "0.859", 17: "0.885", 18: "0.913", 19: "0.941", 20: "0.970",
    21: "1.000", 22: "1.000", 23: "1.000", 24: "1.000",
    25: "1.004", 26: "1.024", 27: "1.048", 28: "1.087", 29: "1.119",
    30: "1.135", 31: "1.159", 32: "1.183", 33: "1.198", 34: "1.214",
    35: "1.222", 36: "1.230", 37: "1.238", 38: "1.246", 39: "1.262",
    40: "1.278", 41: "1.302", 42: "1.325", 43: "1.357", 44: "1.397",
    45: "1.444", 46: "1.500", 47: "1.563", 48: "1.635", 49: "1.706",
    50: "1.786", 51: "1.865", 52: "1.952", 53: "2.040", 54: "2.135",
    55: "2.230", 56: "2.333", 57: "2.437", 58: "2.548", 59: "2.603",
    60: "2.714", 61: "2.810", 62: "2.873", 63: "2.952", 64: "3.000",
}

# Alabama: 0.635 flat for ages 0-20, then Default from 21+.
ALABAMA = {
    **{a: "0.635" for a in range(0, 21)},
    **{a: DEFAULT[a] for a in range(21, 65)},
}

# Mississippi and Oregon are byte-identical to Alabama in the PDF.
MISSISSIPPI = dict(ALABAMA)
OREGON = dict(ALABAMA)

# Minnesota: 0.890 flat for 0-20, then Default from 21+.
MINNESOTA = {
    **{a: "0.890" for a in range(0, 21)},
    **{a: DEFAULT[a] for a in range(21, 65)},
}

# DC: bespoke shape, every age different.
DC = {
    **{a: "0.654" for a in range(0, 21)},
    21: "0.727", 22: "0.727", 23: "0.727", 24: "0.727",
    25: "0.727", 26: "0.727", 27: "0.727",
    28: "0.744", 29: "0.760",
    30: "0.779", 31: "0.799", 32: "0.817", 33: "0.836", 34: "0.856",
    35: "0.876", 36: "0.896", 37: "0.916", 38: "0.927", 39: "0.938",
    40: "0.975", 41: "1.013", 42: "1.053", 43: "1.094", 44: "1.137",
    45: "1.181", 46: "1.227", 47: "1.275", 48: "1.325", 49: "1.377",
    50: "1.431", 51: "1.487", 52: "1.545", 53: "1.605", 54: "1.668",
    55: "1.733", 56: "1.801", 57: "1.871", 58: "1.944", 59: "2.020",
    60: "2.099", 61: "2.181", 62: "2.181", 63: "2.181", 64: "2.181",
}

MASSACHUSETTS = {
    **{a: "0.751" for a in range(0, 21)},
    21: "1.183", 22: "1.183", 23: "1.183", 24: "1.183", 25: "1.183", 26: "1.183",
    27: "1.220", 28: "1.250", 29: "1.275",
    30: "1.287", 31: "1.305", 32: "1.323", 33: "1.334", 34: "1.346",
    35: "1.352", 36: "1.358", 37: "1.363", 38: "1.369", 39: "1.381",
    40: "1.393", 41: "1.410", 42: "1.427", 43: "1.450", 44: "1.478",
    45: "1.511", 46: "1.550", 47: "1.593", 48: "1.641", 49: "1.688",
    50: "1.741", 51: "1.792", 52: "1.847", 53: "1.902", 54: "1.961",
    55: "2.019", 56: "2.080", 57: "2.142", 58: "2.206", 59: "2.280",
    60: "2.365", 61: "2.365", 62: "2.365", 63: "2.365", 64: "2.365",
}

# NY and VT use 1:1 community rating (no age-related premium variation
# above age 14). The PDF doesn't list them; this matches the prod seed:
# 0.765 for ages 0-14, 1.000 for 15-64.
COMMUNITY_RATING = {
    **{a: "0.765" for a in range(0, 15)},
    **{a: "1.000" for a in range(15, 65)},
}

UTAH = {
    **{a: "0.793" for a in range(0, 21)},
    21: "1.000", 22: "1.050", 23: "1.113", 24: "1.191",
    25: "1.298", 26: "1.363",
    27: "1.390", 28: "1.390", 29: "1.390", 30: "1.390", 31: "1.390",
    32: "1.390", 33: "1.390", 34: "1.390", 35: "1.390", 36: "1.390",
    37: "1.404", 38: "1.425", 39: "1.450",
    40: "1.479", 41: "1.516", 42: "1.562", 43: "1.616", 44: "1.681",
    45: "1.748", 46: "1.818", 47: "1.891", 48: "1.966", 49: "2.045",
    50: "2.127", 51: "2.212", 52: "2.300", 53: "2.392", 54: "2.488",
    55: "2.588", 56: "2.691", 57: "2.799", 58: "2.911",
    59: "3.000", 60: "3.000", 61: "3.000", 62: "3.000", 63: "3.000", 64: "3.000",
}

def normalize_to_age21(curve: dict[int, str]) -> dict[int, str]:
    """Divide every factor by curve[21] so the age-21 anchor is 1.0.

    Result is quantized to 10 decimal places (matches the precision the prod
    seed uses for MA, e.g. 0.6348267117 = 0.751 / 1.183) and trailing zeros
    are stripped via Decimal.normalize().
    """
    age21 = Decimal(curve[21])
    if age21 == Decimal("1"):
        return dict(curve)
    quant = Decimal("0.0000000001")  # 10 dp
    out: dict[int, str] = {}
    for age, factor in curve.items():
        normalized = (Decimal(factor) / age21).quantize(quant).normalize()
        out[age] = format(normalized, "f")  # never scientific notation
    return out


# State -> (curve_dict, curve_source_label). Curves are normalized to
# age-21 = 1.0 here so the emitted factors are directly multiplicative
# against `cdc_pricings.age_21`.
STATE_OVERRIDES: dict[str, tuple[dict[int, str], str]] = {
    "AL": (normalize_to_age21(ALABAMA), "Alabama"),
    "DC": (normalize_to_age21(DC), "DistrictOfColumbia"),
    "MA": (normalize_to_age21(MASSACHUSETTS), "Massachusetts"),
    "MN": (normalize_to_age21(MINNESOTA), "Minnesota"),
    "MS": (normalize_to_age21(MISSISSIPPI), "Mississippi"),
    "NY": (normalize_to_age21(COMMUNITY_RATING), "CommunityRating"),
    "OR": (normalize_to_age21(OREGON), "Oregon"),
    "UT": (normalize_to_age21(UTAH), "Utah"),
    "VT": (normalize_to_age21(COMMUNITY_RATING), "CommunityRating"),
}
DEFAULT_NORMALIZED = normalize_to_age21(DEFAULT)


def load_state_list() -> list[str]:
    states: set[str] = set()
    with SEED.open() as fh:
        for r in csv.DictReader(fh):
            states.add(r["state"].strip())
    return sorted(states)


def main() -> None:
    states = load_state_list()
    if len(states) != 51:
        print(f"WARN: expected 51 states from seed, got {len(states)}: {states}")

    # Sanity: every curve covers all 65 ages.
    for name, curve in [
        ("DEFAULT", DEFAULT), ("ALABAMA", ALABAMA), ("DC", DC),
        ("MASSACHUSETTS", MASSACHUSETTS), ("MINNESOTA", MINNESOTA),
        ("MISSISSIPPI", MISSISSIPPI), ("OREGON", OREGON), ("UTAH", UTAH),
        ("COMMUNITY_RATING", COMMUNITY_RATING),
    ]:
        missing = [a for a in AGES if a not in curve]
        if missing:
            raise SystemExit(f"curve {name} missing ages: {missing[:5]}")
        # Also confirm parseable as Decimal.
        for a in AGES:
            Decimal(curve[a])

    DST.parent.mkdir(parents=True, exist_ok=True)
    with DST.open("w", newline="") as fh_out:
        writer = csv.writer(fh_out)
        writer.writerow(["state", "age", "factor", "curve_source"])
        rows_out = 0
        for state in states:
            curve, source = STATE_OVERRIDES.get(state, (DEFAULT_NORMALIZED, "Default"))
            for age in AGES:
                writer.writerow([state, age, curve[age], source])
                rows_out += 1

    print(f"wrote {rows_out} rows to {DST.relative_to(ROOT)}")
    print(f"states: {len(states)}, ages 0..64 each (= {len(states) * 65} expected)")
    overrides_used = sorted(STATE_OVERRIDES)
    print(f"state-specific curves applied: {overrides_used}")
    print("all other states use Default (incl. NJ — PDF only has NJ Small Group)")


if __name__ == "__main__":
    main()
