#!/usr/bin/env bash
# Run on an approved CUDA Linux host with an independently validated vLLM release.
set -euo pipefail
: "${MODEL_PATH:?Local reviewed model snapshot required}"
: "${SERVED_MODEL:?Set the served model name to match gateway config}"
: "${VLLM_API_KEY:?Inject a unique service key securely}"
if [[ ! -d "$MODEL_PATH" ]]; then echo "Snapshot not found" >&2; exit 1; fi
PORT="${PORT:-8001}"
PRECISION="${PRECISION:-bf16}"
args=(--model "$MODEL_PATH" --served-model-name "$SERVED_MODEL" --host 127.0.0.1 --port "$PORT" --max-model-len "${MAX_MODEL_LEN:-4096}" --max-num-seqs "${MAX_NUM_SEQS:-16}" --gpu-memory-utilization "${GPU_UTIL:-0.85}")
case "$PRECISION" in
  bf16) args+=(--dtype bfloat16);;
  fp16) args+=(--dtype half);;
  int4|int8) args+=(--dtype half --quantization bitsandbytes);;
  *) echo 'Unsupported precision' >&2; exit 2;;
esac
# int4/int8 require checkpoint config matching chosen precision; no automatic conversion.
exec vllm serve "${args[@]}"
