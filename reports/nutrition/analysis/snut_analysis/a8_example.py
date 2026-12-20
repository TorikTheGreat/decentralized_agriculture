#!/usr/bin/env python3
"""
A8. Worked example of the nutrition report (Section "Worked example"): an indoor,
lamp-only growing unit. For each goal tier, the smallest growing area and the
smallest lamp electricity that meet the tier's requirements for one adult, from
crop yields measured under lamps; and, for small units, the largest guaranteed
share of the tier's requirements for a given area budget (max-min coverage).

Decisions applied (user, 2026-12-05; see report):
- iron at 5% bioavailability (base case), 10% as sensitivity;
- zinc at "low" bioavailability (base case), "moderate" as sensitivity;
- protein quality by the FAO 2013 rule: the diet's amino-acid score is computed
  from the weighted digestible amino-acid content of the whole mix; protein at the
  reference intake R is adequate when total protein >= R and, for each indispensable
  amino acid j, digestible j >= pattern_j x R (exact linear equivalent of
  "protein x min(1, DIAAS) >= R"; our derivation);
- iodine, selenium, B12, vitamin D, biotin not targeted;
- room-air CO2 in the configuration: every yield below measured under enrichment
  is an UPPER bound for this configuration;
- lamp electricity includes a light-delivery factor (photons reaching the canopy /
  photons emitted).

Run from the repository root: .venv/bin/python reports/nutrition/analysis/snut_analysis/a8_example.py
"""
from pathlib import Path
import csv
import duckdb
import numpy as np
from scipy.optimize import linprog
import inputs as I
from a2_nutrient_area_lp import usda_profile, vitA_RE, requirement_vector
from repo_paths import SOURCES

# ---------------------------------------------------------------------------
# Added 2026-12-19 (decisions after SN6): nutrients FAO/WHO 2004 does not cover.
# USDA SR nutrient ids; per 100 g -> per kg in load().
# LA and ALA: USDA gives only undifferentiated PUFA 18:2 and 18:3 for these foods
# (ALA id 1404 absent); all of each is counted as LA / ALA (OUR ASSUMPTION).
EXTRA_NID = dict(potassium=1092, phosphorus=1091, copper=1098, manganese=1101, fibre=1079,
                 LA=1269, ALA=1270, fat=1004)
# Requirements (per day; F, M):
#   potassium >= 3510 mg (who2012potassium p.16: "at least 90 mmol/day (3510 mg/day)", conditional);
#   phosphorus 550 mg AI (efsa2015phosphorus Table 7 p.34);
#   copper 1.15 / 1.35 mg: lower limit of the safe range of POPULATION MEAN intakes, normative
#     (who1996trace Table 7.3 p.134); EFSA AIs 1.3 / 1.6 mg (efsa2017drv) as a check scenario;
#   manganese 3 mg AI (efsa2013manganese; see report);
#   fibre >= 25 g naturally occurring (who2023carbohydrate Rec. 4 p.22; individual target);
#   LA >= 2.5 %E and ALA >= 0.5 %E (fao2010fats p.58, from DACH 2000: SECONDARY), at 9 kcal/g;
#   total fat >= 15 %E, Tier 4 only (fao2010fats p.55, L-AMDR).
EXTRA_REQ = {"potassium": (3510, 3510), "phosphorus": (550, 550), "copper": (1.15, 1.35),
             "manganese": (3.0, 3.0), "fibre": (25.0, 25.0)}
COPPER_EFSA = (1.3, 1.6)
EFA_PCT = {"LA": 0.025, "ALA": 0.005}
FAT_MIN_PCT = {"F": 0.20, "M": 0.15}  # fao2010fats p.14: 20 %E women of reproductive age, 15 %E most individuals
KCAL_PER_G_FAT = 9.0
# FAO/WHO set zinc, magnesium and vitamin K per kg of body weight for 55 kg (women) and 65 kg (men)
# (faowho2004vitmin Table 12.4 p.240 zinc; Table 11.2 magnesium; vitamin K 1 ug/kg); the reference
# weights used for energy and protein are 58.5 / 68.1 kg (efsa2017drv). Base case (decided 2026-12-20, SN8-D2):
# the three values are scaled to the reference weights; the unscaled FAO/WHO values are an alternative.
FAO_WEIGHT = {"F": 55.0, "M": 65.0}
WEIGHT_SCALED = ("zinc", "magnesium", "vitK")

# Cooking (decided 2026-12-19): staples counted cooked with USDA true-retention factors
# (usda2007retention, Release 6; factor = nutrient in cooked food / nutrient in raw food, weight
# change included, so it multiplies RAW mass x RAW composition). Vegetables stay raw.
# No USDA factor exists for vitamin E, vitamin K, pantothenic acid, manganese, protein, amino
# acids, fibre, fat or energy: these are assumed fully retained (OUR ASSUMPTION; optimistic for
# vitamin E and pantothenic acid, which set the Tier 2 area).
RETN_CODE = {"soybean": 541,               # LEGUMES, CKD 2/2.5HRS, BOILED, DRAINED (longest plain-boiled, drained class)
             "peanut (low light)": 2203,   # NUTS, ROASTED
             "peanut (high light)": 2203,
             "wheat": 301,                 # FLOUR/MEAL, BAKED (no whole-grain kernel entry)
             "potato": 3307,               # POTATOES, BOILED IN SKIN
             "sweet potato": 3707}         # SWEETPOTATOES, BOILED IN SKIN
