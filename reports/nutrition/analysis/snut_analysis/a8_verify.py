#!/usr/bin/env python3
"""
Independent check of a8_example.py. Re-derives, without importing a8 or inputs, the crop
yields (typed again from the sources), the USDA composition (own SQL), the requirement
values (typed again from faowho2004vitmin, efsa2015calcium, efsa2017drv, fao2013protein),
and checks, for every solution in results_a8_example_mix.csv, that:
  - every targeted requirement of its tier is met, with the scenario's iron, zinc, calcium,
    folate and vitamin A settings (all micronutrients, protein and the nine digestible
    indispensable amino acids),
  - the food-group intake limits hold,
  - the lamp electricity in results_a8_example.csv follows Eq. 2 with eta*delta;
and, for every coverage result in results_a8_example_cover.csv, that each targeted
requirement is supplied at least at the reported share and the area budget is respected.
It does not check that solutions are minimal or that the reported infeasible cases are
infeasible.
Run from the repository root.
"""
from pathlib import Path
import csv
import math
import duckdb

HERE = Path(__file__).resolve().parent
DB = HERE.parent / "food_data.duckdb"

# crop: (USDA description, edible yield g/m2/d, basis, canopy DLI mol/m2/d, digestibility)
Y = {
    "lettuce": ("Lettuce, green leaf, raw", 7.1, "DM", 16.8, 0.70),                          # wheeler2008 T2
    "dwarf tomato": ("Tomatoes, red, ripe, raw, year round average", 111.0, "FW", 14.4, 0.70),  # karpe 11.1 kg/100 d
    "soybean": ("Soybeans, mature seeds, raw", 655 / 99, "DM", 2193 / 99, 0.86),              # righini; WHO soy flour
    "peanut (low light)": ("Peanuts, all types, raw", 249 / 110, "FW", 15.12, 0.94),          # mortley2001
    "peanut (high light)": ("Peanuts, all types, raw", 317 / 110, "FW", 30.24, 0.94),
    "potato": ("Potatoes, flesh and skin, raw", 18.4, "DM", 42.2, 0.70),                      # wheeler2008 T2
    "sweet potato": ("Sweet potato, raw, unprepared (Includes foods for USDA's Food Distribution Program)",
                     1644 / 120, "DM", 48.384, 0.70),                                         # hill1992
    "wheat": ("Wheat, hard red winter", 11.3, "DM", 67.0, 0.86),                              # wheeler2008 T2; WHO whole wheat
    "baby kale": ("Kale, raw", 4060 / 21, "FW", 12.672, 0.70),                                 # zauli2024ejhs 4.06 kg/21 d
    "pak choi": ("Cabbage, chinese (pak-choi), raw", 2200 / 32, "FW", 18.9, 0.70),             # susilo2025 50 g x 44 /32 d
}
GROUP = {"lettuce": "veg", "dwarf tomato": "veg", "soybean": "leg", "peanut (low light)": "nut",
         "peanut (high light)": "nut", "potato": "tub", "sweet potato": "tub", "wheat": "grain",
         "baby kale": "veg", "pak choi": "veg"}
CAP_G = {"veg": 600, "tub": 100, "leg": 150, "nut": 75}
IDS = {"kcal": 1008, "protein": 1003, "water": 1051, "folate": 1177, "vitC": 1162, "vitK": 1185,
       "vitE": 1109, "thiamin": 1165, "riboflavin": 1166, "niacin": 1167, "vitB6": 1175,
       "pantothenate": 1170, "calcium": 1087, "magnesium": 1090, "iron": 1089, "zinc": 1095,
       "bcar": 1107, "acar": 1108, "bcryp": 1120,
       "His": 1221, "Ile": 1212, "Leu": 1213, "Lys": 1214, "Met": 1215, "Cys": 1216,
       "Phe": 1217, "Tyr": 1218, "Thr": 1211, "Trp": 1210, "Val": 1219}
# per day, (woman, man); faowho2004vitmin Annexes / chapter tables; calcium Table 4.2
RNI = {"vitA": (500, 600), "vitE": (7.5, 10.0), "vitK": (55, 65), "vitC": (45, 45), "thiamin": (1.1, 1.2),
       "riboflavin": (1.1, 1.3), "niacin": (14, 16), "vitB6": (1.3, 1.3), "pantothenate": (5.0, 5.0),
       "folate": (400, 400), "calcium": (1000, 1000), "magnesium": (220, 260)}
