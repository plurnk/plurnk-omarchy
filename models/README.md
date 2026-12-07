# Omarchy Local & Tailnet Models Integration (`models/`)

`models/sync_models.py` bridges Omarchy's local Podman/Quadlet coding models (`omarchy models`) and paired Tailscale peers (`omarchy models network`) into Plurnk's Stage 1 `$XDG_CONFIG_HOME/plurnk/conf.d/50-omarchy-models.conf` drop-in (`mode 0600`).

## Zero-Friction Usage

1. Enable a local or paired tailnet text model in Omarchy:
   ```bash
   omarchy models use best text
   ```
2. Synchronize (also runs automatically during `plurnk-omarchy install` and whenever `quickshell/bridge.py` observes changes to `~/.local/state/omarchy/agent-local/{status,network}.json`):
   ```bash
   plurnk-omarchy models sync
   plurnk-omarchy models status
   ```
3. Launch Plurnk against your local or tailnet model without copying `~/.config/omarchy/agent-local/key` into `.env`:
   ```bash
   plurnk --model local
   # Or select any active local/tailnet model:
   plurnk --model omarchy
   # Or target a specific recipe or paired peer directly:
   plurnk --model omarchy-local/inkling-2-mini-llamacpp
   plurnk --model peer_spark
   ```

## Credential Hygiene

- Key contents in `~/.config/omarchy/agent-local/key` and `~/.config/omarchy/agent-local/remotes/<host>.key` are **never** read, copied, or logged by `plurnk-omarchy`.
- `sync_models.py` validates file ownership/regularity (`lstat`, non-symlink, `1..65536` bytes) and writes `PLURNK_PROVIDERS_PROVIDER_<ID>_API_KEY_FILE=<abs-path>` so `@plurnk/plurnk-providers` reads the key directly in memory and refreshes it on `SIGHUP`.
- `plurnk-service reload` is signaled only when `50-omarchy-models.conf` changed **and** `$XDG_DATA_HOME/plurnk/plurnk.db.lock` holds a live PID, preserving `0 MB` RSS `plurnk.socket` hibernation.

## Hardware-Tuned Runtime Profiles

| Omarchy Runtime Family | Example Recipes | Emitted `PLURNK_PROVIDERS_*_<alias>` Profile | Rationale |
|---|---|---|---|
| `llamacpp*` | `inkling-2-mini-llamacpp`, `qwen4-35b-a3b-llamacpp`, `qwen3.6-35b-a3b-llamacpp` | `LLAMA_SERVER=1`, `MAX_CONCURRENCY=1`, `OUTPUT_BUDGET=25%`, `OUTPUT_FLOOR=8%`, `CONTEXT_WINDOW=<ctx>` | Pins exact `/v1/chat/completions/input_tokens` measurement, `/props` slot awareness, and single-slot KV prefix stability (`--parallel 1` + DFlash2/MTP speculative decoding). |
| `gufo*` / `basalt*` / single-node `tensorfold` | `inkling-2-mini-gufo`, `qwen3.8-27b-gufo`, `qwen3.8-flash-next-tensorfold`, `qwen4-35b-a3b-basalt-cuda-x86` | `MAX_CONCURRENCY=1`, `OUTPUT_BUDGET=25%`, `OUTPUT_FLOOR=8%`, `CONTEXT_WINDOW=<ctx>` | Reserves full prompt-cache RAM/VRAM (`--parallel 1`, `--prompt-cache-gib 8`) for sub-second multi-turn prefix reuse while leaving 75%–92% of the 64K–262K window for `log:///` context. |
| `tensorfold*-pair` / `exl3*-pair` | `deepseek-v4.1-flash-tensorfold-pair`, `glm-5.3-flash-tensorfold-pair`, `inkling-2-small-tensorfold-pair` | `MAX_CONCURRENCY=4`, `OUTPUT_BUDGET=25%`, `OUTPUT_FLOOR=8%`, `CONTEXT_WINDOW=<ctx>` | Matches cabled dual-Spark `--parallel 4` shared KV pool so root and `work`/`fork` child sessions can stream concurrently. |
| Template-constrained reasoning (`qwen4-35b-a3b*`) | `qwen4-35b-a3b-llamacpp`, `qwen4-35b-a3b-gufo`, `qwen4-35b-a3b-basalt-cuda-x86` | `REASONING_EFFORTS=low,high,xhigh` | Prevents HTTP `400` rejections from Qwen4's chat template (which rejects `medium`) while keeping `adaptive` -> `high` fallback seamless. |
