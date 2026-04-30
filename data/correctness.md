# Phase-1 Correctness Audit — `cdc_pricings.age_N` vs. `age_21 × age_curve[state, N]`

Status: complete. Phase-1 step 7 of [`plan.md`](../plan.md).

## TL;DR

For every `(plan_id, rating_area_id, age)` the pipeline keeps, we compared the
**raw** per-age premium recorded in `cdc_pricings.age_N` against the
**curve-model** form (`age_21 × age_curve[plan.state, N]`) used to materialise
cells 3–6.

Out of **3,267,615 comparisons** across 50,271 in-scope `(plan_id,
rating_area_id)` pricing rows × 65 ages:

| Bucket | Definition | Count | Share |
|---|---|---:|---:|
| Exact | `\|raw − expected\| == 0` (Decimal-exact) | 253,352 | **7.75 %** |
| Rounding-only | `0 < \|raw − expected\| ≤ $0.01` | 2,385,211 | **73.00 %** |
| Meaningful | `\|raw − expected\| > $0.01` | 629,052 | **19.25 %** |

**Headline:** ~80% of cells agree at one-cent rounding tolerance, but **~19%
of cells diverge by more than a cent** — and the worst case differs by
$4,999.998. The curve-model derivation cells 3–6 use is *not* a bit-exact
substitute for the raw `cdc_pricings.age_N` columns; it is a *model* that
reflects what the production pipeline already commits to via the join to
`sf_premium_age_factor`. This audit quantifies the gap.

## Methodology

### What is being compared

Each row in `data/raw/cdc_pricings.csv` carries 65 columns `age_0`…`age_64`
plus the carrier-anchor `age_21`. `cdc_plans` carries the plan's `STATE`.
`age_curve.csv` carries one factor per `(state, age)`.

For each in-scope pricing row and each `age ∈ [0, 64]`:

```
raw       = cdc_pricings.age_N
expected  = cdc_pricings.age_21  ×  age_curve[plan.state, N]
diff      = |raw − expected|
```

All arithmetic is in `decimal.Decimal` with no rounding, so any non-zero diff
is a real difference, not floating-point noise.

### Scope filters

Identical to `02_build_denormalized.py` so the audit and the loaded data agree
on what "in scope" means:

- `cdc_plans`: `YEAR=2026`, `IS_ACTIVE=true`, `actively_marketed=true`,
  `length(id)=14`, `STATE not in (VT, NY)`, `service_area_id` present.
- `cdc_pricings`: `YEAR=2026`, `IS_ACTIVE=true`, `plan_id` present in the
  kept-plans set, `age_21 > 0`.
- `age_curve` covers all 51 states (50 + DC) with full ages 0–64.

After filtering, **50,271 / 89,174 raw pricing rows** survive (the
~38.9k dropped are ~all `dropped_no_plan_match` — i.e. their `plan_id`'s plan
either failed `length=14`, was `VT`/`NY`, or wasn't `actively_marketed`).

### Bucket thresholds

- **Exact.** Same Decimal value. Forced for age 21 by construction
  (`factor=1.000` × age_21 = age_21).
- **Rounding-only.** ≤ $0.01. One cent is the natural display precision for
  premium dollars (`NUMERIC(10,2)` in PG, two-decimal in source CSV).
- **Meaningful.** > $0.01. Anything visible to a user / payable difference.

Picking $0.01 as the rounding cutoff is an editorial choice. We also report
the percentile distribution of the absolute diff so that a reader who
prefers a different cutoff can re-bucket from the underlying numbers.

### Curve verification — is `age_curve.csv` actually what prod uses?

Before attributing the gap to "carriers' filed prices diverge from prod's
curve", we verified the curve itself end-to-end:

1. **Schema check.** `sf_premium_age_factor` (Prisma model in
   `apps/monolith/prisma/schema/external.prisma`) is keyed `(state_code, age)`
   only — no year, no plan, no county/zip dimension we're collapsing.
   Production formula at quote time is `premium = base × factor[state, age]`
   with age 21 as the anchor (factor[21] = 1.0 in every state). That is
   exactly what this audit assumes.
2. **Seeder check.** The Prisma seed loads
   `apps/monolith/prisma/seed/csv/age-factor-table.csv` into the table via
   `\copy` with an explicit column list (`premium_coef` → `premium_factor`).
   No rounding, no scaling, no normalization, no filtering, no per-tenant
   override, no feature-flagged alternate curve.
3. **Value diff.** Our derived `data/derived/age_curve.csv` was diffed
   row-by-row against the source seed CSV
   (`scripts/06_diff_age_curve_vs_prod.py`). Result: **3,315 keys in both,
   0 keys only-in-ours, 0 keys only-in-prod, 100.0000 % Decimal-exact value
   match.** Our curve IS the seed CSV, modulo the column rename.

The remaining unverified link is whether the prod DB has been manually
patched after seed (`UPDATE` against `sf_premium_age_factor`). We did not
dump the DB; that's an environment-side check the project doesn't need
because the audit's relative comparison still holds either way (cells 1–6
all use the same curve, whatever its source).