SOY_SHORT_BOIL = 501                       # LEGUMES, CKD 15/20MIN, BOILED, DRAINED (sensitivity)
RETN_NUTR = {"vitA_RE": "Vitamin A, RE", "vitC": "Vitamin C, total ascorbic acid", "thiamin": "Thiamin",
             "riboflavin": "Riboflavin", "niacin": "Niacin", "vitB6": "Vitamin B-6", "folate": "Folate, food",
             "calcium": "Calcium, Ca", "iron": "Iron, Fe", "magnesium": "Magnesium, Mg", "zinc": "Zinc, Zn",
             "potassium": "Potassium, K", "phosphorus": "Phosphorus, P", "copper": "Copper, Cu"}
_RETN_CSV = SOURCES / "24660888" / "NutrientRetention.csv"


def retention_table():
    t = {}
    with open(_RETN_CSV, encoding="latin-1") as fh:
        for r in csv.DictReader(fh):
            try:
                v = float(r["Retn_Factor"]) / 100.0
            except ValueError:  # CSV defects (code 5005 shifted columns; blanks) in rows not used here
                continue
            t.setdefault(int(r["Retn_Code"]), {})[r["NutrDesc"]] = v
    used = set(RETN_CODE.values()) | {SOY_SHORT_BOIL}
    assert all(len(t[c]) >= 20 for c in used), "incomplete retention rows for a code used"
    return t


def retention(table, code, key):
    """Fraction retained; 1.0 for raw (code None) or where USDA gives no factor."""
    if code is None or key not in RETN_NUTR:
        return 1.0
    return table[code].get(RETN_NUTR[key], 1.0)

HERE = Path(__file__).resolve().parent
DB = HERE.parent / "food_data.duckdb"
OUT = HERE / "results_a8_example.csv"
OUT_MIX = HERE / "results_a8_example_mix.csv"
OUT_COVER = HERE / "results_a8_example_cover.csv"

