# AISX InferenceIQ
Enterprise LLM Inference and Optimization Platform | v1.0.0

A production-oriented single-node inference gateway with a working local synthetic mode,
administrator-defined OpenAI-compatible/vLLM and optional LiteLLM backends, same-tier
load-aware routing and fallback, exact/optional embedding cache, persistent request metrics
and bounded load testing. Includes a Hugging Face/PyTorch 4/8-bit quantization utility,
Docker and Kubernetes staging templates. GPU inference, live SDK integrations, Redis and
containers/cloud must be validated in the target environment; no weights or secrets shipped.
This reference is not certified internet-facing production infrastructure.

## Quick start (Windows PowerShell / VS Code)
Open the extracted AISX_InferenceIQ directory. Python 3.11/3.12 recommended.

    python -m venv .venv
    .\.venv\Scripts\Activate.ps1
    python -m pip install ".[dev]"
    python -m pytest -q
    $token = python -c "import secrets; print(secrets.token_urlsafe(32))"
    $env:INFERENCEIQ_TOKENS = (@{$token=@{tenant='demo';actor='roman';role='operator'}} | ConvertTo-Json -Depth 4 -Compress)
    $env:INFERENCEIQ_API_TOKEN = $token
    python -m inferenceiq

Open http://127.0.0.1:8000, connect with the generated token (retrieve privately from your
shell), run the playground, repeat the prompt with exact caching and refresh metrics.
The demo returns clearly marked synthetic text; it never generates model intelligence.
For a separate terminal, securely set the same INFERENCEIQ_API_TOKEN.

## Linux/macOS
    python3 -m venv .venv
    source .venv/bin/activate
    python -m pip install ".[dev]"
    export INFERENCEIQ_API_TOKEN=$(python -c 'import secrets; print(secrets.token_urlsafe(32))')
    export INFERENCEIQ_TOKENS=$(python -c 'import os,json; print(json.dumps({os.environ["INFERENCEIQ_API_TOKEN"]:{"tenant":"demo","actor":"roman","role":"operator"}}))')
    python -m inferenceiq

## Load testing
In another activated terminal with INFERENCEIQ_API_TOKEN:
    python scripts/load_test.py --requests 60 --concurrency 4 --cache off --output cold.json
    python scripts/load_test.py --requests 60 --concurrency 4 --cache exact --output warm.json

Use only authorized endpoints, public/synthetic input and controlled test traffic.
Warmup is excluded from report; exact cache test intentionally pre-warms same prompt.
The CLI returns 2 if any request failed. Raw response texts are not stored in reports.
Reported p95 is nearest-rank successful client latency. Server metrics are successful
gateway latency and rolling window totals; neither measures streaming TTFT or inter-token
latency. Token counts are provider-reported for real backends and estimates for mock.
Costs are configured token-rate estimates for successful upstream calls only, not invoices,
GPU-time, failed attempts, embedding costs or overhead. Cache hits report zero new tokens.

## API
All /v1 endpoints need Authorization: Bearer TOKEN. /health and /ready are probes;
readiness checks storage, not model health. /v1/schema returns OpenAPI JSON.
- GET /v1/me, /v1/models, /v1/metrics?window_seconds=300
- POST /v1/chat (client/operator; reader cannot infer)
Example:
    {"prompt":"Summarize synthetic note A","classification":"synthetic","route":"auto","cache":"exact","namespace":"demo-v1","max_tokens":128,"temperature":0}
Custom envelope, not a drop-in OpenAI-compatible public endpoint. Upstream protocol is
OpenAI-compatible. No streaming or tool invocation. Config controls models; callers
cannot choose provider URLs. Explicit model pin disables fallback; auto chooses economy
unless combined prompt/system >800 characters or max_tokens >256, then quality.
Among eligible same-tier backends, least in-flight requests then configured price then name.
Only transient errors/timeouts retry another equivalent backend; non-retryable failures
fail closed. Three retryable failures open 30-second local circuit. In-flight counters and
circuit state are process-local; no distributed load balancing or global retry budget.
Model context guard uses characters, not tokenizer tokens. Configure conservative caps
and validate backend token limit. 256 KiB body, 16 concurrent by default, 30s upstream
attempt budget; storage/embedding/cache operations can add time. No rate or billing quota.

