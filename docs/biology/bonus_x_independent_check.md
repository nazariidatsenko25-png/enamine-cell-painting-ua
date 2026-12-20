# Bonus X — independent statistical check (blind recomputation)

All numbers below were recomputed from the raw CSVs with my own scripts (`part1.py`, `part2.py`, `part2b.py`, `part3*.py`, `part4.py`, helper `load_ref.py`) in this folder. I did not read any review/report/source code of the analysis under test. Every table cited is a CSV in this folder.
Definitions were implemented exactly as given (pct vs plate DMSO median; z with ddof=1; edge rule; consensus with exact `Fraction`s, ties pass).

## 0. Headline numbers

**X profile (MDA-MB-231, EC80, 3 replicates vs 11 DMSO):**

| feature | rep pct (I,J,K) | median pct | z (median vs DMSO mean, SD ddof=1) | beyond DMSO range | vs same-column DMSO (H,L) | row-paired (I14,J14,K14) |
|---|---|---|---|---|---|---|
| x002 nuc. area | +8.9, +7.4, +9.4 | **+8.9 %** | +9.3 | 3/3 above max | +8.1 %, 3/3 above | +7.7 %, all same sign |
| x003 nuc. mean DNA int. | −7.5, −9.9, −7.7 | **−7.7 %** | −3.6 | 3/3 below min | −6.3 %, 3/3 below | −9.5 %, all same sign |
| x004 nuc. max DNA int. | −1.5, −14.3, −11.9 | **−11.9 %** | −1.3 | only 2/3 below min | −20.9 %, 3/3 below | −14.3 % |
| x006 cell area (Mito) | +14.3, +12.2, +20.9 | **+14.3 %** | +11.5 | 3/3 above max | +14.1 %, 3/3 above | +14.9 % |
| x010 | +23.3 % | | +3.4 | 3/3 above | | |
| x014 | +25.1 % | | +5.9 | 3/3 above | | |

* Nuclei count (x001): EC80 = **85.6 %** of DMSO mean (2175/2441/1886 vs DMSO 2532 ± 158, i.e. −14.4 %; one replicate, K15, is below the DMSO minimum 2160 at 1886). EC50 98.4 %, EC20 95.3 %.
* All three EC80 replicates individually satisfy triplet (x002↑ x003↓ x006↑), `with_max`, `outside_pair` and `outside_triplet` (`p3f_X_replicate_patterns.csv`). Exact one-sided permutation p for “3 of 3 beyond all 11 controls” = 1/C(14,3) = 0.0027 per feature.
* Dose response is monotone for x002 (EC20 +0.4, EC50 +3.4, EC80 +8.9) and x006 (+1.1, +4.2, +14.3); x003 only at EC80 (EC50 +0.5, EC20 −0.3).
* x001 == x005 exactly in all 85 raw rows (so x005 is not independent confirmation of count).

**Reference observations:** 488 treated wells in the extracts (unique key, no duplicates); **394 used after the edge rule** (94 excluded: LINCS etoposide 30, sirolimus 30, panobinostat 15, colchicine 4, paclitaxel 5, BI-2536 5, alisertib 5). 21 unique compound names (26 dataset×compound units; JUMP 13 + LINCS 13 units).

**Consensus (edge-rule, triplet, cutoff 2/3 — and also 1/2, 3/4 except D):** compounds passing / compounds in class, JUMP | LINCS:

| class | JUMP | LINCS | pooled |
|---|---|---|---|
| A | 0/2 | 2/4 | 2/6 |
| B | 0/2 | 0/1 | 0/3 |
| **C** | **2/2** | **1/1** | **3/3** |
| D | 0/3 | 1/4 | 1/7 (at 1/2: 1/3 + 2/4 = 3/7) |
| E | 0/4 | 1/3 | 1/7 |

Wells passing triplet: C 27/27 (JUMP 15/15, LINCS 12/12); with_max C 26/27.

