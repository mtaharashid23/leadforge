---
name: local-llm-on-home-pc
description: "User will set up the local AI model (Ollama, qwen3:4b) on their home PC later, not on this work machine"
metadata:
  type: project
---

The user decided (2026-11-07) to run the local AI model on their **home PC**, not on this dev machine (no GPU, 16 GB RAM, Docker has 8 GB — CPU inference ~5–15 s per lead).

Steps agreed for when they do it: install Ollama for Windows → `ollama pull qwen3:4b` (~2.5 GB, needs their OK) → set `LLM_MODE=local` and `LOCAL_LLM_URL=http://host.docker.internal:11434/v1` in `.env` → restart worker → live test (suggest terms, opener, AI fit).

**Why:** the gateway uses either cloud (Gemini/Groq) or local, never both; on this machine local would replace a fast free cloud setup with a slow one.
**How to apply:** don't push local mode on this machine; when the user says they're on the home PC (or asks about local AI), walk through these steps. Cloud setup here: Gemini primary, Groq fallback. Related: [[user-profile]], [[build-in-house-zero-cost]].