## Runtime configuration
INFERENCEIQ_CONFIG (defaults config/demo.json); INFERENCEIQ_TOKENS JSON >=32-char tokens
map tenant/actor/role; INFERENCEIQ_API_TOKEN for client; INFERENCEIQ_DB overrides SQLite
file (default state/inferenceiq.db); INFERENCEIQ_REDIS_URL optional; INFERENCEIQ_PRIVATE_HTTP=1
permits reviewed private HTTP endpoints. Real backend key_env references injected secret.
No automatic .env. Never mix mock and real configurations. Restrict egress and credentials.
See config/gpu.example.json: replace checkpoint metadata, service names, approved URLs and
keys; omit pricing unless real accounting rates are known. Metadata is operator-reported.

## Cache
Off by default. Exact or semantic requires temperature zero. Scope includes tenant,
actor, classification, namespace, backend/model/revision/precision, system, max tokens,
temperature, cache type and embedding revision. Use namespace for retrieval corpus,
policy and application revision. TTL 300s, in-memory global max 256 default. Optional
Redis stores cached response text and vectors with TTL, bounded per-scope search index;
set external memory limits, auth, TLS, encryption and retention. Redis failure bypasses cache,
not model; /ready reports storage failure. Semantic cache is opt-in and requires a reviewed
local sentence-transformers snapshot, semantic_revision, allow_semantic=true.
A cosine threshold .97 is a starting point, not calibrated accuracy. Never enable for
consequential output or dynamic facts; review false hits first. Cache not DLP; public/synthetic
only by attestation. Exact cache is not deterministic model guarantee.

## Open-weight GPU inference
Linux CUDA host: validate driver, PyTorch and vLLM version against hardware. Approve model
license and local immutable snapshot with safetensors. In isolated GPU env install a reviewed
vLLM version; check vllm serve --help. Launch scripts/serve_vllm.sh with MODEL_PATH,
SERVED_MODEL, VLLM_API_KEY, PRECISION, PORT. vLLM schedules continuous batches; tune
MAX_MODEL_LEN, MAX_NUM_SEQS, GPU_UTIL after baseline tests. Pin tested image/dependencies.
Use separate instances/GPUs or sufficient capacity; never assume two models fit.
For 4/8-bit conversion in separate GPU environment:
    python -m pip install ".[quantization]"
    python scripts/quantize.py --source /approved/model --output /models/model-int4 --bits 4
    python scripts/quantize.py --source /approved/model --output /models/model-int8 --bits 8
Inspect quantization_config and compatibility before vLLM serving. Quantization support
varies by architecture/backend/hardware; no live conversion verified. Compare fidelity with
EvalIQ on matching held-out data before release. Offline memory estimate excludes KV cache.
Optional LiteLLM: install ".[litellm]", use kind=litellm and provider-prefixed model,
approved /v1 endpoint and key_env; integration not executed. Optional embeddings and
Redis: install ".[semantic]" or ".[redis]" in isolated environments; pin after testing.

## Container / Kubernetes
    docker compose up --build -d
    docker compose -f compose.yaml -f deploy/compose.redis.yaml up --build -d
Default loopback mock gateway; Redis local profile has no public port and is not authenticated.
Kubernetes manifests are staging templates, not apply-and-go production: substitute reviewed
image digests and config, service secrets, PVC and GPU snapshot, device plugin, network
policy and namespace. Gateway single replica/PVC; worker endpoint private ClusterIP.
See deployment manual for steps. Do not publicly expose without TLS, verified enterprise
identity, tenant quotas, private endpoints, explicit retention, monitoring, security testing,
distributed metrics/control plane and load tests. Service stores tenant-scoped SQLite events
(no prompts/answers). No automatic deletion; operator backups and retention required.
Use /v1/metrics (up to 10,000 events, 10s-24h interval), not a billing oracle.

## Verification
See docs/VERIFICATION.md, docs/test_results.txt and examples/benchmark_*.json.
No GPU, torch/transformers/vLLM, LiteLLM, Redis, sentence-transformers, Docker or Kubernetes
available in build environment. Core API and tests exercised; static assets and JS syntax
checked, no browser interaction certification.

## GitHub description
Enterprise-oriented LLM inference gateway with vLLM/OpenAI and LiteLLM routing, safe-scoped caching, Hugging Face 4/8-bit quantization tooling, model metrics, load testing, Docker and Kubernetes deployment templates. Includes synthetic demo and tests.