**Key caveats (details in §3):**
1. “C passes in both sources” = 3 compounds in total, only **one** C compound in LINCS (camptothecin; etoposide is removed by the edge rule — all its 30 wells are on row P/col 24 edges with no DMSO on that edge). Clopper-Pearson 95 % CI for 3/3 = **[0.29, 1.00]**.
2. **No C reference well has count within 60–110 % of control** (C counts −56 … −93 %); X EC80 is −14 %. The C evidence is a direction match in a much more cytotoxic regime. The magnitude of C effects (nuclear area +33 … +127 %, x006 +20 … +104 %, x003 −11 … −29 %) is 4–14× X’s.
3. **Counter-evidence favouring E (mTOR, everolimus) on magnitude-aware proximity:** the nearest reference wells to X's EC80 4-feature profile (+8.9, −7.7, −11.9, +14.3 %) are all LINCS everolimus wells (top-5 = 100 % everolimus in 3 of 4 distance scalings and 4/5 in the fourth; top-10 = 9–10/10 everolimus in all 4; min distance E 0.48 vs C 4.07 in fixed-10 % units, i.e. C's nearest well is ~8.5× farther). D (barasertib at low dose) is the only other class near. E is not reproduced in JUMP (AZD8055, torin-1, cycloheximide, HHT) or by other LINCS E compounds (emetine, HHT), so this rests on one compound; sirolimus (the sibling) is excluded by the edge rule and its edge wells are edge artefacts.
4. Triplet by itself is **not specific**: 160/367 (43.6 %) of non-C wells satisfy it (A 60/103, D 68/131). Specificity comes from adding x004↓ (`with_max`: C 26/27 vs non-C 46/367 = 12.5 %), and then everolimus also passes (24/30 wells).
5. A LOCO nearest-centroid on compound-level signs gives only **4/26 units correct (15 %)** — below the majority baseline (27 %) and not different from label-shuffled chance (perm p = 0.72). Only C is recoverable (3/3, precision 3/5). X falls on the C centroid (distance 0.06) because X's sign vector is, by construction, the C vector.

Bottom line from this check: the direction-of-change evidence for C is internally reproducible and cross-source (the only class concordant in JUMP and LINCS), but it is small-n (3 compounds), cytotoxicity-confounded, and a magnitude-based comparison points to E/everolimus (and weakly D/barasertib) rather than C. D is **not** favoured by any robust test here; only a 1/2 cutoff makes D "pass in both sources".

---

## 1. Part 1 — X profile (files `p1_*.csv`)

* Data checks: 85 raw rows, one plate id (MDAXMBX231), 19 features renamed via `bonus_features.csv`, well = Row+Column unique, 20 wells map to the block H14:L17 in `bonus_map.csv`, 65 raw wells lie outside the block and are never used. 11 DMSO = H14–H17, I14, J14, K14, L14–L17; X = I/J/K × cols 15/16/17.
* Full table: `p1_profile_all_features.csv` (all 19 features × 3 ECs; per-replicate pct, median pct, z, counts above/below, same-column and paired checks). Key subset: `p1_key_features.csv`.
* Mean vs median (`p1_mean_vs_median.csv`): at EC80 differences ≤1.5 points for x002/x003/x006/x010/x014; x004 is noisy (mean −9.3 % vs median −11.9 %; vs DMSO mean −13.6 %); at EC20 x004 has an outlier replicate (J17 +146 %) so mean +65.8 % vs median +37.8 % — x004 has a DMSO CV of 12.5 % (vs 0.9 % for x002), the least reliable of the four mapped features.
* Leave-one-DMSO-out at EC80 (`p1_loo_dmso.csv`, 11 runs): x002 +8.56…+8.96 %, z 8.8–10.6, 3/3 above max every time; x003 −7.84…−7.50 %, z −4.6…−3.4, 3/3 below min every time; x006 +14.2…+14.6 %, z 10.9–13.2. All three directions are stable.
* Plate-position confounding: each dose has its own column (15, 16, 17), controls occupy col 14 (+H/L rows in each column). Dose and column are perfectly confounded; the checks that do control for position (same-column H/L controls; row-paired I/J/K14) give the same direction and similar magnitudes at EC80 (table above). Column drift of DMSO is small (x002 slope −0.46 per col, p = 0.24; x006 +3.8 per col ≈ +0.6 %/col, p = 0.087; x003 p = 0.36), far below the +14 % effect. Only 3 replicates are on adjacent wells in one column (not randomised), so within-column spatial artefacts cannot be excluded; EC50/EC20 are not significant for x003 so no dose-response can be claimed for that feature.
* Count: x001 at EC80 has z = −2.26 and 1/3 replicates below DMSO min; this is a mild effect on nuclei number.

## 2. Part 2 — Reference observations (files `p2_*.csv`)