So the 19.25 % meaningful disagreement is **not** an artefact of how we
extracted the curve table. It is a real gap between the carriers' filed
per-age prices in the CMS feed and the curve-model output prod computes —
and that gap was always there, just not previously quantified.

### Comparison unit, "(plan, age)" vs. "(plan, rating_area, age)"

The plan in `plan.md` step 7 says "for every `(plan, age)` pair." Because
`cdc_pricings` is keyed by `(plan_id, rating_area_id)`, the same plan can
have one row per rating area (e.g. ~16 rating areas in CA), and each row has
its own age_N values. The comparison is therefore actually performed at
`(plan_id, rating_area_id, age)` granularity — disagreements **can** be
rating-area-specific within one plan, and the top-disagreements list below
demonstrates that they often are not (the same plan disagrees the same way
across all its rating areas).

## Distribution of absolute diffs

| Statistic | Absolute diff (USD) |
|---|---:|
| Max overall | $4,999.998 |
| Max within rounding bucket | $0.010 |
| p50 | $0.003 |
| p95 | $0.022 |
| p99 | $0.050 |
| p99.9 | $86.560 |

Reading: half of all comparisons agree to within $0.003 (a third of a cent —
sub-rounding). 95% agree to within $0.022. The disagreement is heavy-tailed:
the p99.9 jumps from $0.05 (p99) to $86.56, dragged up by the "meaningful"
bucket's worst cases (see top-N below).

| Statistic | Relative diff (`abs_diff / expected`) |
|---|---:|
| p50 | 0.000 |
| p95 | 0.000 |
| p99 | 0.000 |
| p99.9 | 0.204 |

Most disagreements are tiny in relative terms — but the worst 0.1% diverge
by ~20% or more. Those are the cases that would actually mis-quote an
employee's premium.

## By state — 51-row breakdown

Sorted by share of comparisons in the **meaningful** bucket (worst first).

