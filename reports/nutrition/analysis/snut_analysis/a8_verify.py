#!/usr/bin/env python3
"""
Independent check of a8_example.py. Re-derives, without importing a8 or inputs, the crop
yields (typed again from the sources), the USDA composition (own SQL), the USDA retention
factors (own parse of the CSV), the energy requirement (Schofield equations x PAL, typed again
from faowhounu2004energy Table 5.2) and the requirement values (typed again from
faowho2004vitmin, efsa2015calcium, efsa2017drv, fao2013protein, who2012potassium,
efsa2015phosphorus, who1996trace, efsa2013manganese, who2023carbohydrate, fao2010fats), and
checks, for every solution in results_a8_example_mix.csv, that:
  - every targeted requirement of its tier is met, with the scenario's settings (iron, zinc,
    calcium, folate, vitamin A, cooking, copper), including protein, the nine digestible
    indispensable amino acids, linoleic and alpha-linolenic acid, and (Tier 4) total fat,
  - the food-group intake limits hold (scaled to the person's energy unless the scenario says
    "fixed"), including the per-vegetable caps of the cap scenarios,
  - the lamp electricity in results_a8_example.csv follows Eq. 2 with eta*delta;
and, for every coverage result in results_a8_example_cover.csv, that each targeted
requirement is supplied at least at the reported share and the area budget is respected.
It does not check that solutions are minimal or that the reported infeasible cases are
infeasible.
Run from the repository root.
"""
from pathlib import Path
import csv
import duckdb

HERE = Path(__file__).resolve().parent
DB = HERE.parent / "food_data.duckdb"
ROOT = next(d for d in HERE.parents if (d / "whitepaper").is_dir() and (d / "reports").is_dir())
RETN_CSV = ROOT / "sources" / "24660888" / "NutrientRetention.csv"

SWEET = "Sweet potato, raw, unprepared (Includes foods for USDA's Food Distribution Program)"
# crop: (USDA description, edible yield g/m2/d, basis, canopy DLI mol/m2/d, digestibility)
Y = {
    "lettuce": ("Lettuce, green leaf, raw", 7.1, "DM", 16.8, 0.70),                          # wheeler2008 T2
    "dwarf tomato": ("Tomatoes, red, ripe, raw, year round average", 111.0, "FW", 14.4, 0.70),  # karpe 11.1 kg/100 d
    "soybean": ("Soybeans, mature seeds, raw", 655 / 99, "DM", 2193 / 99, 0.86),              # righini; WHO soy flour
    "peanut (low light)": ("Peanuts, all types, raw", 249 / 110, "FW", 15.12, 0.94),          # mortley2001
    "peanut (high light)": ("Peanuts, all types, raw", 317 / 110, "FW", 30.24, 0.94),
    "potato": ("Potatoes, flesh and skin, raw", 18.4, "DM", 42.2, 0.70),                      # wheeler2008 T2
    "sweet potato": (SWEET, 1644 / 120, "DM", 48.384, 0.70),                                 # hill1992
    "wheat": ("Wheat, hard red winter", 11.3, "DM", 67.0, 0.86),                              # wheeler2008 T2
    "baby kale": ("Kale, raw", 4060 / 21, "FW", 12.672, 0.70),                                 # zauli2024ejhs
    "pak choi": ("Cabbage, chinese (pak-choi), raw", 2200 / 32, "FW", 18.9, 0.70),             # susilo2025
    "spinach (high light)": ("Spinach, raw", 0.189 * 700 / 28, "DM", 14.0, 0.70),             # baumbauer2019 T1
    "spinach (low light)": ("Spinach, raw", 0.133 * 700 / 28, "DM", 8.0, 0.70),
}
ZERO_CA = {"spinach (high light)", "spinach (low light)"}
GROUP = {"lettuce": "veg", "dwarf tomato": "veg", "soybean": "leg", "peanut (low light)": "nut",
         "peanut (high light)": "nut", "potato": "tub", "sweet potato": "tub", "wheat": "grain",
         "baby kale": "veg", "pak choi": "veg", "spinach (high light)": "veg", "spinach (low light)": "veg"}
CAP_G = {"veg": 600, "tub": 100, "leg": 150, "nut": 75}   # EAT-Lancet Table 1 upper ends at ~2,400 kcal
# USDA retention codes (usda2007retention): staples cooked, vegetables raw
RETN = {"soybean": 541, "peanut (low light)": 2203, "peanut (high light)": 2203, "wheat": 301,
        "potato": 3307, "sweet potato": 3707}