# ---------------------------------------------------------------------------
# Crops measured under lamps. Edible yield per m2 of GROWING area per day, with
# the canopy daily light integral (mol PAR m-2 d-1) at which it was obtained.
# basis: "DM" = edible dry matter (converted to fresh with USDA water),
#        "FW" = fresh weight as harvested.
# ---------------------------------------------------------------------------
CROPS = [
    dict(crop="lettuce", src="wheeler2008crop", loc="Table 2 p.711; methods p.709",
         usda="Lettuce, green leaf, raw", basis="DM", y=7.1, dli=16.8, photo=16,
         temp="23 constant", co2="1000-1200", light="HPS or MH",
         note="Waldmann's Green, NFT, 20 m2 on 4 shelves"),
    dict(crop="dwarf tomato", src="karpe2024dynamic", loc="Abstract; Sec 3.3 p.6; Table 1 p.5",
         usda="Tomatoes, red, ripe, raw, year round average", basis="FW", y=11100 / 100, dli=14.4,
         photo=16, temp="22/19", co2="800", light="red-blue LED",
         note="red-ripe fruit, 100 plants/m2, 100 d from transplant (19-d nursery excluded), border rows"),
    dict(crop="soybean", src="righini2024soybean", loc="Table 2; Results p.6256; Table 4",
         usda="Soybeans, mature seeds, raw", basis="DM", y=655 / 99, dli=2193 / 99, photo=13,
         temp="24/22", co2="800", light="LED (PAR + far-red)",
         note="Obelix, best treatment, 99 d from sowing; DLI = upper end of stated cumulative PAR 2042-2193 / 99 d (CHECK per-treatment value)"),
    dict(crop="peanut (low light)", src="mortley2001peanut", loc="Table 2 p.333; p.328",
         usda="Peanuts, all types, raw", basis="FW", y=249 / 110, dli=350 * 12 * 3600 / 1e6, photo=12,
         temp="28/22", co2="400-1600 (no effect on seed yield)", light="fluorescent + incandescent",
         note="mature seed, 110 DAP, moisture basis not stated (pods dried 35 C), area basis not stated"),
    dict(crop="peanut (high light)", src="mortley2001peanut", loc="Table 2 p.333; p.328",
         usda="Peanuts, all types, raw", basis="FW", y=317 / 110, dli=700 * 12 * 3600 / 1e6, photo=12,
         temp="28/22", co2="400-1600 (no effect on seed yield)", light="fluorescent + incandescent",
         note="as above"),
    dict(crop="potato", src="wheeler2008crop", loc="Table 2 p.711; methods pp.707-708",
         usda="Potatoes, flesh and skin, raw", basis="DM", y=18.4, dli=42.2, photo=12,
         temp="20/16", co2="1000-1200", light="HPS + MH",
         note="best NASA chamber run; 12 h (16 h from day 65 in one study)"),
    dict(crop="sweet potato", src="hill1992roots", loc="Table 1 p.(5)126; Table 3 p.(5)128",
         usda="Sweet potato, raw, unprepared (Includes foods for USDA's Food Distribution Program)", basis="DM", y=1644 / 120, dli=960 * 14 * 3600 / 1e6,
         photo=14, temp="28/22", co2="ambient", light="fluorescent + incandescent",
         note="storage roots, 120 d; attribution inconsistent in source (Table 1 'This Report', Table 3 ref 11); edge treatment not stated"),
    dict(crop="baby kale", src="zauli2024ejhs", loc="pp.3-4 (methods, results); energy p.4",
         usda="Kale, raw", basis="FW", y=4060 / 21, dli=220 * 16 * 3600 / 1e6, photo=16,
         temp="24/21", co2="850", light="LED (red-blue, some with white)",
         note="baby leaf, 21 d from sowing (no nursery), 1,950 plants/m2, best spectra; yield = leaf FW per plant x density; one cycle; USDA mature-kale composition"),
    dict(crop="pak choi", src="susilo2025pakchoi", loc="pp.2-3 (methods); p.14",
         usda="Cabbage, chinese (pak-choi), raw", basis="FW", y=50 * 44 / 32, dli=18.9, photo=21,
         temp="24", co2="800", light="red-white LED",
         note="'Hybrid Special', 50 g FW/plant at DLI 18.9 (21 h), 44 plants/m2 as stated (inconsistent with 33 plants on 1.04 m2), 32 d from sowing incl. 11-d nursery (area not stated)"),
    # Spinach (added 2026-12-19): baumbauer2019leafy Table 1 p.2160 (DW per plant at DLI 14 and 8),
    # Plant culture p.2160 (thinned to 50 seedlings per flat, ~700/m2; harvest 28 DAS; no nursery),
    # Growth conditions p.2159-2160 (20 C, 12 h, fluorescent + incandescent; CO2 not stated).
    # DM basis because FW is sensitive to water status (authors, Discussion p.2160).
    # Calcium counted as ZERO (poorly absorbed: heaney1988spinach; weaver1999calcium Table 2).
    dict(crop="spinach (high light)", src="baumbauer2019leafy", loc="Table 1 p.2160; p.2160",
         usda="Spinach, raw", basis="DM", y=0.189 * 700 / 28, dli=14.0, photo=12,
         temp="20", co2="not stated", light="fluorescent + incandescent",
         note="'Space' F1, baby leaf, 28 d from sowing, ~700 plants/m2, one study (4 replications)", zero=("calcium",)),
    dict(crop="spinach (low light)", src="baumbauer2019leafy", loc="Table 1 p.2160; p.2160",
         usda="Spinach, raw", basis="DM", y=0.133 * 700 / 28, dli=8.0, photo=12,
         temp="20", co2="not stated", light="fluorescent + incandescent",
         note="as above, DLI 8", zero=("calcium",)),
    dict(crop="wheat", src="wheeler2008crop", loc="Table 2 p.711",
         usda="Wheat, hard red winter", basis="DM", y=11.3, dli=67.0, photo=20,
         temp="see source", co2="1000-1200", light="HPS",
         note="Yecora Rojo, NFT"),
]

# Indispensable amino acids: USDA SR nutrient ids (g per 100 g food).
AA_ID = dict(His=1221, Ile=1212, Leu=1213, Lys=1214, Met=1215, Cys=1216, Phe=1217, Tyr=1218,
             Thr=1211, Trp=1210, Val=1219)
# fao2013protein Table 5 (printed p.29), older child, adolescent, adult; mg per g protein.
PATTERN = dict(His=16, Ile=30, Leu=61, Lys=48, SAA=23, AAA=41, Thr=25, Trp=6.6, Val=40)

# True faecal protein digestibility per food, applied to every amino acid (FAO 2013
# interim rule, fao2013protein p.5 and p.37). Source: who2007protein Ch. 6, Table 5,
# p.96 (values measured in humans, taken by WHO from FAO/WHO 1991: SECONDARY; raw or
# cooked not stated). Table 5 has no potato, sweet potato, lettuce, tomato, kale or pak choi: for these
# we assign the lowest value in the table (corn, cereal, 70%) as a conservative
# assumption (OUR CHOICE), with 85% as a sensitivity case.
UNLISTED_DIG = 0.70
DIGESTIBILITY = {
    "soybean": 0.86,               # "Soy flour" (whole soybean not listed)
    "peanut (low light)": 0.94,    # "Peanuts"
    "peanut (high light)": 0.94,
    "wheat": 0.86,                 # "Wheat, whole"
    "lettuce": None, "dwarf tomato": None, "potato": None, "sweet potato": None,
    "baby kale": None, "pak choi": None, "spinach (high light)": None, "spinach (low light)": None,
}

