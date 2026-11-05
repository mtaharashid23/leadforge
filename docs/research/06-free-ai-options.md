# 06 - Free (zero-cost) AI options for LeadForge

Date: 2026-11-06. Hardware: Xeon E3-1230 v5 (4c/8t, AVX2), 16 GB RAM (8 GB to Docker/WSL), no usable GPU.

## 0. Verification status (read first)

The research session could NOT fetch primary sources: the fetch tool refused every official domain (ai.google.dev, console.groq.com, inference-docs.cerebras.ai, openrouter.ai). Only one web search returned, and only third-party pages. So:

- **[M]** = from model memory (knowledge to ~mid-2026), **[S]** = secondary source, **[P]** = primary (none were obtained).
- Free-tier numbers change monthly. Every limit below must be re-checked on the official page before building on it. The gateway design below is built so that limits are config, not code.
- Secondary sources conflict on Gemini limits, one of which claims free limits were cut again in April 2026 to roughly 5 RPM / 100 RPD [S: [agentdeals](https://agentdeals.dev/gemini-api-pricing-changes), [yingtu](https://yingtu.ai/en/blog/google-gemini-api-free-tier-limits-2026)]. Treat all Gemini numbers as unconfirmed.

Official pages to verify (the checklist for a human, 15 minutes):
[Gemini limits](https://ai.google.dev/gemini-api/docs/rate-limits) | [Gemini terms](https://ai.google.dev/gemini-api/terms) | [Groq limits](https://console.groq.com/docs/rate-limits) | [Cerebras limits](https://inference-docs.cerebras.ai/support/rate-limits) | [OpenRouter limits](https://openrouter.ai/docs/api-reference/limits) | [Mistral](https://docs.mistral.ai/deployment/laplateforme/tier/) | [GitHub Models](https://docs.github.com/en/github-models/prototyping-with-ai-models) | [Cloudflare Workers AI pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/) | [NVIDIA build](https://build.nvidia.com/) | [HF Inference Providers](https://huggingface.co/docs/inference-providers/pricing)

## A. Free API tiers

| Provider | Free offer (as remembered) | Limits (approx., verify) | Data / ToS concerns | Stability risk |
|---|---|---|---|---|
| **Google Gemini API** | Flash / Flash-Lite class models on free tier; Pro reportedly paid-only since Apr 2026 [S] | Order of 5-15 RPM, 100-1,000 RPD per model [S, conflicting]; quotas are per project, not per key | **Free-tier prompts/outputs may be used to improve Google products and reviewed by humans** [M, per Gemini API terms "Unpaid Services"]; paid tier is not used. EEA/UK/CH: free tier historically not offered/ restricted [M]. Do NOT send personal data of end contacts (emails, names) on free tier | HIGH: limits cut repeatedly (Dec 2025, Apr 2026 [S]); model deprecations (2.0 Flash-Lite shut June 2026 [S]) |
| **Groq** | Free plan, no card [M] | Per-model, e.g. 8B models ~30 RPM / 14.4k RPD, 70B-class ~1k RPD; token/day caps (6k-500k TPD) [M] | Developer terms; no training on API data by default [M]; commercial use allowed within ToS | Medium: model lineup rotates |
| **Cerebras** | Free tier, ~1M tokens/day on some models [M] | ~30 RPM, 14.4k RPD, per-model TPM caps [M] | Similar to Groq; check "free tier may use data" clause | Medium: free models trimmed over time |
| **OpenRouter** | `:free` suffixed models (Llama, Qwen, Gemma, DeepSeek, etc.) | ~20 RPM; 50 req/day with <$10 lifetime credit, 1,000/day after buying $10 [M] | Free models are provided by upstream hosts; many **log prompts and train** (per-model flag; account setting "free model publication" matters) [M]. Commercial use depends on the model licence | HIGH: free models appear/disappear weekly |
| **Mistral (La Plateforme "Experiment" tier)** | Free API tier after phone verify [M] | ~1 req/s, 500k TPM, ~1B tokens/month [M] | **Experiment-tier data may be used for training** unless opted out [M]; ToS bars use to build competing models | Medium |
| **GitHub Models** | Free with GitHub account, prototyping only | Very low: ~10-15 RPM, 50-150 RPD, small context (8k in/4k out) [M] | Explicitly "for prototyping", not production | HIGH for bulk use; fine for dev |
| **Cloudflare Workers AI** | 10,000 "neurons"/day free [M] | Roughly a few hundred 8B-model requests/day, plus embeddings (bge-m3, bge-base) which are cheap per neuron [M] | Cloudflare states no customer content used to train models [M]; commercial OK | Low-medium; hard daily reset, no card needed on Free plan |
| **NVIDIA NIM / build.nvidia.com** | Developer-program free credits / rate-limited hosted endpoints (~40 RPM) [M] | Credits system changed 2025; hosted API for "prototyping/evaluation" | Evaluation terms, not for production | HIGH |
| **Hugging Face Inference Providers** | Small monthly free credit (cents to ~$0.10/month for free users) [M] | Negligible for bulk | Provider-dependent | Not a bulk option |
| **Together / Fireworks / DeepInfra, etc.** | Mostly trial credits, not perpetual free | n/a | n/a | Do not rely |

**Takeaways**
1. No free API is safe as the *only* path for 1k-10k/day with production-like reliability. Use as burst capacity and quality boost only.
2. **Privacy rule**: free tiers that train on data (Gemini free, Mistral Experiment, some OpenRouter free) must only receive public business data (website text, listing category), never scraped personal emails/phone numbers. Strip PII before the call. This is also a GDPR-relevant design choice.
3. Automated/bulk use of free tiers is tolerated while within rate limits, but multi-account/multi-key rotation to dodge quotas violates most ToS (Google ties quota to project). Do not do it.
4. Gateway must treat every provider as "may return 429 or vanish tomorrow".

## B. Local CPU inference (the real backbone)

### llama.cpp vs Ollama on this CPU

| | llama.cpp (`llama-server`) | Ollama |
|---|---|---|
| Speed on AVX2 CPU | Baseline; latest builds, AVX2 kernels, `-t 4`..`8` | Wraps llama.cpp; typically same or 5-15% slower [M] |
| Constrained output | Native GBNF grammar and `json_schema` on `/v1/chat/completions` and `/completion` | `format: <json schema>` supported (uses llama.cpp grammars underneath) |
| Concurrency | `--parallel N` slots with continuous batching, prefix cache (`--cache-reuse`) | `OLLAMA_NUM_PARALLEL`; works but less tunable |
| Ops | Single binary, Docker image available | Easier model pulls, auto-unload |
| Recommendation | **Use llama.cpp server for bulk classification** (grammar + slots + cache control); Ollama is fine for dev convenience | |

Run the model server **on the Windows host, not inside the 8 GB WSL allotment** if possible, so the model does not compete with Postgres/Redis memory.

### Models (1-8B, Q4_K_M) [M - verify current releases]

| Model | Q4 RAM | Strength | Licence | Est. gen tok/s (4c/8t DDR4, AVX2) [M, estimate] |
|---|---|---|---|---|
| Qwen3-1.7B / Qwen3-4B (and newer 3.5-line if released) | 1.5 / 2.8 GB | Best multilingual + JSON for size; Urdu/Arabic fair at 4B | Apache-2.0 | 15-20 / 7-10 |
| Qwen3-8B | 5.2 GB | Best quality that fits | Apache-2.0 | 3.5-5 |
| Gemma 3 4B (or Gemma 3n / newer Gemma 4 if available) | 2.8 GB | Strong multilingual, good writing | Gemma terms (usable commercially, with use restrictions + pass-through) | 7-10 |
| Phi-4-mini (3.8B) | 2.5 GB | Reasoning/classification; weaker on Urdu | MIT | 8-10 |
| Llama 3.2 3B | 2.0 GB | OK English, weak low-resource languages | Llama community licence | 10-13 |
| SmolLM3 3B / SmolLM2 1.7B | 1.1-2 GB | Fast, English-centric | Apache-2.0 | 12-25 |

Prompt processing (prefill) on this CPU: ~40-80 tok/s for 4B Q4, ~100-200 for 1.7B [M estimate]. Prefill, not generation, dominates classification cost because inputs are long and outputs short.

### Can it do 10k classifications/day? (the math)

Assumptions: input trimmed to ~400 tokens (profile prompt cached via prefix cache + ~300 tokens website snippet), output ~25 tokens of grammar-constrained JSON.

| Model | Prefill (300 new tok) | Decode (25 tok) | Per item | Items/hour | Hours for 10k |
|---|---|---|---|---|---|
| Qwen3-1.7B | ~2.5 s | ~1.5 s | ~4 s | ~900 | ~11 h |
| Qwen3-4B | ~5 s | ~3 s | ~8 s | ~450 | ~22 h |
| Qwen3-8B | ~10 s | ~6 s | ~16 s | ~225 | ~44 h |

Conclusions:
- **1k/day: feasible with 4B** (about 2.2 h). **10k/day: only with 1.7B-class (or smaller) running ~11 h, or after a rules/embedding pre-filter cuts volume 70-90% (section D)**. 4B is not feasible for 10k raw items on this machine.
- Batching via `--parallel` helps little on CPU (memory-bandwidth bound); expect at most 1.3-1.6x aggregate.
- Thermals/shared use: assume the machine is also in use; schedule bulk during idle hours (queue worker with low priority, `nice`/process priority).
- Best accuracy/cost: **fine-tune-free approach = few-shot prompt + JSON schema grammar + temperature 0**, evaluated on ~200 hand-labelled leads before trusting.

### Constrained JSON
- llama.cpp: pass `response_format: {type:"json_schema", json_schema:{...}}` or `grammar` (GBNF). Enum fields (`fit: "yes|maybe|no"`) make a 1.7B model reliable; grammar guarantees syntactic validity, not semantic accuracy.
- Keep outputs tiny: `{fit, score(0-10), pain_tag(enum), lang}`; free-text only in the icebreaker step.

## C. Local embeddings on CPU

| Model | Dim | Size | Languages | Notes (CPU est. [M]) |
|---|---|---|---|---|
| **multilingual-e5-small** | 384 | ~120 MB (int8 ~120) | 100 langs incl. Urdu/Arabic | ~80-150 short texts/s on 4c via ONNX/ fastembed [M] |
| bge-small-en-v1.5 | 384 | 130 MB | English only | Fastest, ~150-300/s |
| bge-m3 | 1024 | ~570M params (2.2 GB fp32) | 100+ langs, strong | ~8-20/s; better quality, 3x storage |
| nomic-embed-text v1.5 | 768 (Matryoshka to 256) | 270 MB | English-centric (v2 multilingual MoE exists) | ~40-80/s; Apache-2.0 |
| gte-multilingual-base | 768 | ~300 MB | 70 langs | ~30-60/s |

Recommendation: **multilingual-e5-small (384-d) via `fastembed` or `sentence-transformers` ONNX in the Python worker** (prefix `query:`/`passage:`). 100k businesses at ~100/s is ~17 min. Upgrade path: bge-m3 only if recall tests show need.

pgvector: `vector(384)`, HNSW index with `vector_cosine_ops` (`m=16, ef_construction=64`); 1M x 384 floats = ~1.5 GB raw, fits 8 GB. Use `halfvec` to halve it. Embed once per business (hash of text -> skip if unchanged). Use embeddings for: look-alike search (centroid of "good" leads), dedup/fuzzy match (cosine > 0.9 plus trigram `pg_trgm` on name), and zero-shot-ish classification (see D).

## D. Non-LLM alternatives that cut volume (do these first)

| Technique | Cuts LLM calls by | Notes |
|---|---|---|
| Source category mapping (Google Maps/OSM categories to niche taxonomy) | 30-60% | Deterministic table; maintain per niche |
| Keyword/regex scoring on page text (niche terms in multiple languages from task 1) | 20-40% | Cheap pre-filter; reject "clearly no" and accept "clearly yes" |
| Embedding similarity to niche prototype vectors (kNN / logistic regression on e5-small vectors, trained on user thumbs up/down) | 50-80% | Becomes a real classifier after ~200 labels; only the uncertain middle band (score 0.4-0.7) goes to LLM |
| Zero-shot NLI small model (e.g. mDeBERTa-xnli) | modest | Slower than embeddings+LR on CPU; skip |
| Cache by content hash (domain + page-text hash + profile version) in Redis/Postgres | repeat crawls ~100% | Invalidate on profile change |
| Batching 5-10 short items per prompt | reduces prefill of shared instructions | Use for API tier; on CPU rely on prefix cache instead |
| Truncation: only title, meta, H1-H2, about-snippet (<=300 tokens) | 2x speed | Accuracy loss small for fit classification |

Net funnel for 10k/day: rules + embedding classifier resolve ~80%; ~2k go to the local 1.7B/4B model: **~2-4 h/day**. This is the design that makes $0 work.

## E. Claude Code via MCP

| Question | Answer |
|---|---|
| Practical? | Yes for low-volume, high-quality, human-in-the-loop tasks: niche query expansion (task 1), icebreaker drafts for a selected shortlist (task 3), reviewing borderline classifications, tuning the profile prompt |
| How | Small MCP server (Python or Laravel-side HTTP) exposing tools: `list_leads(filter)`, `get_lead(id)`, `save_niche_expansion(niche, terms_by_lang)`, `save_icebreaker(lead_id, text)`, `get_pending_review()`. Claude Code does the thinking inside the user's session; writes results back |
| Not practical | Bulk 1k-10k/day classification, unattended cron, or any headless loop calling `claude` against the subscription. Subscription rate limits would be consumed and automation of consumer plans is the risky area |
| Terms [M, verify at [Anthropic Consumer/Usage terms](https://www.anthropic.com/legal)] | Subscription use is for the individual's own interactive use; scripted/automated pipelines or serving a product to third parties via subscription credentials is not what the plan is for, and the API (pay-per-token) is the sanctioned route. Keep it strictly user-initiated and interactive: the user opens Claude Code, asks it to "expand niche X" / "draft openers for these 20 leads". Do not wrap `claude -p` in a worker queue |
| Quality | Highest of all options: this is effectively the paid-Claude-quality path, at the cost of manual clicks |

## Recommended design: LLM gateway

One Python service (`llm_gateway`, FastAPI or an in-worker module) exposing `complete(task, input, schema)` and `embed(texts)`. Laravel and workers never call providers directly.

```
task -> cache lookup (Redis, key = sha256(task+prompt_version+model_family+input))
     -> pre-filter (rules/embedding classifier) may answer without LLM
     -> provider chain (ordered, per task, from config)
         each hop: circuit breaker + token-bucket from configured RPM/RPD
         429/5xx -> next hop with backoff+jitter; honour Retry-After
     -> JSON-schema validate; 1 retry on invalid, then next hop
     -> write result + provider/model/prompt_version to DB (audit/quality)
     -> if chain exhausted: status = deferred (retry queue) or skipped(unscored)
```

Key rules: PII scrubber before any non-local hop; per-provider daily budget counters in Redis (reset at provider's reset time); `provider_allowlist` per data-sensitivity; keep prompt_version so results can be re-run when a better model arrives; log agreement rate between local and API results on a 5% sample to measure quality.

### Task table

| Task | Primary | Fallback chain | Expected throughput | Cost |
|---|---|---|---|---|
| 1. Niche query expansion (few/day) | **Claude Code via MCP** (interactive) | Gemini free Flash / Groq 70B-class / OpenRouter `:free` (public niche text only); then local Qwen3-8B (slow, ok for few/day) | Seconds-minutes each; volume trivial | $0 |
| 2. Bulk classify (1k-10k/day) | Rules + e5-small embedding classifier (~80% of items), then **local Qwen3-1.7B/4B via llama.cpp + GBNF** for uncertain band | Groq/Cerebras free (burst, public text only) when local queue lags; then mark `unscored`, never block pipeline | Local: ~450-900/h (4B/1.7B); funnel gives ~10k/day effective; API burst adds up to a few thousand/day if limits hold | $0 |
| 3. Icebreakers (50-500/day) | **Claude Code via MCP** for shortlisted leads (best 20-50/day) | Local Gemma 3 4B or Qwen3-8B (~1-2 min each at 8B, 60-90 tokens out; ok for 100-200/day overnight); Gemini free as optional polish | MCP: manual; local 4B: ~4-6 per min | $0 |
| 4. Embeddings | **Local multilingual-e5-small** (fastembed/ONNX) | bge-small (English only data) ; Cloudflare Workers AI embeddings within daily neuron allowance | ~100/s; 100k in <20 min | $0 |

## Quality lost vs paid Claude API

| Area | Loss | Mitigation |
|---|---|---|
| Classification | A 1.7-4B model is noticeably worse at nuance, sarcasm, long messy pages; expect maybe 5-15 points lower accuracy vs a frontier model on borderline cases [M, unmeasured - benchmark on your own 200 labels] | Rule/embedding funnel, enum outputs, human review queue for mid-score |
| Multilingual (Urdu/Arabic) | Small models are weakest here: expect poorer Urdu extraction and phrasing | Translate/normalise via Claude Code once for niche terms; use Qwen3 (best of the small set); classify on English-detected tokens + category data |
| Icebreakers | Local 4B text is generic and sometimes awkward; needs human edit | Use Claude Code MCP for the shortlist; templates + 1 variable personalisation for the rest |
| Reliability | Free API tiers can vanish or tighten overnight; local box shares CPU with your work | Gateway fallbacks; everything idempotent and resumable |
| Throughput | 10k/day only achievable with the pre-filter funnel, not by brute force | Do section D first |

When paid becomes unavoidable (decision triggers): sustained >3k LLM-needed items/day, or icebreaker volume >200/day needing high quality. Cheapest step then: a small paid hosted model on Gemini paid tier (data not used for training) or a small Claude Haiku-class API call; budget tens of dollars/month, but this is not needed to launch.

## Build order
1. Rules + category map + cache. 2. e5-small embeddings in pgvector + LR classifier. 3. llama.cpp server with Qwen3-1.7B/4B + JSON schema. 4. Gateway with free API hops (config-driven limits). 5. MCP server for Claude Code. 6. Re-verify every limit/terms link above and benchmark models on 200 labelled leads before committing to a model.
