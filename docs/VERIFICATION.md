# Verification - December 19, 2026
- 26 unittest cases passed on Python 3.12.16 (pytest-compatible; pytest unavailable).
- Python compileall and Node JavaScript syntax passed.
- Live local Uvicorn: readiness, authenticated metrics, static asset and 120 measured
  requests (60 uncached, 60 prewarmed exact cache), all HTTP 200; warmup excluded.
- Cold 103.58 successful req/s, p95 49.127ms; exact cache 549.492 req/s, p95 13.332ms.
  60/60 warm cache hits; 0/60 cold. Synthetic mock delays and estimated tokens only.
  Results are environment-specific, not GPU/real LLM benchmarks or enterprise SLAs.
- Mock HTTP transport tests validate upstream request and status policy. Fake adapter tests exercise fallback, breaker, nonretryable failure, role and tenant
  isolation, cache scope, TTL and bounds, embedding cosine workflow using fake vectors,
  cost arithmetic, metrics persistence, schema/body bounds and overload.
- Live provider, GPU, PyTorch, transformers, vLLM, LiteLLM, Redis, sentence-transformers,
  Docker, Kubernetes, GitHub CI, browser interactions, accessibility, security/scale audits
  and production hosting were NOT verified. No model weights contained in package.
- Reproduce: python -m unittest discover -s tests -v; python -m compileall -q inferenceiq scripts tests;
  node --check inferenceiq/static/app.js; start python -m inferenceiq with configured tokens;
  run scripts/load_test.py as in README.