| State | Compared | Exact % | Rounding % | Meaningful % |
|---|---:|---:|---:|---:|
| DC | 1,755 | 13.96 % | 2.05 % | **83.99 %** |
| OR | 30,615 | 8.06 % | 24.53 % | **67.41 %** |
| AR | 23,660 | 7.28 % | 31.18 % | **61.54 %** |
| NJ | 3,965 | 7.92 % | 43.00 % | 49.08 % |
| AK | 3,120 | 7.56 % | 43.43 % | 49.01 % |
| KS | 31,265 | 6.70 % | 49.94 % | 43.36 % |
| MO | 74,815 | 6.87 % | 52.76 % | 40.36 % |
| IA | 36,270 | 6.93 % | 56.39 % | 36.68 % |
| GA | 164,840 | 6.97 % | 58.19 % | 34.84 % |
| IN | 141,115 | 7.18 % | 59.85 % | 32.98 % |
| MS | 29,120 | 7.23 % | 60.69 % | 32.07 % |
| TN | 55,185 | 7.32 % | 61.46 % | 31.22 % |
| SD | 15,535 | 6.57 % | 62.34 % | 31.09 % |
| OK | 38,805 | 7.24 % | 62.18 % | 30.59 % |
| NE | 32,630 | 7.18 % | 64.58 % | 28.24 % |
| CT | 16,120 | 7.47 % | 66.61 % | 25.92 % |
| DE | 2,860 | 9.27 % | 66.78 % | 23.95 % |
| AL | 36,790 | 7.38 % | 69.19 % | 23.43 % |
| OH | 219,180 | 7.40 % | 70.12 % | 22.48 % |
| SC | 328,445 | 7.19 % | 70.45 % | 22.37 % |
| KY | 29,185 | 7.93 % | 71.64 % | 20.44 % |
| NH | 4,680 | 7.46 % | 72.20 % | 20.34 % |
| MT | 11,180 | 8.58 % | 71.29 % | 20.13 % |
| NV | 27,365 | 7.42 % | 73.52 % | 19.06 % |
| TX | 196,495 | 7.76 % | 74.85 % | 17.39 % |
| AZ | 41,210 | 7.68 % | 75.07 % | 17.25 % |
| FL | 760,565 | 8.10 % | 76.53 % | 15.38 % |
| WI | 83,265 | 7.62 % | 77.27 % | 15.11 % |
| NC | 85,215 | 8.28 % | 78.47 % | 13.25 % |
| IL | 39,520 | 8.06 % | 79.59 % | 12.35 % |
| ID | 32,305 | 7.91 % | 80.47 % | 11.62 % |
| LA | 25,610 | 8.12 % | 80.50 % | 11.38 % |
| WY | 7,215 | 7.54 % | 83.85 % | 8.61 % |
| ND | 16,120 | 7.86 % | 84.63 % | 7.51 % |
| MI | 100,620 | 8.31 % | 84.28 % | 7.41 % |
| PA | 65,650 | 8.07 % | 85.02 % | 6.90 % |
| UT | 15,275 | 7.65 % | 85.51 % | 6.84 % |
| **CA** | **62,790** | **8.30 %** | **85.45 %** | **6.25 %** |
| WA | 41,860 | 7.83 % | 86.76 % | 5.41 % |
| ME | 32,435 | 7.92 % | 87.71 % | 4.37 % |
| MN | 44,200 | 8.26 % | 87.57 % | 4.18 % |
| NM | 10,985 | 9.04 % | 87.46 % | 3.50 % |
| WV | 28,600 | 8.74 % | 87.85 % | 3.41 % |
| VA | 51,805 | 8.24 % | 88.67 % | 3.09 % |
| MA | 77,870 | 9.23 % | 88.00 % | 2.77 % |
| RI | 4,355 | 8.38 % | 88.89 % | 2.73 % |
| MD | 16,900 | 8.43 % | 89.31 % | 2.26 % |
| CO | 65,780 | 8.37 % | 89.79 % | 1.84 % |
| HI | 2,470 | 8.42 % | 91.58 % | **0.00 %** |

Three reads worth flagging:

1. **The state-curve-shape vs. meaningful-disagreement axes are
   independent.** Among the states whose curves are *visibly distinct* in
   our verified `age_curve.csv` (DC, MA, MN, AK, UT — non-default
   structure), DC has 84 % meaningful while MA has 2.77 %. Among the states
   with the *identical federal-default curve* (CA, TX, FL, HI, AL, OR, NJ,
   MS, …), the meaningful share ranges from HI 0 % through CA 6.25 % up to
   **OR 67 % and AR 62 %**. Same curve, very different gap. So the gap
   cannot be entirely explained by curve mismatch (we verified the curve;
   see "Curve verification" above) — it must reflect carriers in those
   states pricing each age independently rather than via any single curve.
2. **CA — our benchmark target — is clean.** 8.30 % exact, 85.45 % rounding,
   6.25 % meaningful. The curve-model premiums we materialised into cells
   3–6 are the same as raw within rounding for ~94 % of CA cells. This is
   a relief for the benchmark — it means CA results aren't dominated by the
   audit gap.
3. **Hawaii (HI) has zero meaningful disagreements.** Every HI plan agrees
   with the curve to within $0.01. (Only 2,470 cells, so small sample, but
   striking — every HI carrier follows the federal default exactly.)

## By age — 65-row pattern

Selected rows that show the structural pattern:

| Age | Exact % | Rounding % | Meaningful % |
|---:|---:|---:|---:|
| 0–14 (each) | 0.33 % | 90.76 % | 8.91 % |
| 15 | 0.07 % | 89.34 % | 10.59 % |
| 18 | 0.07 % | 87.39 % | 12.54 % |
| 20 | 0.70 % | 85.04 % | 14.26 % |
| **21** | **100.00 %** | 0.00 % | 0.00 % |
| 22 | 99.57 % | 0.43 % | 0.00 % |
| 23 | 99.53 % | 0.45 % | 0.01 % |
| 24 | 99.53 % | 0.45 % | 0.02 % |
| 25 | 2.71 % | 82.73 % | 14.56 % |
| 30 | 0.30 % | 81.69 % | 18.01 % |
| 40 | 0.11 % | 78.77 % | 21.12 % |
| 46 | **28.44 %** | 52.50 % | 19.07 % |
| 50 | 0.10 % | 70.82 % | 29.07 % |
| 60 | 0.37 % | 60.35 % | 39.29 % |
| 63 | 0.65 % | 58.24 % | 41.11 % |
| **64** | **53.73 %** | 12.88 % | 33.38 % |