# Food groups and intake upper limits (fresh g per day). Base set: rockstrom2025eatlancet
# Table 1 p.1632 (planetary health diet, adults, population level, ~2,400 kcal/d; health
# targets for a flexitarian diet, not edibility limits). Whole grains are limited by
# their share of energy (20-50%; upper end used). Appendix 1 (eatlancet appendix,
# Table DP1 p.24) gives a vegan EXAMPLE without ranges, inside these ranges; only the
# tuber limit (app. p.15) and the grain-energy ceiling carry a stated health reason.
GROUP = {"spinach (high light)": "vegetables", "spinach (low light)": "vegetables", "lettuce": "vegetables", "dwarf tomato": "vegetables", "baby kale": "vegetables", "pak choi": "vegetables", "soybean": "legumes",
         "peanut (low light)": "nuts and peanuts", "peanut (high light)": "nuts and peanuts",
         "potato": "tubers", "sweet potato": "tubers", "wheat": "whole grains"}
LIMITS = {
    "EAT-Lancet Table 1 (flexitarian)": {"vegetables": 600, "tubers": 100, "legumes": 150,
                                         "nuts and peanuts": 75, "whole grains": ("kcal_share", 0.50)},
    "none": {},
}
EAT_REF_KCAL = 2400
LIMITS["EAT-Lancet fixed (not scaled)"] = dict(LIMITS["EAT-Lancet Table 1 (flexitarian)"])
LIMITS["EAT-Lancet Table 1 (flexitarian)"]["_scale"] = True
# Cap on any single vegetable (our assumption, shown as a range; no tolerance study found;
# context: fu2018 Table 2, 325 g/d of several leafy vegetables combined; ewert2022bvad
# Table 4-58, single leafy vegetable <= 0.046 kg/CM-d; masuda2005ceef p.64).
for _cap in (300, 150):
    LIMITS[f"EAT-Lancet + {_cap} g per vegetable"] = dict(LIMITS["EAT-Lancet Table 1 (flexitarian)"], per_vegetable=_cap)
BASE_LIMITS = "EAT-Lancet Table 1 (flexitarian)"  # decided 2026-12-05 (option A); appendix 1 has no vegan ranges

# Photons reaching the crop per joule of lamp electricity, eta x delta (umol/J).
# 1.14: measured in a small vertical farm (zauli2024ejhs: 220 umol x 16 h x 21 d /
#       64.7 kWh per m2 and cycle, our arithmetic; 1.17 at 63.4 kWh);
# 1.8:  3.0 umol/J x delta 0.6 (righini2024soybean ratio, our arithmetic);
# 2.96: 3.7 umol/J x delta 0.8 (ewert2022bvad nominal delivery).
ETA_DELTA = {"measured (zauli2024ejhs)": 1.14, "3.0 x 0.6": 1.8, "3.7 x 0.8": 2.96}

MICRO = ["vitA_RE", "vitE", "vitK", "vitC", "thiamin", "riboflavin", "niacin", "vitB6",
         "pantothenate", "folate", "calcium", "magnesium", "iron", "zinc"]
TIER1 = ["vitC", "vitA_RE", "vitK", "folate"]


def aa_profile(con, fdc_desc):
    fdc = con.execute("SELECT fdc_id FROM usda_sr.food WHERE description = ?", [fdc_desc]).fetchone()[0]
    vals = dict(con.execute("SELECT nutrient_id, amount FROM usda_sr.food_nutrient WHERE fdc_id=?",
                            [fdc]).fetchall())
    missing = [k for k, v in AA_ID.items() if v not in vals]
    g = {k: vals.get(v, 0.0) * 10.0 for k, v in AA_ID.items()}  # g per kg food
    out = {k: g[k] for k in ["His", "Ile", "Leu", "Lys", "Thr", "Trp", "Val"]}
    out["SAA"] = g["Met"] + g["Cys"]
    out["AAA"] = g["Phe"] + g["Tyr"]
    return out, missing


def load(con):
    crops = []
    for c in CROPS:
        p = usda_profile(con, desc_exact=c["usda"])
        water = p["water"] / 10.0  # g per 100 g
        if c["basis"] == "DM":
            kg_fresh_d = c["y"] / 1000.0 / (1 - water / 100.0)
        else:
            kg_fresh_d = c["y"] / 1000.0
        aa, miss = aa_profile(con, c["usda"])
        fdc = con.execute("SELECT fdc_id FROM usda_sr.food WHERE description = ?", [c["usda"]]).fetchone()[0]
        ev = dict(con.execute("SELECT nutrient_id, amount FROM usda_sr.food_nutrient WHERE fdc_id = ?",
                              [fdc]).fetchall())
        missing = [k for k, v in EXTRA_NID.items() if v not in ev]
        if missing:
            raise SystemExit(f"USDA has no {missing} for {c['usda']}")
        for k, v in EXTRA_NID.items():
            p[k] = ev[v] * 10.0  # per kg
        crops.append(dict(c, p=p, aa=aa, aa_missing=miss, kg_m2_yr=kg_fresh_d * 365.0,
                          water=water))
    return crops


_RT = None