RETN_NAME = {"vitA": "Vitamin A, RE", "vitC": "Vitamin C, total ascorbic acid", "thiamin": "Thiamin",
             "riboflavin": "Riboflavin", "niacin": "Niacin", "vitB6": "Vitamin B-6", "folate": "Folate, food",
             "calcium": "Calcium, Ca", "iron": "Iron, Fe", "magnesium": "Magnesium, Mg", "zinc": "Zinc, Zn",
             "potassium": "Potassium, K", "phosphorus": "Phosphorus, P", "copper": "Copper, Cu"}
IDS = {"kcal": 1008, "protein": 1003, "water": 1051, "folate": 1177, "vitC": 1162, "vitK": 1185,
       "vitE": 1109, "thiamin": 1165, "riboflavin": 1166, "niacin": 1167, "vitB6": 1175,
       "pantothenate": 1170, "calcium": 1087, "magnesium": 1090, "iron": 1089, "zinc": 1095,
       "bcar": 1107, "acar": 1108, "bcryp": 1120, "potassium": 1092, "phosphorus": 1091,
       "copper": 1098, "manganese": 1101, "fibre": 1079, "LA": 1269, "ALA": 1270, "fat": 1004,
       "His": 1221, "Ile": 1212, "Leu": 1213, "Lys": 1214, "Met": 1215, "Cys": 1216,
       "Phe": 1217, "Tyr": 1218, "Thr": 1211, "Trp": 1210, "Val": 1219}
# per day, (woman, man)
RNI = {"vitA": (500, 600), "vitE": (7.5, 10.0), "vitK": (55, 65), "vitC": (45, 45), "thiamin": (1.1, 1.2),
       "riboflavin": (1.1, 1.3), "niacin": (14, 16), "vitB6": (1.3, 1.3), "pantothenate": (5.0, 5.0),
       "folate": (400, 400), "calcium": (1000, 1000), "magnesium": (220, 260),
       "potassium": (3510, 3510), "phosphorus": (550, 550), "copper": (1.15, 1.35),
       "manganese": (3.0, 3.0), "fibre": (25.0, 25.0)}
IRON = {5: (58.8, 27.4), 10: (29.4, 13.7)}
ZINC = {"low": (9.8, 14.0), "moderate": (4.9, 7.0)}
PROTEIN = (0.83 * 58.5, 0.83 * 68.1)          # g/d, EFSA PRI x reference weights
# FAO/WHO zinc, magnesium, vitamin K are set for 55 / 65 kg; base case scales them to 58.5 / 68.1 kg (SN8-D2)
WSCALE = (58.5 / 55.0, 68.1 / 65.0)
PATTERN = dict(His=16, Ile=30, Leu=61, Lys=48, SAA=23, AAA=41, Thr=25, Trp=6.6, Val=40)  # mg/g protein
TIER1 = ["vitC", "vitA", "vitK", "folate"]
MICRO = ["vitA", "vitE", "vitK", "vitC", "thiamin", "riboflavin", "niacin", "vitB6", "pantothenate",
         "folate", "calcium", "magnesium", "iron", "zinc", "potassium", "phosphorus", "copper",
         "manganese", "fibre"]


def kcal_req(sex, pal):
    w, (a, b) = (58.5, (14.818, 486.6)) if sex == "F" else (68.1, (15.057, 692.2))
    return round((a * w + b) * float(pal))


def comp(con, desc):
    fdc = con.execute("select fdc_id from usda_sr.food where description=?", [desc]).fetchone()[0]
    v = dict(con.execute("select nutrient_id, amount from usda_sr.food_nutrient where fdc_id=?", [fdc]).fetchall())
    return {k: v.get(i, 0.0) for k, i in IDS.items()}  # per 100 g


def retention():
    t = {}
    for r in csv.DictReader(open(RETN_CSV, encoding="latin-1")):
        if r["Retn_Factor"].strip().isdigit():
            t[(int(r["Retn_Code"]), r["NutrDesc"])] = int(r["Retn_Factor"]) / 100
    return t