* 5,748 rows in 143 files (JUMP 92, LINCS 51); treated rows 488, unique key (dataset+slice+plate_id+well) = 488. DMSO rows are duplicated across files (JUMP plates appear in several per-compound files): 224 DMSO keys occur more than once, but duplicate rows are value-identical (0 inconsistencies), so DMSO per plate was deduplicated by key (4,332 unique DMSO wells, 114 plates). Treated wells never coincide with DMSO keys.
* Plates: 114 (JUMP 63, LINCS 51). Fewest DMSO: LINCS Batch2 plates 18 DMSO wells; most JUMP plates up to 164. Several JUMP plates host more than one compound, so wells of different JUMP compounds on one plate are not independent.
* Edge rule: 139 treated wells touch an edge; 94 are dropped. This removes all LINCS etoposide, sirolimus and panobinostat observations and thereby (a) leaves one C compound (camptothecin) in LINCS and (b) leaves B/LINCS with vorinostat only, E/LINCS with 3 compounds. The excluded edge wells are artefact-like (e.g. sirolimus x003 −42…−67 %, x004 −47…−74 %, x006 +33…+53 %, count −45…−50 %) so the rule is defensible, but it is what decides “C in LINCS = 1 compound”.
* Class × dataset (edge-ok): `p2_tab_class_dataset_edgeok.csv`; subgroup: `p2_tab_subgroup_dataset_edgeok.csv`; compound: `p2_tab_compound_edgeok.csv`; no edge rule: `p2_tab_class_dataset_all.csv`.

| class | source | obs | cpds | plates | triplet | with_max | outside_pair | outside_triplet | pair_sd≥2 | count range (% of DMSO) |
|---|---|---|---|---|---|---|---|---|---|---|
| A | JUMP | 13 | 2 | 13 | 0 | 0 | 0 | 0 | 0 | 13–35 |
| A | LINCS | 90 | 4 | 19 | 60 | 0 | 19 | 18 | 18 | 7–25 |
| B | JUMP | 13 | 2 | 8 | 1 | 1 | 0 | 0 | 0 | 18–120 |
| B | LINCS | 15 | 1 | 5 | 1 | 1 | 1 | 0 | 1 | 10–142 |
| **C** | JUMP | 15 | 2 | 10 | **15** | 15 | 13 | 13 | 13 | 38–44 |
| **C** | LINCS | 12 | 1 | 2 | **12** | 11 | 12 | 7 | 12 | 7–15 |
| D | JUMP | 21 | 3 | 16 | 4 | 4 | 2 | 2 | 2 | 12–110 |
| D | LINCS | 110 | 4 | 20 | 64 | 12 | 36 | 28 | 34 | 5–108 |
| E | JUMP | 30 | 4 | 30 | 1 | 1 | 0 | 0 | 0 | 11–113 |
| E | LINCS | 75 | 3 | 15 | 29 | 27 | 1 | 1 | 3 | 8–108 |

(Count range = min–max of retained % of DMSO median: pct+100.) Pair-with-SD cutoffs k=1…3 and the count windows are in the same CSV.

* Consensus tables: `p2_consensus_compound_level.csv` (per compound, every pattern, cutoffs 1/2, 2/3, 3/4, with and without the edge rule), `p2_consensus_class_dataset.csv`. Differences without the edge rule: `p2_consensus_edge_vs_all.csv`. Without the edge rule C has 2 compounds in LINCS (camptothecin and etoposide) and both pass triplet at 1/2 and 2/3 (C 4/4 pooled), one fewer at 3/4; E LINCS gains sirolimus, B LINCS gains panobinostat (neither changes the conclusion that only C is consistent across sources, except that at 1/2 triplet E/LINCS rises 1→2, and at 3/4 A/LINCS falls 2→1). `outside_pair` at 1/2 and 2/3 then also passes for one LINCS B compound (panobinostat) — an edge artefact case.

## 3. Part 3 — Robustness

**(a) Leave-one-compound-out** (`p3a_loco_triplet_2of3.csv`; 27 runs incl. the full set). C passes in both sources (≥1 passing compound in each) in 26/27 runs and 100 % of the remaining C compounds pass in each source. The only failing run is dropping LINCS camptothecin, because the LINCS C set is then empty (so “both sources” is untestable, not contradicted). No other class passes in both sources in any run at 2/3 or 3/4 (at 2/3 the other passing compounds are LINCS-only: A colchicine and docetaxel, D volasertib, E everolimus). At cutoff 1/2, D also passes in both sources in 26/27 runs (JUMP tozasertib: 4/5 wells at 0.625 µM, 0/2 at 10 µM = 1/2 doses; LINCS BI-2536 3/5 doses and volasertib 6/6 doses), while with `with_max` D never does. With `with_max` the same is true for C at all three cutoffs (26/27).