def rows_for(crops, sex, tier, kcal, iron, zinc, vitA, protein_form="FAO2013", unlisted=None, calcium=None,
             folate_factor=1.0, cooking="base", copper=None, weight_scale=True, drop=()):
    """Return (names, supply matrix per m2 per year, requirement per year).
    protein_form "FAO2013": total protein >= R and digestible AA_j >= pattern_j R (DIAAS rule);
    "WHO2007": digestible protein >= R and digestible AA_j >= pattern_j R (PD-CAAS rule:
    score truncated at 1 before multiplying by digestibility; our derivation)."""
    udig = UNLISTED_DIG if unlisted is None else unlisted

    def d(crop):
        v = DIGESTIBILITY[crop]
        return udig if v is None else v

    global _RT
    if _RT is None:
        _RT = retention_table()
    codes = {} if cooking == "raw" else dict(RETN_CODE)
    if cooking == "soy short boil":
        codes["soybean"] = SOY_SHORT_BOIL

    def kept(c, n):
        return retention(_RT, codes.get(c["crop"]), n)

    req = requirement_vector(sex, kcal, iron, zinc)
    k = 0 if sex == "F" else 1
    for n, v in EXTRA_REQ.items():
        req[n] = v[k]
    if copper:
        req["copper"] = copper[k]
    if weight_scale:
        for n in WEIGHT_SCALED:
            req[n] = req[n] * I.BODY_WEIGHT[sex] / FAO_WEIGHT[sex]
    if calcium:
        req["calcium"] = calcium  # efsa2015calcium Table 8 p.40: PRI 950 mg/d, adults >= 25 y
    names, b, rows = [], [], []

    def add(name, vec, need):
        names.append(name); rows.append(vec); b.append(need)

    targets = TIER1 if tier == 1 else MICRO + list(EXTRA_REQ)
    targets = [n for n in targets if n not in drop]  # e.g. iron not targeted: report the supply instead (2026-12-20)
    for n in targets:
        vec = [0.0 if n in c.get("zero", ()) else
               c["kg_m2_yr"] * (vitA_RE(c["p"], vitA) if n == "vitA_RE" else c["p"][n]) * kept(c, n)
               for c in crops]
        if n == "folate":  # extra loss for crops eaten raw (faowho2004vitmin pp.289, 326); sensitivity
            vec = [v * (folate_factor if codes.get(c["crop"]) is None else 1.0) for v, c in zip(vec, crops)]
        add(n, vec, req[n] * 365.0)
    if tier >= 2:  # essential fatty acids, % of the energy requirement (g at 9 kcal/g)
        for n, pct in EFA_PCT.items():
            add(n, [c["kg_m2_yr"] * c["p"][n] for c in crops], pct * kcal / KCAL_PER_G_FAT * 365.0)
    if tier == 4:  # total fat >= 15 %E (L-AMDR)
        add("fat", [c["kg_m2_yr"] * c["p"]["fat"] for c in crops], FAT_MIN_PCT[sex] * kcal / KCAL_PER_G_FAT * 365.0)
    if tier >= 2:
        R = req["protein"]  # g per day
        f = (lambda c: 1.0) if protein_form == "FAO2013" else (lambda c: d(c["crop"]))
        add("protein", [c["kg_m2_yr"] * c["p"]["protein"] * f(c) for c in crops], R * 365.0)
        for aa, mg_per_g in PATTERN.items():
            vec = [c["kg_m2_yr"] * c["aa"][aa] * 1000.0 * d(c["crop"]) for c in crops]  # mg
            add(f"dig_{aa}", vec, mg_per_g * R * 365.0)
    if tier >= 3:
        share = 0.5 if tier == 3 else 1.0
        add("kcal", [c["kg_m2_yr"] * c["p"]["kcal"] for c in crops], share * kcal * 365.0)
    return names, np.array(rows), np.array(b)


def limit_rows(crops, limits, kcal_ref):
    """Upper limits per food group as rows of A_ub x <= b_ub (per year)."""
    A, ub = [], []
    # Group limits in g/day are for the Commission's ~2,400 kcal reference; scaled in proportion to the
    # person's energy requirement (decided 2026-12-19; rockstrom2025eatlancet p.1633: "approximate ranges
    # and proportions, allowing for potential substitutions to accommodate different total energy
    # intakes"). The per-vegetable cap is an absolute assumption and is not scaled.
    f = kcal_ref / EAT_REF_KCAL if limits.get("_scale", False) else 1.0
    for grp, lim in limits.items():
        if grp == "_scale":
            continue
        if grp == "per_vegetable":  # cap on any ONE vegetable species, fresh g per day (assumption, 2026-12-19);
            # entries of the same species at different light levels share one cap (SN7 fix)
            species = {}
            for j, c in enumerate(crops):
                if GROUP[c["crop"]] == "vegetables":
                    species.setdefault(c["crop"].split(" (")[0], []).append(j)
            for idx in species.values():
                row = np.zeros(len(crops))
                for j in idx:
                    row[j] = crops[j]["kg_m2_yr"] * 1000.0
                A.append(row); ub.append(lim * 365.0)
            continue
        idx = [j for j, c in enumerate(crops) if GROUP[c["crop"]] == grp]
        if not idx:
            continue
        row = np.zeros(len(crops))
        if isinstance(lim, tuple):  # share of energy
            for j in idx:
                row[j] = crops[j]["kg_m2_yr"] * crops[j]["p"]["kcal"]
            A.append(row); ub.append(lim[1] * kcal_ref * 365.0)
        else:  # fresh g per day
            for j in idx:
                row[j] = crops[j]["kg_m2_yr"] * 1000.0
            A.append(row); ub.append(lim * f * 365.0)
    return A, ub