def settings(scen):
    return dict(iron=10 if "iron 10%" in scen else 5,
                zinc="moderate" if "zinc moderate" in scen else "low",
                ca=950 if "calcium 950" in scen else 1000,
                fol=0.5 if "folate 50%" in scen else 1.0,
                va=(1 / 6, 1 / 12) if "vitamin A 1:6" in scen else (1 / 14, 1 / 28),
                dig_unlisted=0.85 if "unlisted digestibility 85%" in scen else 0.70,
                who=("WHO 2007" in scen),
                raw=("all crops raw" in scen),
                soy=501 if "soybean boiled 15/20" in scen else 541,
                cu=(1.3, 1.6) if "copper EFSA" in scen else None,
                limits=("none" if scen == "no intake limits" else "fixed" if "limits fixed" in scen else "scaled"),
                cap=300 if scen.startswith("300 g per vegetable") else 150 if scen.startswith("150 g per vegetable") else None,
                fem_eq=scen.startswith("woman's iron-rich food limits as man's"),
                noiron=scen.startswith("iron not targeted"),
                kale=54.0 if scen.startswith("kale 54") else 45.0 if scen.startswith("kale 45") else None,  # zauli2024kale p.6
                ws=not scen.startswith("zinc, magnesium, vitamin K unscaled"))


def supply(c, g, st, rt):
    """Daily supply of each targeted quantity for grams-per-day mix g (crop -> g/d)."""
    def kept(k, n):
        if st["raw"] or k not in RETN or n not in RETN_NAME:
            return 1.0
        code = st["soy"] if k == "soybean" else RETN[k]
        return rt.get((code, RETN_NAME[n]), 1.0)
    out = {}
    for n in ["vitE", "vitK", "vitC", "thiamin", "riboflavin", "niacin", "vitB6", "pantothenate",
              "folate", "calcium", "magnesium", "iron", "zinc", "potassium", "phosphorus", "copper",
              "manganese", "fibre", "protein", "kcal", "LA", "ALA", "fat"]:
        out[n] = sum(v * c[k][n] / 100 * kept(k, n) * (0.0 if n == "calcium" and k in ZERO_CA else 1.0)
                     * (st["fol"] if n == "folate" and (st["raw"] or k not in RETN) else 1.0)
                     for k, v in g.items())
    fb, fo = st["va"]
    out["vitA"] = sum(v / 100 * (c[k]["bcar"] * fb + (c[k]["acar"] + c[k]["bcryp"]) * fo) * kept(k, "vitA")
                      for k, v in g.items())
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


def requirements(sex, tier, st, kcal):
    s = 0 if sex == "F" else 1
    req = {}
    for n in (TIER1 if tier == 1 else MICRO):
        if n == "iron" and st.get("noiron"):
            continue
        if n == "iron":
            req[n] = IRON[st["iron"]][s]
        elif n == "zinc":
            req[n] = ZINC[st["zinc"]][s]
        elif n == "calcium":
            req[n] = st["ca"]
        elif n == "copper" and st["cu"]:
            req[n] = st["cu"][s]
        else:
            req[n] = RNI[n][s]
        if st["ws"] and n in ("zinc", "magnesium", "vitK"):
            req[n] *= WSCALE[s]
    if tier >= 2:
        req["LA"] = 0.025 * kcal / 9.0     # fao2010fats p.58, g/d at 9 kcal/g
        req["ALA"] = 0.005 * kcal / 9.0
    if tier == 4:
        req["fat"] = (0.20 if sex == "F" else 0.15) * kcal / 9.0     # fao2010fats p.14 (20 %E women of reproductive age), p.55
    return req


def check_protein(sup, sex, st, t, tag, key):
    fails = 0
    P = PROTEIN[0 if sex == "F" else 1]
    prot = sup["dig_protein"] if st["who"] else sup["protein"]
    if prot < t * P * 0.999:
        print(tag, "PROTEIN FAIL", key, round(prot, 1), round(P, 1)); fails += 1
    for a, mgpg in PATTERN.items():
        if sup["aa"][a] < t * mgpg * P * 0.999:
            print(tag, "AA FAIL", key, a, round(sup["aa"][a]), round(mgpg * P)); fails += 1
    return fails