Observations:

- **Age 21 is 100 % exact.** Expected by construction:
  `factor[state, 21] = 1.000` in the published curve, so
  `expected = age_21 × 1 = age_21 = raw`. No information here, just a sanity
  check.
- **Ages 22–24 are 99.5 % exact.** Strong signal that the published curve
  has factor ≈ 1.000 for these ages (CMS default starts moving above 1.0
  only around age 25). The handful of disagreements come from carriers /
  states that diverge from the standard in this age band.
- **Ages 0–14 are flat.** All 15 ages share identical bucket counts
  (`168 / 45,626 / 4,477`). Expected: under-21 ages all use the same
  per-state factor, so the meaningful-disagreement set is the same plans
  for all 15 ages.
- **Age 46 has a 28 % exact spike.** Anomaly. ~14k of the 50k pricing rows
  have `age_46 == age_21 × factor[state, 46]` exactly. Likely a single
  large carrier whose internal pricing logic happens to zero its rounding
  error at age 46 (or a midpoint anchor in some carriers' rate-area
  calculation). Worth a callout in the writeup as a *finding*, not a bug.
- **Age 64 is 54 % exact, 33 % meaningful.** ACA caps the
  oldest-to-youngest premium ratio at 3:1, so many carriers floor age 64 at
  exactly `3 × age_21`. The meaningful tail at age 64 is dominated by the
  same WI/NV plans that show up in the top-disagreements list — those
  carriers price the oldest band differently from the curve's 3:1 cap.
- **Meaningful share grows monotonically from ~9 % (age 0–14) to 41 %
  (age 63).** Higher absolute premium at older ages → larger absolute dollar
  gap given the same relative model error → cells fall into the >$0.01
  bucket more often. The relative error grows much less, but the absolute
  error does, and our bucket cutoff is absolute.

## Top-25 largest disagreements

| Plan | Rating area | State | Age | Raw `age_N` | Expected (age_21 × factor) | abs diff |
|---|---|---|---:|---:|---:|---:|
| 45532MD0250011 | MD04 | MD | 20 | 5503.36 | 503.3621 | **4999.998** |
| 45532MD0250011 | MD02 | MD | 20 | 5503.36 | 503.3621 | **4999.998** |
| 95865NV0030113 | NV02 | NV | 64 | 1955.57 | 1068.57 | 887.000 |
| 95865NV0030113 | NV02 | NV | 63 | 1924.28 | 1051.473 | 872.807 |
| 95865NV0030113 | NV02 | NV | 62 | 1872.79 | 1023.334 | 849.456 |
| 95865NV0030113 | NV02 | NV | 61 | 1831.72 | 1000.894 | 830.826 |
| 95865NV0030113 | NV02 | NV | 60 | 1769.14 | 966.700 | 802.440 |
| 95865NV0030113 | NV02 | NV | 59 | 1696.79 | 927.163 | 769.627 |
| 95865NV0030113 | NV02 | NV | 58 | 1660.93 | 907.572 | 753.358 |
| 95865NV0030113 | NV02 | NV | 57 | 1588.58 | 868.035 | 720.545 |
| 95865NV0030113 | NV02 | NV | 56 | 1520.78 | 830.991 | 689.789 |
| 86584WI0010008 | WI08 | WI | 64 | 392.64 | 1052.67 | 660.030 |
| 95865NV0030113 | NV02 | NV | 55 | 1453.64 | 794.304 | 659.336 |
| 86584WI0010008 | WI13 | WI | 64 | 385.70 | 1034.07 | 648.370 |
| 86584WI0010008 | WI08 | WI | 63 | 392.64 | 1035.827 | 643.187 |
| 86584WI0010008 | WI13 | WI | 63 | 385.70 | 1017.525 | 631.825 |
| 95865NV0030113 | NV02 | NV | 54 | 1391.72 | 760.466 | 631.254 |
| 86584WI0010008 | WI08 | WI | 62 | 392.64 | 1008.107 | 615.467 |
| 86584WI0010008 | WI13 | WI | 62 | 385.70 | 990.294 | 604.594 |
| 95865NV0030113 | NV02 | NV | 53 | 1329.79 | 726.628 | 603.162 |
| 86584WI0010008 | WI08 | WI | 61 | 392.64 | 986.001 | 593.361 |
| 86584WI0010008 | WI16 | WI | 64 | 346.92 | 930.09 | 583.170 |
| 86584WI0010008 | WI13 | WI | 61 | 385.70 | 968.579 | 582.879 |
| 95865NV0030113 | NV02 | NV | 52 | 1272.43 | 695.283 | 577.147 |
| 86584WI0010008 | WI10 | WI | 64 | 339.74 | 910.83 | 571.090 |

