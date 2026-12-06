# Backlog

Work that has been agreed but not done, roughly in the order it is planned. Detailed findings from verification passes are kept with the local sources, not here.

## Now: nutrition technical report (`reports/nutrition/`)

- Finish the worked example (indoor, lamp-only unit): crop set, area and energy per goal tier, uncertainty, and the methods appendix.
- Settle the open modelling inputs: food-group intake limits (EAT–Lancet plant-only versions), the calcium requirement for an all-plant diet, and lamp-grown yields for calcium-rich greens.
- Run a full verification pass of the report.
- **External review by a nutrition specialist** before the whitepaper chapter is written from the report.
  - Who: a nutrition scientist working on nutrient requirements or plant-based diets (a registered dietitian as second choice). Check for conflicts of interest (supplement, dairy or plant-protein industry).
  - What to review: how population reference values are turned into a per-person goal; the bioavailability assumptions (iron, zinc, calcium); the protein-quality method and the digestibility assumed for crops without data; the food-group intake limits; what the top tier leaves to supplements (B12, vitamin D, possibly iodine); the safety of supplying iodine or selenium through the nutrient solution; whether the text could be read as dietary advice and needs a statement that it is not.
  - How: send the verified report with a one-page list of these judgement calls. Disagreements enter the report through sources the reviewer names, which are then obtained and read like any other source.
- Optional: review of the yield side by a controlled-environment horticulture researcher.

## Next: whitepaper

- Short goals chapter in the whitepaper, summarising the nutrition report.
- Triage the open items from the verification logs with the maintainer.
- Revisit the background chapter (Dutch greenhouse case).
- Update the Strait of Hormuz case study with current data.
- Possible expansion of the biodiversity section on insect decline (declines are not extinctions; include contradicting evidence).
- Final pass over the introduction, abstract and problem-chapter introduction.
- Correction pass on the solution chapter, then design requirements.
- Presentation pass after the first full draft: SI equivalents for non-SI units, cover page fields, layout.

## Later

- Technical report on energy supply (PV land, electricity cost, emissions; material parked in `reports/energy/`).
- Sensor and data schema for the shared database: the variables of a configuration, so that measured values can replace literature estimates.
- Separate configuration and experiment for mushrooms.
- Contributor agreement or Developer Certificate of Origin, and a legal review of the licences, before opening the project to outside contributions.