IRON = {5: (58.8, 27.4), 10: (29.4, 13.7)}
ZINC = {"low": (9.8, 14.0), "moderate": (4.9, 7.0)}
PROTEIN = (0.83 * 58.5, 0.83 * 68.1)          # g/d, EFSA PRI x reference weights
PATTERN = dict(His=16, Ile=30, Leu=61, Lys=48, SAA=23, AAA=41, Thr=25, Trp=6.6, Val=40)  # mg/g protein
TIER1 = ["vitC", "vitA", "vitK", "folate"]
MICRO = ["vitA", "vitE", "vitK", "vitC", "thiamin", "riboflavin", "niacin", "vitB6", "pantothenate",
         "folate", "calcium", "magnesium", "iron", "zinc"]


def comp(con, desc):
    fdc = con.execute("select fdc_id from usda_sr.food where description=?", [desc]).fetchone()[0]
    v = dict(con.execute("select nutrient_id, amount from usda_sr.food_nutrient where fdc_id=?", [fdc]).fetchall())
    return {k: v.get(i, 0.0) for k, i in IDS.items()}  # per 100 g


def settings(scen):
    return dict(iron=10 if "iron 10%" in scen else 5,
                zinc="moderate" if "zinc moderate" in scen else "low",
                ca=950 if "calcium 950" in scen else 1000,
                fol=0.5 if "folate 50%" in scen else 1.0,
                va=(1 / 6, 1 / 12) if "vitamin A 1:6" in scen else (1 / 14, 1 / 28),
                dig_unlisted=0.85 if "unlisted digestibility 85%" in scen else 0.70,
                who=("WHO 2007" in scen))


def supply(c, g, st):
    """Daily supply of each targeted quantity for grams-per-day mix g (crop -> g/d)."""
    out = {}
    for n in ["vitE", "vitK", "vitC", "thiamin", "riboflavin", "niacin", "vitB6", "pantothenate",
              "folate", "calcium", "magnesium", "iron", "zinc", "protein", "kcal"]:
        out[n] = sum(v * c[k][n] / 100 for k, v in g.items())
    out["folate"] *= st["fol"]
    fb, fo = st["va"]
    out["vitA"] = sum(v / 100 * (c[k]["bcar"] * fb + (c[k]["acar"] + c[k]["bcryp"]) * fo) for k, v in g.items())
    dig = {k: (st["dig_unlisted"] if Y[k][4] == 0.70 else Y[k][4]) for k in g}
    aa = {}
    for k, v in g.items():
        x = c[k]
        vals = dict(His=x["His"], Ile=x["Ile"], Leu=x["Leu"], Lys=x["Lys"], SAA=x["Met"] + x["Cys"],
                    AAA=x["Phe"] + x["Tyr"], Thr=x["Thr"], Trp=x["Trp"], Val=x["Val"])
        for a, val in vals.items():
            aa[a] = aa.get(a, 0.0) + v / 100 * val * 1000 * dig[k]   # mg digestible
    out["aa"] = aa
    out["dig_protein"] = sum(v * c[k]["protein"] / 100 * dig[k] for k, v in g.items())
    return out


def requirements(sex, tier, st):
    s = 0 if sex == "F" else 1
    req = {}
    for n in (TIER1 if tier == 1 else MICRO):
        if n == "iron":
            req[n] = IRON[st["iron"]][s]
        elif n == "zinc":
            req[n] = ZINC[st["zinc"]][s]
        elif n == "calcium":
            req[n] = st["ca"]
        else:
            req[n] = RNI[n][s]
    return req