**(b) Count matching, 60–110 % of control** (`p3b_count_matched.csv`): 54 of 394 observations qualify. By class: **A 0, C 0**, B 9 (1 compound; 1 triplet), D 16 (barasertib 15, tozasertib 1; 4 triplet), E 29 (4 compounds; 17 triplet, 16 with_max; everolimus 14/18 triplet; no `outside_pair` anywhere). So C cannot be evaluated in the count range of X. Within the only classes that can be, E (everolimus: median pct +3.0, −2.7, −5.2, +16.6 at −35 % count) has the X-like signature, D (barasertib) does not (+1.4, 0.0, −1.1, +2.5).

**(c) Independent plates** (`p3c_plate_summary.csv`, `p3c_per_plate.csv`; plates with ≥1 triplet well / plates): C JUMP 10/10, C LINCS 2/2 (12 plates in total, all with ≥50 % of wells triplet); A LINCS 16/19, D LINCS 16/20, E LINCS 8/15, A JUMP 0/13, B 1/8 + 1/5, D JUMP 4/16, E JUMP 1/30. Only C has no failing plate. CP 95 % for 12/12 plates = [0.735, 1]. Note JUMP etoposide and topotecan share some plates, and LINCS camptothecin has only 2 plates in the extract.

**(d) LOCO classification** (`p3d_*.csv`): compound-level vector = mean over doses of mean sign(pct) for x002, x003, x004, x006 per dataset×compound (26 units), nearest centroid with all units of the held-out compound name removed from training (both datasets; no dose/plate leakage). Accuracy: 4 features 4/26 = 15.4 %; 3 features 3/26 = 11.5 %; 2 features 3/26 = 11.5 %; majority baseline 26.9 %; label-permutation null mean ≈ 0.19–0.21, p = 0.72–0.88. By unique name (21 compounds, datasets averaged): 7/21 = 33 %. Confusion: C is recovered 3/3 (false C predictions: 1 D, 1 E); A, B, D, E are essentially unclassifiable from signs (e.g. B → E 3/3, A → D 4/6). Honest conclusion: 21 compounds with mixed cell lines are **not enough** to learn A/B/D/E by this approach; the sign vectors of A, D, E are source-dependent (LINCS +area, JUMP −area). It only shows that C is the sole class with a distinctive, source-invariant sign vector. X's vector (+,−,−,+) lies at distance 0.06 (4 feat.) from the C centroid, next nearest D 1.88, A 2.12, E 2.13, B 2.54 — but this is a trivial consequence of X having the C-like vector, not independent validation.

**(e) Intervals** (`p3e_intervals.csv`): C 3/3 compounds: Clopper-Pearson [0.292, 1.000], Wilson [0.438, 1.000]; C 27/27 wells: CP [0.872, 1.000] (wells are not independent); C 12/12 plates: CP [0.735, 1]. Non-C units passing triplet at 2/3: 4/23 (CP [0.05, 0.39]); `with_max`: 1/23 (everolimus; CP [0.001, 0.22]); `outside_triplet`: 0/23 (CP [0, 0.15]). One-sided Fisher exact, C vs non-C: triplet p = 0.013, with_max p = 0.0015, outside_triplet (2/3 vs 0/23) p = 0.009. So the unit-level contrast is statistically detectable (3 vs 23 units) but the interval for the C pass rate itself is very wide, and there are no multiple-testing corrections across the patterns tried.

