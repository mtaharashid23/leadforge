---
name: build-in-house-zero-cost
description: User wants LeadForge built in-house at $0; third-party services only when building is impossible; ask before paid items
metadata:
  type: feedback
---

For the LeadForge lead finder, build every engine ourselves (Maps scraper, crawler, verifier, search index, scoring). Use a third-party service only when building it is impossible (e.g. web-scale search, LLM), and prefer free tiers or local options. Open-source libraries are fine.

**Why:** The user explicitly said "sub kuch hum log hi banayenge, kuch bhi third party nahi" and asked for a $0 tool. Their main machine is the production host (home IP for Maps).

**How to apply:** Put every paid/optional piece behind a feature flag with a free default (see the zero-cost mode section of docs/LEADFORGE-ARCHITECTURE.md). Tell the user before anything costs money or needs a key. Related: [[user-profile]].