def main():
    con = duckdb.connect(str(DB), read_only=True)
    c = {k: comp(con, d[0]) for k, d in Y.items()}
    con.close()
    rt = retention()
    gpd = {k: (y / (1 - c[k]["water"] / 100) if basis == "DM" else y) for k, (_, y, basis, _, _) in Y.items()}
    mix = {}
    for r in csv.DictReader(open(HERE / "results_a8_example_mix.csv")):
        key = (r["scenario"], r["pal"], r["sex"], r["tier"], r["kcal"], r["objective"])
        mix.setdefault(key, {})[r["crop"]] = float(r["m2"])
    res = {(r["scenario"], r["pal"], r["sex"], r["tier"], r["kcal"], r["objective"]): r
           for r in csv.DictReader(open(HERE / "results_a8_example.csv"))}
    fails = 0
    for key, m in mix.items():
        scen, pal, sex, tier, kcal, obj = key
        tier, kcal = int(tier), float(kcal)
        if kcal != kcal_req(sex, pal):
            print("ENERGY REQ FAIL", key, kcal_req(sex, pal)); fails += 1
        st = settings(scen)
        gk = dict(gpd)
        dli = {k: Y[k][3] for k in Y}
        if st["kale"]:
            gk["baby kale"] = st["kale"] * 1000 / 365; dli["baby kale"] = 215 * 16 * 3600 / 1e6
        g = {k: a * gk[k] for k, a in m.items()}
        if st["limits"] != "none":
            f = kcal / 2400 if st["limits"] == "scaled" else 1.0
            for grp, cap in CAP_G.items():
                tot = sum(v for k, v in g.items() if GROUP[k] == grp)
                fg = kcal_req("M", pal) / 2400 if (st["fem_eq"] and sex == "F" and grp in ("veg", "leg", "nut")) else f
                if tot > cap * fg * 1.0005:
                    print("LIMIT FAIL", key, grp, round(tot)); fails += 1
            gk = sum(v * c[k]["kcal"] / 100 for k, v in g.items() if GROUP[k] == "grain")
            if gk > 0.5 * kcal * 1.0005:
                print("GRAIN FAIL", key, round(gk)); fails += 1
            if st["cap"]:
                spp = {}
                for k, v in g.items():
                    if GROUP[k] == "veg":
                        spp[k.split(" (")[0]] = spp.get(k.split(" (")[0], 0.0) + v
                for k, v in spp.items():
                    if v > st["cap"] * 1.0005:
                        print("CAP FAIL", key, k, round(v)); fails += 1
        sup = supply(c, g, st, rt)
        for n, need in requirements(sex, tier, st, kcal).items():
            if sup[n] < need * 0.999:
                print("REQ FAIL", key, n, round(sup[n], 2), round(need, 2)); fails += 1
        if tier >= 2:
            fails += check_protein(sup, sex, st, 1.0, "", key)
        if tier >= 3:
            share = 0.5 if tier == 3 else 1.0
            if sup["kcal"] < share * kcal * 0.999:
                print("KCAL FAIL", key, round(sup["kcal"])); fails += 1
        mol = sum(a * dli[k] for k, a in m.items())
        r = res[key]
        for n, col in [("manganese", "manganese_mg_d"), ("phosphorus", "phosphorus_mg_d"), ("iron", "iron_mg_d")]:
            if abs(sup[n] - float(r[col])) > 0.02 + 0.002 * sup[n]:
                print("SUPPLY COLUMN FAIL", key, n, round(sup[n], 2), r[col]); fails += 1
        for col, ed in [("MWh @1.14", 1.14), ("MWh @2.96", 2.96)]:
            mwh = mol * 365 / (3.6 * ed) / 1000
            if abs(mwh - float(r[col])) > 0.01 + 0.001 * mwh:
                print("ENERGY FAIL", key, col, round(mwh, 2), r[col]); fails += 1
    ncov = 0
    for r in csv.DictReader(open(HERE / "results_a8_example_cover.csv")):
        ncov += 1
        st = settings("base")
        kcal = float(r["kcal"])
        if kcal != kcal_req(r["sex"], r["pal"]):
            print("COVER ENERGY REQ FAIL", r["sex"], r["pal"]); fails += 1
        m = {k: float(r[k]) for k in Y if r.get(k) not in (None, "") and float(r[k]) > 1e-9}
        if sum(m.values()) > float(r["budget_m2"]) * 1.0005:
            print("BUDGET FAIL", r["sex"], r["tier"], r["budget_m2"]); fails += 1
        g = {k: a * gpd[k] for k, a in m.items()}
        sup = supply(c, g, st, rt)
        t = float(r["min_share"]) - 0.0005  # min_share is rounded to 3 decimals
        tier = int(r["tier"])
        key = (r["pal"], r["sex"], tier, r["budget_m2"])
        for n, need in requirements(r["sex"], tier, st, kcal).items():
            if sup[n] < t * need * 0.999:
                print("COVER FAIL", key, n, round(sup[n] / need, 3), t); fails += 1
        if tier >= 2:
            fails += check_protein(sup, r["sex"], st, t, "COVER", key)
        if tier == 4 and sup["kcal"] < t * kcal * 0.999:
            print("COVER KCAL FAIL", key); fails += 1
    print(f"a8_verify: {len(mix)} solutions and {ncov} coverage results checked, {fails} failures")
    raise SystemExit(1 if fails else 0)


if __name__ == "__main__":
    main()