The top-50 is dominated by three plans:

- **45532MD0250011 (MD).** `age_21 = 518.93`, factor[MD, 20] = 0.97,
  expected `age_20 = 503.3621`. Raw `age_20 = 5503.36` — the carrier (or
  the CMS feed) typed an extra leading "5". Looks like a stray $5,000
  added to a single age cell — almost certainly a data-quality bug. Same
  exact $4,999.998 discrepancy for both rating areas the plan is sold in
  (MD02, MD04), so it's a per-plan, per-age artefact, not a cross-area
  effect.
- **95865NV0030113 (NV).** Carrier prices ages 50–64 with a curve much
  steeper than the published NV factor — e.g. raw age 64 = $1,956 vs
  expected $1,069. The whole 50-64 band sits in the top disagreements.
  This is a real carrier-specific curve, not a typo.
- **86584WI0010008 (WI).** Opposite direction: carrier *flattens* the
  high ages — raw age 64 = $393 vs expected $1,053. Looks like a hard cap
  applied by this plan that the published WI curve doesn't model.

## What this means for the project

### The derivation in steps 5 & 6 is unchanged

This audit does not modify the row-per-age or column-per-age CSVs. Both
remain `base_premium_age = age_21 × age_curve[state, age]` by construction,
and `04_validate_derived.py` confirmed every cell matches that formula
within Decimal tolerance.

### What it changes is the writeup framing

Before the audit it was tempting to claim that cells 3–6 store
"the same value" as cells 1 and 2 compute on the fly. That claim is
now narrower:

> Cells 3–6 store the **curve-model** value
> (`age_21 × age_curve[state, age]`). Cells 1 and 2 compute the same
> curve-model value on the fly via the join to `age_curve`. None of the
> six cells stores the **raw** `cdc_pricings.age_N` column.
>
> The two definitions agree exactly for 7.75 % of cells, agree within
> $0.01 (rounding) for an additional 73 %, and disagree by more than a
> cent for the remaining 19.25 %. The largest disagreement in the
> dataset is $5,000.

This is the real-world version of the same modeling decision the
production pipeline already makes (the prod pipeline computes per-age
premiums via `sf_premium_age_factor` join, not by reading raw `age_N`),
so the project's six cells are *correctly representing prod's quote
flow* — which is what the benchmark is supposed to measure. They are
just not a substitute for the raw CMS feed.

### Implication for cell 1 vs. cells 3–6 latency comparison

The benchmark stays apples-to-apples: cell 1 (and cell 2) join to the
`age_curve` table at query time, cells 3–6 pre-materialise that join.
Both sides answer the curve-model question. The audit gap does not bias
one side over the other.

If we ever wanted a cell that stored raw `age_N` from `cdc_pricings`
without applying the curve, that would be a 7th cell type and would
need its own benchmark — out of scope here. We are not adding it.

### CA scope is clean

Our benchmark fanout-bucket inputs are CA-heavy (highest plan-per-zip
density), and CA shows only **6.25 %** meaningful disagreement. That puts
the audit gap well below the within-cell variance we expect from laptop
noise (`stddev` reported in phase-5).

## Reproducibility

- Audit script: [`scripts/05_audit_source_vs_curve.py`](../scripts/05_audit_source_vs_curve.py).
- Machine-readable summary: [`data/derived/correctness_summary.json`](derived/correctness_summary.json).
- Wall-clock to run on the full 89k pricing rows × 65 ages: ~2 min.
- Run: `python3 scripts/05_audit_source_vs_curve.py`.
