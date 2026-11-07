---
name: testing-vary-niche-push-at-phase-end
description: Every live test uses a different niche/keywords/area (not always dentist); push only when the whole phase is complete
metadata:
  type: feedback
---

Live tests must rotate niche, keywords and area each time (e.g. restaurants, salons, gyms, real estate, schools,
embroidery/tailors, pharmacies, car repair, different cities), never always "dentist".
Do not commit/push mid-phase: keep building until the whole phase is complete and thoroughly tested, then push.

**Why:** User (2026-11-07): "har br niche change krke keyword change krke testing kra kro" and "jab tak phase 2
complete nhi hoga jab tak push nhi hoga sahi se complete krna hai kuch bhi masla na ho".

**How to apply:** Pick a new niche + city for each live search and note which in the report. Finish every task of the
phase plan, run all suites + live checks, then commit and push once. Related: [[db-safety-check-target]].