**(f) Evidence against C / for D or other classes (reported in full):**
1. *Cytotoxicity regime.* All C wells are at −56…−93 % count; X EC80 is −14 %, EC50 −2 %. Magnitudes (median pct, C vs X): x002 +33…+93 vs +9; x003 −11…−29 vs −7.7; x006 +20…+85 vs +14. In the C LINCS camptothecin dose series, nuclear area falls from +127 % to +57 % as dose rises and count stays −87 … −93 %; there is no dose in which C has mild counts, so the C pattern is untested at X's effect size.
2. *Magnitude-aware nearest-neighbour* (`p3f_nearest_wells_to_X.csv`, `p3f_knn_sensitivity.csv`; exploratory, not part of the given definitions): for four distance scalings × {edge-ok, all wells} × {all, count-matched}, everolimus (E) is the dominant class in the top-5 and top-10 in all 16 settings (remaining slots barasertib/alisertib (D) or vorinostat (B)); C is absent from the top-10 in every setting and appears once in a top-20 (MAD scaling, no edge rule). Minimum distance by class (fixed 10 % scale, edge-ok): E 0.48, D 1.27, B 1.42, C 4.07, A 4.57. The nearest everolimus wells (count −31…−54 %) have x002 +1.3…+9.0, x003 −1.1…−12.2, x004 −1.4…−11.8, x006 +9…+24 %, which brackets X. Caveat: single compound, single source (LINCS A549); count is 2–3× lower than X.
3. *Cell-density artefact.* Within DMSO wells, nuclear/cell area rise as count falls: LINCS x002 slope −0.27 %/% (r = −0.79), x006 −0.22; JUMP x006 −0.69 (r = −0.40). Scaled to X's −14 % count that predicts +3.8 % (x002, LINCS) and +9.7 % (x006, JUMP), a sizeable fraction of X's +8.9 %/+14.3 %. X's own 11 DMSO wells give the opposite sign for x002 (+0.107, r = 0.71, p = 0.014) and ~0 for x006, and among X's three EC80 replicates x002 is the same (+7.4, +8.9, +9.4) when count differs (−3.8, −14.2, −25.6 %), which argues against density alone, but n=3/11 is far too small to exclude it. x003 has the opposite sign for density (+2.2 %) so the −7.7 % is not a density effect.
4. *x004 weakness.* The `with_max` discriminator rests on x004 for which X is the least convincing (reps −1.5, −14.3, −11.9; z −1.3; 2/3 below DMSO min; DMSO CV 12.5 %). The stricter “outside_triplet and x004 below DMSO min” (post-hoc, 2/3 X replicates satisfy it) holds for C JUMP 13/15 but **C LINCS 0/12** (camptothecin x004 ≈ −4 %), and in non-C wells 4/367 (1.1 %: D 3, E 1).
5. *Source discordance in other classes.* A, D, E: LINCS shows large +area (A +99 %, D +88 %), JUMP −area (−13 %, −10 %), so class patterns for A/D/E are not robust across cell lines/pipelines; C is the only class with the same sign in both. The A/D/E “failures” in JUMP are therefore not strong negative evidence against D (cell-line/dose coverage differs: JUMP has 2 doses, 1–3 compounds).
6. *D not rejected at 1/2 cutoff.* D passes triplet in both sources at cutoff 1/2 (JUMP tozasertib 1/2 doses; LINCS BI-2536 and volasertib); D is rejected at 2/3 and 3/4 and by `with_max`/`outside_triplet`. D LINCS PLK wells also satisfy `outside_triplet` in 26/55 wells (but with_max 1/55). So the thing that separates C from D is x004 (C 26/27 vs D 16/131) and x003 magnitude, not the triplet.
7. *x006 mapping approximate:* X cells are outlined in the Mito channel (reference definitions differ); x001 maps to a count whose definition (nuclei vs cell objects) is undocumented; the JUMP and LINCS compounds were measured in U2OS/A549 vs X in MDA-MB-231, with different time points/doses.
8. *Pre-existing structure:* compounds per class are 1–4 per source; 21 names in total; the dose design is tied to cytotoxicity (high-count-loss wells dominate: median count loss by class A −70/−87 %, C −60/−89 %, D −68/−81 % JUMP/LINCS).

## 4. Anomalies and data-quality notes

* 224 duplicated DMSO keys across JUMP files (identical values) — deduped; no duplicate treated wells.
* LINCS Batch2 plates have only 18 DMSO wells; LINCS camptothecin has only 2 plates (6 doses × 2).
* Edge rule removes 94 wells incl. all of LINCS etoposide/sirolimus (30 wells each, P19–P24) and panobinostat (15); this changes LINCS class sizes (B 1, C 1, E 3 compounds).
* Doses within a compound are unevenly spaced / different between datasets (JUMP 0.625 and 10 µM only; LINCS 3–6 doses); `dose` groups used for consensus are therefore not comparable across compounds.
* JUMP “plate” can host several compounds, so plates are not strictly independent units across compounds.
* x017 in X raw data equals nuclei count in about half the wells; x001==x005 in all 85 rows.
* X: EC20 x004 replicate J17 = +146 % (outlier), no effect on conclusions (EC80 used).

## 5. File index

`part1.py` (X profile) → `p1_profile_all_features.csv`, `p1_key_features.csv`, `p1_counts.csv`, `p1_mean_vs_median.csv`, `p1_loo_dmso.csv`.
`part2.py`, `part2b.py` → `p2_treated_wells_annotated.csv` (all 488 wells with pct/z/pattern flags, edge flags), `p2_plate_dmso_stats.csv`, `p2_tab_*.csv`, `p2_consensus_*.csv`.
`part3.py`, `part3d.py`, `part3f.py`, `part3g.py`, `part4.py` → `p3a_…`, `p3b_…`, `p3c_…`, `p3d_…`, `p3e_intervals.csv`, `p3f_…`, `p3_magnitudes.csv`.
Run order: `python part1.py; part2.py; part2b.py; part3.py; part3d.py; part3f.py; part3g.py; part4.py` with the repo `.venv` python (cwd = this folder).
