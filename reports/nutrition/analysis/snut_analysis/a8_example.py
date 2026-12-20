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
    "baby kale": None, "pak choi": None,
}

# Food groups and intake upper limits (fresh g per day). Base set: rockstrom2025eatlancet
# Table 1 p.1632 (planetary health diet, adults, population level, ~2,400 kcal/d; health
# targets for a flexitarian diet, not edibility limits). Whole grains are limited by
# their share of energy (20-50%; upper end used). Appendix 1 (eatlancet appendix,
# Table DP1 p.24) gives a vegan EXAMPLE without ranges, inside these ranges; only the
# tuber limit (app. p.15) and the grain-energy ceiling carry a stated health reason.
GROUP = {"lettuce": "vegetables", "dwarf tomato": "vegetables", "baby kale": "vegetables", "pak choi": "vegetables", "soybean": "legumes",
         "peanut (low light)": "nuts and peanuts", "peanut (high light)": "nuts and peanuts",
         "potato": "tubers", "sweet potato": "tubers", "wheat": "whole grains"}
LIMITS = {
    "EAT-Lancet Table 1 (flexitarian)": {"vegetables": 600, "tubers": 100, "legumes": 150,
                                         "nuts and peanuts": 75, "whole grains": ("kcal_share", 0.50)},
    "none": {},
}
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
        crops.append(dict(c, p=p, aa=aa, aa_missing=miss, kg_m2_yr=kg_fresh_d * 365.0,
                          water=water))
    return crops


def rows_for(crops, sex, tier, kcal, iron, zinc, vitA, protein_form="FAO2013", unlisted=None, calcium=None,
             folate_factor=1.0):
    """Return (names, supply matrix per m2 per year, requirement per year).
    protein_form "FAO2013": total protein >= R and digestible AA_j >= pattern_j R (DIAAS rule);
    "WHO2007": digestible protein >= R and digestible AA_j >= pattern_j R (PD-CAAS rule:
    score truncated at 1 before multiplying by digestibility; our derivation)."""
    udig = UNLISTED_DIG if unlisted is None else unlisted

    def d(crop):
        v = DIGESTIBILITY[crop]
        return udig if v is None else v

    req = requirement_vector(sex, kcal, iron, zinc)
    if calcium:
        req["calcium"] = calcium  # efsa2015calcium Table 8 p.40: PRI 950 mg/d, adults >= 25 y
    names, b, rows = [], [], []

    def add(name, vec, need):
        names.append(name); rows.append(vec); b.append(need)

    targets = TIER1 if tier == 1 else MICRO
    for n in targets:
        vec = [c["kg_m2_yr"] * (vitA_RE(c["p"], vitA) if n == "vitA_RE" else c["p"][n]) for c in crops]
        if n == "folate":  # share of raw-food folate retained (faowho2004vitmin pp.289, 326)
            vec = [v * folate_factor for v in vec]
        add(n, vec, req[n] * 365.0)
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
    for grp, lim in limits.items():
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
            A.append(row); ub.append(lim * 365.0)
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

    base = dict(kcal=2400, iron="iron_5", zinc="zinc_low", limits=BASE_LIMITS, pform="FAO2013", unl=None, ca=None,
                fol=1.0, va=vitA)
    scen = []
    for sex in ["F", "M"]:
        for tier in [1, 2, 3, 4]:
            scen.append(dict(base, name="base", sex=sex, tier=tier))
            scen.append(dict(base, name="no intake limits", sex=sex, tier=tier, limits="none"))
        for tier in [2, 3, 4]:
            scen += [dict(base, name="iron 10%", sex=sex, tier=tier, iron="iron_10"),
                     dict(base, name="zinc moderate", sex=sex, tier=tier, zinc="zinc_moderate"),
                     dict(base, name="unlisted digestibility 85%", sex=sex, tier=tier, unl=0.85),
                     dict(base, name="protein WHO 2007 form", sex=sex, tier=tier, pform="WHO2007"),
                     dict(base, name="calcium 950 mg (EFSA)", sex=sex, tier=tier, ca=950),
                     dict(base, name="calcium 950 mg, iron 10%", sex=sex, tier=tier, ca=950, iron="iron_10")]
        for tier in [1, 2, 3, 4]:
            scen += [dict(base, name="folate 50% lost", sex=sex, tier=tier, fol=0.5),
                     dict(base, name="vitamin A 1:6/1:12", sex=sex, tier=tier, va=I.VITA_FACTORS["RE 1:6/1:12 (Annex)"]),
                     dict(base, name="folate 50% lost, iron 10%", sex=sex, tier=tier, fol=0.5, iron="iron_10"),
                     dict(base, name="vitamin A 1:6/1:12, iron 10%", sex=sex, tier=tier, iron="iron_10",
                          va=I.VITA_FACTORS["RE 1:6/1:12 (Annex)"])]
        for tier in [3, 4]:
            for k in [2100, 2800]:
                scen.append(dict(base, name=f"{k} kcal", sex=sex, tier=tier, kcal=k))

    out, mix = [], []
    for s in scen:
        names, S, b = rows_for(crops, s["sex"], s["tier"], s["kcal"], s["iron"], s["zinc"], s["va"],
                               s["pform"], s["unl"], s["ca"], s["fol"])
        for obj in ["area", "light"]:
            r = minimise(crops, names, S, b, obj, LIMITS[s["limits"]], s["kcal"])
            row = dict(scenario=s["name"], sex=s["sex"], tier=s["tier"], kcal=s["kcal"], objective=obj)
            if r is None:
                out.append({**row, "m2": "infeasible"})
                print(f"{s['name']:<27}{s['sex']} T{s['tier']} {s['kcal']} min-{obj:<5} INFEASIBLE")
                continue
            kwh = {f"MWh @{v}": round(lamp_kwh(r["mol_d"], v) / 1000, 2) for v in ETA_DELTA.values()}
            photos = sorted({crops[j]["photo"] for j in range(len(crops)) if r["x"][j] > 1e-6})
            out.append({**row, "m2": round(r["area"], 2), "mol_per_d": round(r["mol_d"], 1),
                        "photoperiods_h": "/".join(map(str, photos)), "binding": ";".join(r["binding"]), **kwh})
            for j, c in enumerate(crops):
                if r["x"][j] > 1e-6:
                    mix.append({**row, "crop": c["crop"], "m2": round(r["x"][j], 3),
                                "g_fresh_per_day": round(r["x"][j] * c["kg_m2_yr"] * 1000 / 365, 0)})
            print(f"{s['name']:<27}{s['sex']} T{s['tier']} {s['kcal']} min-{obj:<5} {r['area']:7.2f} m2 "
                  f"{r['mol_d']:7.1f} mol/d  photo {photos} [{', '.join(r['binding'])}] "
                  + ", ".join(f"{crops[j]['crop']} {r['x'][j]:.2f} ({r['x'][j] * crops[j]['kg_m2_yr'] * 1000 / 365:.0f} g/d)"
                              for j in range(len(crops)) if r['x'][j] > 1e-6))

    cover = []
    for sex in ["F", "M"]:
        for tier in [1, 2, 4]:
            names, S, b = rows_for(crops, sex, tier, 2400, "iron_5", "zinc_low", vitA)
            for budget in [0.5, 1.0, 2.0, 5.0, 1e5]:
                r = max_cover(crops, names, S, b, budget, LIMITS[BASE_LIMITS], 2400)
                mol_d = float(sum(r["x"][j] * crops[j]["dli"] for j in range(len(crops))))
                cover.append(dict(sex=sex, tier=tier, budget_m2=budget, min_share=round(r["t"], 3),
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