def main():
    con = duckdb.connect(str(DB), read_only=True)
    c = {k: comp(con, d[0]) for k, d in Y.items()}
    con.close()
    gpd = {k: (y / (1 - c[k]["water"] / 100) if basis == "DM" else y) for k, (_, y, basis, _, _) in Y.items()}
    mix = {}
    for r in csv.DictReader(open(HERE / "results_a8_example_mix.csv")):
        key = (r["scenario"], r["sex"], r["tier"], r["kcal"], r["objective"])
        mix.setdefault(key, {})[r["crop"]] = float(r["m2"])
    res = {(r["scenario"], r["sex"], r["tier"], r["kcal"], r["objective"]): r
           for r in csv.DictReader(open(HERE / "results_a8_example.csv"))}
    fails = 0
    for key, m in mix.items():
        scen, sex, tier, kcal, obj = key
        tier, kcal = int(tier), float(kcal)
        st = settings(scen)
        g = {k: a * gpd[k] for k, a in m.items()}
        if scen != "no intake limits":
            for grp, cap in CAP_G.items():
                tot = sum(v for k, v in g.items() if GROUP[k] == grp)
                if tot > cap * 1.0005:
                    print("LIMIT FAIL", key, grp, round(tot)); fails += 1
            gk = sum(v * c[k]["kcal"] / 100 for k, v in g.items() if GROUP[k] == "grain")
            if gk > 0.5 * kcal * 1.0005:
                print("GRAIN FAIL", key, round(gk)); fails += 1
        sup = supply(c, g, st)
        for n, need in requirements(sex, tier, st).items():
            if sup[n] < need * 0.999:
                print("REQ FAIL", key, n, round(sup[n], 2), need); fails += 1
        if tier >= 2:
            P = PROTEIN[0 if sex == "F" else 1]
            prot = sup["dig_protein"] if st["who"] else sup["protein"]
            if prot < P * 0.999:
                print("PROTEIN FAIL", key, round(prot, 1), round(P, 1)); fails += 1
            for a, mgpg in PATTERN.items():
                if sup["aa"][a] < mgpg * P * 0.999:
                    print("AA FAIL", key, a, round(sup["aa"][a]), round(mgpg * P)); fails += 1
        if tier >= 3:
            share = 0.5 if tier == 3 else 1.0
            if sup["kcal"] < share * kcal * 0.999:
                print("KCAL FAIL", key, round(sup["kcal"])); fails += 1
        mol = sum(a * Y[k][3] for k, a in m.items())
        r = res[key]
        for col, ed in [("MWh @1.14", 1.14), ("MWh @2.96", 2.96)]:
            mwh = mol * 365 / (3.6 * ed) / 1000
            if abs(mwh - float(r[col])) > 0.01 + 0.001 * mwh:
                print("ENERGY FAIL", key, col, round(mwh, 2), r[col]); fails += 1
    ncov = 0
    for r in csv.DictReader(open(HERE / "results_a8_example_cover.csv")):
        ncov += 1
        st = settings("base")
        m = {k: float(r[k]) for k in Y if r.get(k) not in (None, "") and float(r[k]) > 1e-9}
        if sum(m.values()) > float(r["budget_m2"]) * 1.0005:
            print("BUDGET FAIL", r["sex"], r["tier"], r["budget_m2"]); fails += 1
        g = {k: a * gpd[k] for k, a in m.items()}
        sup = supply(c, g, st)
        t = float(r["min_share"])
        tier = int(r["tier"])
        for n, need in requirements(r["sex"], tier, st).items():
            if sup[n] < (t - 0.0005) * need * 0.999:  # min_share is rounded to 3 decimals
                print("COVER FAIL", r["sex"], tier, r["budget_m2"], n, round(sup[n] / need, 3), t); fails += 1
        if tier >= 2:  # protein and digestible amino acids, as in a8 (FAO 2013 form)
            P = PROTEIN[0 if r["sex"] == "F" else 1]
            if sup["protein"] < (t - 0.0005) * P * 0.999:
                print("COVER PROTEIN FAIL", r["sex"], tier, r["budget_m2"]); fails += 1
            for a, mgpg in PATTERN.items():
                if sup["aa"][a] < (t - 0.0005) * mgpg * P * 0.999:
                    print("COVER AA FAIL", r["sex"], tier, r["budget_m2"], a); fails += 1
        if tier == 4:
            if sup["kcal"] < (t - 0.0005) * 2400 * 0.999:
                print("COVER KCAL FAIL", r["sex"], tier, r["budget_m2"]); fails += 1
    print(f"a8_verify: {len(mix)} solutions and {ncov} coverage results checked, {fails} failures")
    raise SystemExit(1 if fails else 0)


if __name__ == "__main__":
    main()