def minimise(crops, names, S, b, objective, limits=None, kcal_ref=2400):
    cost = np.array([1.0 if objective == "area" else c["dli"] for c in crops])
    A, ub = [-S], [-b]
    if limits:
        LA, Lub = limit_rows(crops, limits, kcal_ref)
        if LA:
            A.append(np.array(LA)); ub.append(np.array(Lub))
    res = linprog(cost, A_ub=np.vstack(A), b_ub=np.concatenate(ub), bounds=[(0, None)] * len(crops),
                  method="highs")
    if not res.success:
        return None
    x = res.x
    got = S @ x
    ratio = got / b
    return dict(x=x, area=x.sum(), mol_d=float(sum(x[j] * crops[j]["dli"] for j in range(len(crops)))),
                binding=[names[i] for i in range(len(names)) if abs(ratio[i] - 1) < 1e-6])


def max_cover(crops, names, S, b, area_budget, limits=None, kcal_ref=2400):
    """max t s.t. S x >= t b, sum x <= budget, group limits, x >= 0, t <= 1 (our formulation)."""
    n = len(crops)
    c = np.zeros(n + 1); c[-1] = -1.0
    A = np.hstack([-S, b.reshape(-1, 1)])           # -S x + t b <= 0
    A = np.vstack([A, np.r_[np.ones(n), 0.0]])      # sum x <= budget
    ub = np.r_[np.zeros(len(b)), area_budget]
    if limits:
        LA, Lub = limit_rows(crops, limits, kcal_ref)
        if LA:
            A = np.vstack([A, np.hstack([np.array(LA), np.zeros((len(LA), 1))])])
            ub = np.r_[ub, Lub]
    res = linprog(c, A_ub=A, b_ub=ub, bounds=[(0, None)] * n + [(0, 1)], method="highs")
    if not res.success:
        return None
    x, t = res.x[:-1], res.x[-1]
    ratio = (S @ x) / b
    return dict(x=x, t=t, limiting=[names[i] for i in range(len(names)) if abs(ratio[i] - t) < 1e-6])


def lamp_kwh(mol_d, eta_delta):
    return mol_d * 365.0 / (3.6 * eta_delta)  # Eq. 2 with delivery factor


