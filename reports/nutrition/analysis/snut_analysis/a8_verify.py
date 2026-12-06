#!/usr/bin/env python3
"""
Independent check of a8_example.py. Re-derives, without importing a8, the crop
yields (typed again from the sources), the USDA composition (own SQL), the supply of
each solution in results_a8_example_mix.csv, and checks that:
  - every targeted requirement is met (base-case scenarios),
  - the food-group intake limits hold,
  - the lamp electricity in results_a8_example.csv follows Eq. 2 with the delivery factor.
Run from the repository root.
"""
from pathlib import Path
import csv
import duckdb

HERE = Path(__file__).resolve().parent
DB = HERE.parent / "food_data.duckdb"

# crop: (USDA description, edible yield g/m2/d, basis, canopy DLI mol/m2/d)
Y = {
    "lettuce": ("Lettuce, green leaf, raw", 7.1, "DM", 16.8),                          # wheeler2008 T2
    "dwarf tomato": ("Tomatoes, red, ripe, raw, year round average", 111.0, "FW", 14.4),  # karpe 11.1 kg/100 d
    "soybean": ("Soybeans, mature seeds, raw", 655 / 99, "DM", 2193 / 99),              # righini
    "peanut (low light)": ("Peanuts, all types, raw", 249 / 110, "FW", 15.12),          # mortley2001
    "peanut (high light)": ("Peanuts, all types, raw", 317 / 110, "FW", 30.24),
    "potato": ("Potatoes, flesh and skin, raw", 18.4, "DM", 42.2),                      # wheeler2008 T2
    "sweet potato": ("Sweet potato, raw, unprepared (Includes foods for USDA's Food Distribution Program)",
                     1644 / 120, "DM", 48.384),                                         # hill1992
    "wheat": ("Wheat, hard red winter", 11.3, "DM", 67.0),                              # wheeler2008 T2
}
GROUP = {"lettuce": "veg", "dwarf tomato": "veg", "soybean": "leg", "peanut (low light)": "nut",
         "peanut (high light)": "nut", "potato": "tub", "sweet potato": "tub", "wheat": "grain"}
CAP_G = {"veg": 600, "tub": 100, "leg": 150, "nut": 75}
IDS = {"kcal": 1008, "protein": 1003, "water": 1051, "folate": 1177, "vitC": 1162, "vitK": 1185,
       "calcium": 1087, "iron": 1089, "zinc": 1095}


def comp(con, desc):
    fdc = con.execute("select fdc_id from usda_sr.food where description=?", [desc]).fetchone()[0]
    v = dict(con.execute("select nutrient_id, amount from usda_sr.food_nutrient where fdc_id=?", [fdc]).fetchall())
    return {k: v.get(i, 0.0) for k, i in IDS.items()}  # per 100 g


def main():
    con = duckdb.connect(str(DB), read_only=True)
    c = {k: comp(con, d[0]) for k, d in Y.items()}
    con.close()
    g_per_m2_d = {}
    for k, (desc, y, basis, dli) in Y.items():
        g_per_m2_d[k] = y / (1 - c[k]["water"] / 100) if basis == "DM" else y
    mix = {}
    for r in csv.DictReader(open(HERE / "results_a8_example_mix.csv")):
        key = (r["scenario"], r["sex"], r["tier"], r["kcal"], r["objective"])
        mix.setdefault(key, {})[r["crop"]] = float(r["m2"])
    res = {(r["scenario"], r["sex"], r["tier"], r["kcal"], r["objective"]): r
           for r in csv.DictReader(open(HERE / "results_a8_example.csv"))}
    fails = 0
    req = {"F": dict(folate=400, vitC=45, vitK=55, calcium=1000, protein=0.83 * 58.5),
           "M": dict(folate=400, vitC=45, vitK=65, calcium=1000, protein=0.83 * 68.1)}
    for key, m in mix.items():
        scen, sex, tier, kcal, obj = key
        # intake per day (g) and group limits
        g = {k: a * g_per_m2_d[k] for k, a in m.items()}
        if scen != "no intake limits":
            for grp, cap in CAP_G.items():
                tot = sum(v for k, v in g.items() if GROUP[k] == grp)
                if tot > cap * 1.0005:
                    print("LIMIT FAIL", key, grp, round(tot)); fails += 1
            gk = sum(v * c[k]["kcal"] / 100 for k, v in g.items() if GROUP[k] == "grain")
            if gk > 0.5 * float(kcal) * 1.0005:
                print("GRAIN FAIL", key, round(gk)); fails += 1
        # requirements met (only those not altered by the scenario)
        sup = {n: sum(v * c[k][n] / 100 for k, v in g.items()) for n in IDS}
        checks = ["folate", "vitC", "vitK"]
        if int(tier) >= 2:
            checks.append("protein")
            if "calcium 750" not in scen:
                checks.append("calcium")
        for n in checks:
            if sup[n] < req[sex][n] * 0.999:
                print("REQ FAIL", key, n, round(sup[n], 1), req[sex][n]); fails += 1
        if int(tier) >= 3:
            share = 0.5 if tier == "3" else 1.0
            if sup["kcal"] < share * float(kcal) * 0.999:
                print("KCAL FAIL", key, round(sup["kcal"])); fails += 1
        # lamp electricity, Eq. 2 with delivery factor
        mol = sum(a * Y[k][3] for k, a in m.items())
        r = res[key]
        for col, e, d in [("MWh @3.0 x0.6", 3.0, 0.6), ("MWh @3.7 x0.8", 3.7, 0.8)]:
            mwh = mol * 365 / (3.6 * e * d) / 1000
            if abs(mwh - float(r[col])) > 0.01 + 0.001 * mwh:
                print("ENERGY FAIL", key, col, round(mwh, 2), r[col]); fails += 1
    print(f"a8_verify: {len(mix)} solutions checked, {fails} failures")
    raise SystemExit(1 if fails else 0)


if __name__ == "__main__":
    main()
