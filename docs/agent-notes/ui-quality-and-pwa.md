---
name: ui-quality-and-pwa
description: LeadForge UI must ship with zero known UI/UX issues and the tool must be an installable PWA
metadata:
  type: feedback
---

The user requires that LeadForge's UI/UX has no issues at all, and that the tool is a PWA (installable, works on phones).

**Why:** Stated directly by the user (2026-11-06): "ui/ux pr koi bhi issue na ho aur yeh pwa bhi hona chaiye hai tool". They also asked for a premium, modern dashboard look (the "Forge" dark theme).

**How to apply:** Before calling any screen done, check it live in the browser at desktop and 375 px mobile, in dark and light themes, with loading/empty/error states, keyboard focus and a clean console (checklist in §28 of docs/LEADFORGE-ARCHITECTURE.md). Never cache `/api/*` in the service worker. Related: [[user-profile]], [[build-in-house-zero-cost]].