def main():
    con = duckdb.connect(str(DB), read_only=True)
    crops = load(con)
    con.close()
    # Base case 1:14 / 1:28, recommended for mixed vegetable diets (faowho2004vitmin p.26);
    # the Annex factors 1:6 / 1:12 are run as an alternative (decided 2026-12-06).
    vitA = I.VITA_FACTORS["1:14/1:28 (p.26)"]
    print("A8  crops (fresh kg/m2/yr, DLI, photoperiod, kcal/m2/d):")
    for c in crops:
        kcal_d = c["kg_m2_yr"] * c["p"]["kcal"] / 365.0
        print(f"  {c['crop']:<20}{c['kg_m2_yr']:7.1f}{c['dli']:7.1f}{c['photo']:4d} h{kcal_d:7.0f}"
              f"  water {c['water']:.0f}%  AA missing: {c['aa_missing'] or '-'}")

    base = dict(cook="base", cu=None, iron="iron_5", zinc="zinc_low", limits=BASE_LIMITS, pform="FAO2013", unl=None, ca=None,
                fol=1.0, va=vitA, ws=True, drop=())
    scen = []
    for pal in I.PAL:
     for sex in ["F", "M"]:
         for tier in [1, 2, 3, 4]:
             scen.append(dict(base, pal=pal, kcal=I.kcal_for(sex, pal), name="base", sex=sex, tier=tier))
             scen.append(dict(base, pal=pal, kcal=I.kcal_for(sex, pal), name="no intake limits", sex=sex, tier=tier, limits="none"))
         for tier in [2, 3, 4]:
             scen += [dict(base, pal=pal, kcal=I.kcal_for(sex, pal), name="iron not targeted (supply reported)", sex=sex, tier=tier, drop=("iron",)),
                      dict(base, pal=pal, kcal=I.kcal_for(sex, pal), name="iron 10%", sex=sex, tier=tier, iron="iron_10"),
                      dict(base, pal=pal, kcal=I.kcal_for(sex, pal), name="zinc moderate", sex=sex, tier=tier, zinc="zinc_moderate"),
                      dict(base, pal=pal, kcal=I.kcal_for(sex, pal), name="unlisted digestibility 85%", sex=sex, tier=tier, unl=0.85),
                      dict(base, pal=pal, kcal=I.kcal_for(sex, pal), name="protein WHO 2007 form", sex=sex, tier=tier, pform="WHO2007"),
                      dict(base, pal=pal, kcal=I.kcal_for(sex, pal), name="calcium 950 mg (EFSA)", sex=sex, tier=tier, ca=950),
                      dict(base, pal=pal, kcal=I.kcal_for(sex, pal), name="calcium 950 mg, iron 10%", sex=sex, tier=tier, ca=950, iron="iron_10"),
                      dict(base, pal=pal, kcal=I.kcal_for(sex, pal), name="unlisted digestibility 85%, iron 10%", sex=sex, tier=tier, unl=0.85, iron="iron_10"),
                      dict(base, pal=pal, kcal=I.kcal_for(sex, pal), name="protein WHO 2007 form, iron 10%", sex=sex, tier=tier, pform="WHO2007", iron="iron_10")]
         for tier in [1, 2, 3, 4]:
             scen += [dict(base, pal=pal, kcal=I.kcal_for(sex, pal), name="folate 50% lost from vegetables", sex=sex, tier=tier, fol=0.5),
                      dict(base, pal=pal, kcal=I.kcal_for(sex, pal), name="vitamin A 1:6/1:12", sex=sex, tier=tier, va=I.VITA_FACTORS["RE 1:6/1:12 (Annex)"]),
                      dict(base, pal=pal, kcal=I.kcal_for(sex, pal), name="folate 50% lost from vegetables, iron 10%", sex=sex, tier=tier, fol=0.5, iron="iron_10"),
                      dict(base, pal=pal, kcal=I.kcal_for(sex, pal), name="vitamin A 1:6/1:12, iron 10%", sex=sex, tier=tier, iron="iron_10",
                           va=I.VITA_FACTORS["RE 1:6/1:12 (Annex)"])]
         for tier in [1, 2, 3, 4]:
             scen += [dict(base, pal=pal, kcal=I.kcal_for(sex, pal), name="all crops raw", sex=sex, tier=tier, cook="raw"),
                      dict(base, pal=pal, kcal=I.kcal_for(sex, pal), name="soybean boiled 15/20 min", sex=sex, tier=tier, cook="soy short boil"),
                      dict(base, pal=pal, kcal=I.kcal_for(sex, pal), name="soybean boiled 15/20 min, iron 10%", sex=sex, tier=tier, cook="soy short boil", iron="iron_10"),
                      dict(base, pal=pal, kcal=I.kcal_for(sex, pal), name="zinc moderate, iron 10%", sex=sex, tier=tier, zinc="zinc_moderate", iron="iron_10"),
                      dict(base, pal=pal, kcal=I.kcal_for(sex, pal), name="woman's iron-rich food limits as man's", sex=sex, tier=tier, fem_eq=(sex == "F")),
                      dict(base, pal=pal, kcal=I.kcal_for(sex, pal), name="woman's iron-rich food limits as man's, iron 10%", sex=sex, tier=tier, fem_eq=(sex == "F"), iron="iron_10"),
                      dict(base, pal=pal, kcal=I.kcal_for(sex, pal), name="EAT-Lancet limits fixed", sex=sex, tier=tier, limits="EAT-Lancet fixed (not scaled)"),
                      dict(base, pal=pal, kcal=I.kcal_for(sex, pal), name="copper EFSA AI", sex=sex, tier=tier, cu=COPPER_EFSA),
                      dict(base, pal=pal, kcal=I.kcal_for(sex, pal), name="copper EFSA AI, iron 10%", sex=sex, tier=tier, cu=COPPER_EFSA, iron="iron_10"),
                      dict(base, pal=pal, kcal=I.kcal_for(sex, pal), name="zinc, magnesium, vitamin K unscaled (55/65 kg)", sex=sex, tier=tier, ws=False),
                      dict(base, pal=pal, kcal=I.kcal_for(sex, pal), name="zinc, magnesium, vitamin K unscaled (55/65 kg), iron 10%", sex=sex, tier=tier, ws=False, iron="iron_10"),
                      dict(base, pal=pal, kcal=I.kcal_for(sex, pal), name="all crops raw, iron 10%", sex=sex, tier=tier, cook="raw", iron="iron_10"),
                      dict(base, pal=pal, kcal=I.kcal_for(sex, pal), name="EAT-Lancet limits fixed, iron 10%", sex=sex, tier=tier, limits="EAT-Lancet fixed (not scaled)", iron="iron_10")]
         for tier in [1, 2, 3, 4]:
             for ky, kn in ((54.0, "best"), (45.0, "mean")):
                 scen.append(dict(base, pal=pal, kcal=I.kcal_for(sex, pal), name=f"kale {ky:.0f} kg/yr (companion trial, {kn})", sex=sex, tier=tier, kale=ky))
                 scen.append(dict(base, pal=pal, kcal=I.kcal_for(sex, pal), name=f"kale {ky:.0f} kg/yr (companion trial, {kn}), iron 10%", sex=sex, tier=tier, kale=ky, iron="iron_10"))
         for tier in [1, 2, 3, 4]:
             for cap in (300, 150):
                 scen.append(dict(base, pal=pal, kcal=I.kcal_for(sex, pal), name=f"{cap} g per vegetable", sex=sex, tier=tier,
                                  limits=f"EAT-Lancet + {cap} g per vegetable"))
                 scen.append(dict(base, pal=pal, kcal=I.kcal_for(sex, pal), name=f"{cap} g per vegetable, iron 10%", sex=sex, tier=tier, iron="iron_10",
                                  limits=f"EAT-Lancet + {cap} g per vegetable"))

    out, mix = [], []
    for s in scen:
        # kale-yield alternative (SN6-N20, decided 2026-12-20): companion trial zauli2024kale p.6, Fig.4A
        # (54 kg/m2/yr best spectrum, 45 mean of the other three; 215 umol x 16 h = 12.384 mol/d)
        cr = crops if not s.get("kale") else [dict(c, kg_m2_yr=s["kale"], dli=12.384) if c["crop"] == "baby kale" else c
                                             for c in crops]
        names, S, b = rows_for(cr, s["sex"], s["tier"], s["kcal"], s["iron"], s["zinc"], s["va"],
                               s["pform"], s["unl"], s["ca"], s["fol"], s["cook"], s["cu"], s["ws"], s["drop"])
        for obj in ["area", "light"]:
            lim = LIMITS[s["limits"]]
            if s.get("fem_eq"):  # woman's iron-rich food limits equal to the man's (rockstrom2025eatlancetapp p.29)
                f_m = I.kcal_for("M", s["pal"]) / EAT_REF_KCAL
                lim = {k: (v * f_m if k in ("vegetables", "legumes", "nuts and peanuts") else
                           (v * s["kcal"] / EAT_REF_KCAL if not isinstance(v, tuple) and k != "_scale" else v))
                       for k, v in lim.items() if k != "_scale"}
            r = minimise(cr, names, S, b, obj, lim, s["kcal"])
            row = dict(scenario=s["name"], pal=s["pal"], sex=s["sex"], tier=s["tier"], kcal=s["kcal"], objective=obj)
            if r is None:
                out.append({**row, "m2": "infeasible"})
                print(f"{s['name']:<27}{s['sex']} T{s['tier']} {s['kcal']} min-{obj:<5} INFEASIBLE")
                continue
            kwh = {f"MWh @{v}": round(lamp_kwh(r["mol_d"], v) / 1000, 2) for v in ETA_DELTA.values()}
            photos = sorted({cr[j]["photo"] for j in range(len(cr)) if r["x"][j] > 1e-6})
            codes = {} if s["cook"] == "raw" else dict(RETN_CODE)
            if s["cook"] == "soy short boil":
                codes["soybean"] = SOY_SHORT_BOIL
            sup = {n: round(sum(r["x"][j] * c["kg_m2_yr"] * c["p"][n] * retention(_RT, codes.get(c["crop"]), n)
                                for j, c in enumerate(cr)) / 365.0, 2) for n in ("manganese", "phosphorus", "iron")}
            out.append({**row, "m2": round(r["area"], 2), "mol_per_d": round(r["mol_d"], 1),
                        "manganese_mg_d": sup["manganese"], "phosphorus_mg_d": sup["phosphorus"], "iron_mg_d": sup["iron"],
                        "photoperiods_h": "/".join(map(str, photos)), "binding": ";".join(r["binding"]), **kwh})
            for j, c in enumerate(cr):
                if r["x"][j] > 1e-6:
                    mix.append({**row, "crop": c["crop"], "m2": round(r["x"][j], 3),
                                "g_fresh_per_day": round(r["x"][j] * c["kg_m2_yr"] * 1000 / 365, 0)})
            print(f"{s['name']:<27}{s['sex']} T{s['tier']} {s['kcal']} min-{obj:<5} {r['area']:7.2f} m2 "
                  f"{r['mol_d']:7.1f} mol/d  photo {photos} [{', '.join(r['binding'])}] "
                  + ", ".join(f"{cr[j]['crop']} {r['x'][j]:.2f} ({r['x'][j] * cr[j]['kg_m2_yr'] * 1000 / 365:.0f} g/d)"
                              for j in range(len(cr)) if r['x'][j] > 1e-6))

    cover = []
    for pal in I.PAL:
     for sex in ["F", "M"]:
        kc = I.kcal_for(sex, pal)
        for tier in [1, 2, 4]:
            names, S, b = rows_for(crops, sex, tier, kc, "iron_5", "zinc_low", vitA)
            for budget in [0.5, 1.0, 2.0, 5.0, 1e5]:
                r = max_cover(crops, names, S, b, budget, LIMITS[BASE_LIMITS], kc)
                mol_d = float(sum(r["x"][j] * crops[j]["dli"] for j in range(len(crops))))
                cover.append(dict(pal=pal, kcal=kc, sex=sex, tier=tier, budget_m2=budget, min_share=round(r["t"], 3),
                                  limiting=";".join(r["limiting"]), mol_per_d=round(mol_d, 1),
                                  **{c["crop"]: round(r["x"][j], 3) for j, c in enumerate(crops)}))
                print(f"cover {sex} T{tier} {budget} m2: {100 * r['t']:.0f}% [{', '.join(r['limiting'])}] "
                      + ", ".join(f"{crops[j]['crop']} {r['x'][j]:.2f}" for j in range(len(crops)) if r['x'][j] > 1e-6))

    for path, rows in [(OUT, out), (OUT_MIX, mix), (OUT_COVER, cover)]:
        keys = []
        for r in rows:
            for k in r:
                if k not in keys:
                    keys.append(k)
        with open(path, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=keys); w.writeheader(); w.writerows(rows)
    print("wrote", OUT.name, OUT_MIX.name, OUT_COVER.name)


if __name__ == "__main__":
    main()
