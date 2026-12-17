---
name: update-llama-server-keepalive
description: Update the upstream llama.cpp CUDA Docker image used by llama-monitor, locate the exact upstream source revision from Docker OCI metadata, reapply or adapt the ggml-cuda pipeline keepalive patch, rebuild the local base image, and roll it out safely with CLI verification and rollback.
---

# Update llama-server and reapply the CUDA keepalive patch

Use this skill when updating `llama-server` in a Dockerized `llama-monitor`
deployment while keeping the multi-GPU WDDM P-state keepalive patch
(`docs/patches/ggml-cuda-pipeline-keepalive.patch`) applied.

## Where llama.cpp lives in this setup

- `llama-monitor` does **not** vendor `llama.cpp` source in this repository.
- Its container image (`Dockerfile`) builds `FROM ${LLAMA_CPP_IMAGE}`, which
  `compose.override.yaml` passes from `.env` (defaulting to
  `ghcr.io/ggml-org/llama.cpp:server-cuda`).
- Upstream CUDA images on `ghcr.io/ggml-org/llama.cpp` (for example
  `ghcr.io/ggml-org/llama.cpp:server-cuda13-v1.2.0` or
  `ghcr.io/ggml-org/llama.cpp:server-cuda`) embed exact source provenance in
  Docker image metadata:
  - Label `org.opencontainers.image.revision`: full 40-character upstream git SHA
    (required by `git fetch --depth 1 origin <SHA>`).
  - Label `org.opencontainers.image.source`: upstream repository URL
    (`https://github.com/ggml-org/llama.cpp`).
  - Label `org.opencontainers.image.version`: release tag.
  - Environment variable `CUDA_VERSION`: exact CUDA runtime version (for example
    `13.5.0`, matching `nvidia/cuda:13.5.0-devel-ubuntu24.04`).
- In the upstream image, CUDA kernels live in a dynamically loaded plugin at
  `/app/libggml-cuda.so`. Replacing only that library on top of the exact
  upstream image via `docs/patches/Dockerfile.cuda-keepalive` preserves ABI
  compatibility with `/app/llama-server` and all other `libggml*.so` libraries.

## Prerequisites and safety rules

- Never commit `.env` or temporary clones under `test-results/`.
- On Windows with Docker Desktop + WSL 2, run `docker compose` commands from
  WSL (`wsl -d Ubuntu -- bash -lc "cd /mnt/c/... && docker compose ..."`) so
  `MODELS_DIR=/home/tom/models` binds from WSL 2 ext4 rather than an empty
  Windows path.
- Before touching the live container, capture the active config name and tag a
  rollback copy of `llama-monitor-monitor:latest`.
- Also follow `.agents/skills/cli-testing/SKILL.md` for all runtime checks
  (`wait`, `doctor`, `launch`, `smoke`, `stats`).

## Step 1 — Snapshot current state and GPU architectures

1. Check the live container's running config and image:
   ```sh
   docker exec llama-monitor-monitor-1 python cli.py status --json
   docker inspect llama-monitor-monitor-1 --format '{{.Config.Image}} {{.Image}}'
   ```
2. Tag a local rollback image before rebuilding:
   ```sh
   docker tag llama-monitor-monitor:latest llama-monitor-monitor:rollback-$(date +%Y%m%d-%H%M)
   ```
3. Detect host GPU compute capabilities so `CUDA_ARCHS` only compiles for the
   installed GPUs (e.g. `8.6`, `8.9`, `12.0` -> `86;89;120`):
   ```sh
   nvidia-smi --query-gpu=index,name,compute_cap --format=csv,noheader
   ```
   Convert each `X.Y` value to `XY`, deduplicate, sort ascending, and join with
   `;`.

## Step 2 — Pull the target upstream image and inspect metadata

1. Pull the desired upstream CUDA image (prefer a versioned CUDA 13 tag such as
   `ghcr.io/ggml-org/llama.cpp:server-cuda13-<version>`, or
   `ghcr.io/ggml-org/llama.cpp:server-cuda` for latest):
   ```sh
   docker pull "$UPSTREAM_IMAGE"
   ```
2. Extract the exact commit SHA, repo URL, version, and CUDA toolkit version:
   ```sh
   docker inspect "$UPSTREAM_IMAGE" --format '
   rev={{index .Config.Labels "org.opencontainers.image.revision"}}
   src={{index .Config.Labels "org.opencontainers.image.source"}}
   ver={{index .Config.Labels "org.opencontainers.image.version"}}
   env={{range .Config.Env}}{{println .}}{{end}}'
   ```
3. Confirm `/app/libggml-cuda.so` still exists in `$UPSTREAM_IMAGE` (and check
   for any new symlinks or SONAMEs):
   ```sh
   docker run --rm --entrypoint sh "$UPSTREAM_IMAGE" -c "ls -la /app/libggml*"
   ```
4. Pick the matching CUDA devel base image `nvidia/cuda:${CUDA_VERSION}-devel-ubuntu24.04`
   (check `/etc/os-release` in `$UPSTREAM_IMAGE` if Ubuntu major version changed).

## Step 3 — Check whether the patch applies cleanly (or merge autonomously)

1. Shallow-fetch the exact 40-char `LLAMA_CPP_REV` into an ignored workspace
   directory (`test-results/llama-update-work/`):
   ```sh
   rm -rf test-results/llama-update-work
   mkdir -p test-results/llama-update-work
   git -C test-results/llama-update-work init
   git -C test-results/llama-update-work remote add origin "${LLAMA_CPP_REPO:-https://github.com/ggml-org/llama.cpp.git}"
   git -C test-results/llama-update-work fetch --depth 1 origin "$LLAMA_CPP_REV"
   git -C test-results/llama-update-work checkout --detach FETCH_HEAD
   ```
2. Dry-run the existing patch:
   ```sh
   git -C test-results/llama-update-work apply --check "$PWD/docs/patches/ggml-cuda-pipeline-keepalive.patch"
   ```
3. **If `git apply --check` succeeds**, skip to Step 4.
4. **If `git apply --check` fails** because upstream refactored
   `ggml/src/ggml-cuda/ggml-cuda.cu`, inspect the file and port the patch
   semantically:
   - First check whether upstream added a native keepalive or WDDM P-state fix.
     If so, consider benchmarking stock (`KA=0`) before carrying the patch
     forward.
   - Otherwise, reapply the four hook points in `ggml/src/ggml-cuda/ggml-cuda.cu`:
     1. **Helper block (before `ggml_backend_cuda_free`)**: Insert
        `ggml_cuda_keepalive_cfg`, `ggml_cuda_keepalive_get_cfg()`,
        `ggml_cuda_set_flag_kernel`, `ggml_cuda_keepalive_kernel`,
        `ggml_cuda_keepalive_dev`, `g_ka_devs`, `g_ka_mutex`,
        `ggml_cuda_keepalive_get_dev()`, `ggml_cuda_keepalive_before_graph()`,
        `ggml_cuda_keepalive_after_graph()`, and `ggml_cuda_keepalive_shutdown()`.
        It MUST appear before `ggml_backend_cuda_free` so `shutdown` is declared.
        Verify these upstream helpers/macros still exist and adapt if renamed:
        `ggml_cuda_info().device_count`, `ggml_cuda_get_physical_device(device)`,
        `ggml_cuda_set_device(device)`, `CUDA_CHECK(...)`, `GGML_LOG_INFO(...)`,
        `GGML_CUDA_MAX_DEVICES`, `cuda_ctx->device`, `cuda_ctx->stream()`.
        Preserve default `GGML_CUDA_KEEPALIVE=1` values:
        `blocks=1, threads=32, timeout_ms=40, sleep_ns=5000, dev_mask=0x3u, mode=0`,
        and keep unset/`0`/`off` a zero-allocation no-op.
     2. **Teardown hook (`ggml_backend_cuda_free`)**: Call
        `ggml_cuda_keepalive_shutdown(cuda_ctx->device);` immediately before
        `delete cuda_ctx;`.
     3. **Pre-graph hook (`ggml_backend_cuda_graph_compute`)**: Call
        `ggml_cuda_keepalive_before_graph(cuda_ctx);` immediately after
        `ggml_cuda_set_device(cuda_ctx->device);`.
     4. **Post-graph hook (`ggml_backend_cuda_graph_compute`)**: Call
        `ggml_cuda_keepalive_after_graph(cuda_ctx);` immediately after
        `ggml_cuda_graph_evaluate_and_capture(...)` (or its equivalent graph
        execution call) and before `cuda_ctx->convert_scratch_clear();`.
   - Regenerate the tracked patch file from the clean diff:
     ```sh
     git -C test-results/llama-update-work diff ggml/src/ggml-cuda/ggml-cuda.cu > docs/patches/ggml-cuda-pipeline-keepalive.patch
     ```
   - Verify the regenerated patch applies cleanly on a reset checkout:
     ```sh
     git -C test-results/llama-update-work checkout -- ggml/src/ggml-cuda/ggml-cuda.cu
     git -C test-results/llama-update-work apply --check "$PWD/docs/patches/ggml-cuda-pipeline-keepalive.patch"
     ```
   - Also update the default `ARG` values in
     `docs/patches/Dockerfile.cuda-keepalive` if you want the repository defaults
     to track the new release.

## Step 4 — Build and pre-verify the patched base image

1. Build `llama-cpp-local:<tag>-ka` using `docs/patches/Dockerfile.cuda-keepalive`
   (choose a clear local tag derived from the upstream tag, e.g.
   `llama-cpp-local:server-cuda13-v1.3.0-ka`):
   ```sh
   docker build -f docs/patches/Dockerfile.cuda-keepalive \
     --build-arg BASE_LLAMA_IMAGE="$UPSTREAM_IMAGE" \
     --build-arg CUDA_DEVEL_IMAGE="nvidia/cuda:${CUDA_VERSION}-devel-ubuntu24.04" \
     --build-arg LLAMA_CPP_REV="$LLAMA_CPP_REV" \
     --build-arg CUDA_ARCHS="$CUDA_ARCHS" \
     -t "llama-cpp-local:${LOCAL_TAG}" \
     docs/patches
   ```
2. Verify the binary loads our patched `libggml-cuda.so` and sees all GPUs
   before touching the live service:
   ```sh
   docker run --rm --gpus all --entrypoint sh "llama-cpp-local:${LOCAL_TAG}" -c \
     "grep -qa GGML_CUDA_KEEPALIVE /app/libggml-cuda.so && /app/llama-server --version && /app/llama-server --list-devices"
   ```
   Confirm `GGML_CUDA_KEEPALIVE` is present and all expected CUDA devices appear.

## Step 5 — Roll out to live llama-monitor and verify

1. Update local `.env` (gitignored):
   - Set `LLAMA_CPP_IMAGE=llama-cpp-local:${LOCAL_TAG}`
   - Set `GGML_CUDA_KEEPALIVE=1` (or a custom tuning string if needed; `mask=3`
     covers GPU 0 and GPU 1 by default).
2. Rebuild and recreate `llama-monitor` from WSL 2:
   ```sh
   wsl -d Ubuntu -e bash -lc "cd /mnt/c/Users/Tom/Documents/Repos/llama-monitor && docker compose up --build -d"
   ```
   If BuildKit inside WSL 2 fails with `failed to xattr ... permission denied`
   on Windows NTFS paths, build the monitor image from Windows and recreate via
   WSL 2 so `/home/tom/models` still binds natively from WSL 2 ext4:
   ```sh
   docker build --build-arg "LLAMA_CPP_IMAGE=llama-cpp-local:${LOCAL_TAG}" -t llama-monitor-monitor:latest .
   wsl -d Ubuntu -e bash -lc "cd /mnt/c/Users/Tom/Documents/Repos/llama-monitor && docker compose up -d --no-build"
   ```
3. Verify with the bundled CLI inside `llama-monitor-monitor-1`:
   ```sh
   docker exec llama-monitor-monitor-1 python cli.py wait --backend --timeout 30 --json
   docker exec llama-monitor-monitor-1 python cli.py doctor --json
   docker exec llama-monitor-monitor-1 python cli.py launch --config "$ACTIVE_CONFIG" --wait --timeout 300 --json
   docker exec llama-monitor-monitor-1 python cli.py smoke --timeout 60 --json
   docker exec llama-monitor-monitor-1 python cli.py stats --json
   ```
4. Verify keepalive activation and idle power return:
   - Check logs (`cli.py logs --tail 200 --json` or `docker logs`) for:
     `ggml_cuda_keepalive_get_dev: enabled pipeline keepalive on GPU 0 (blocks=1 threads=32 ms=40 sleep_ns=5000 mode=0)`
     and `GPU 1`.
   - Wait ~6 seconds after smoke/generation finishes and run:
     ```sh
     nvidia-smi --query-gpu=index,name,pstate,clocks.sm,clocks.mem,utilization.gpu,power.draw,memory.free --format=csv
     ```
     Confirm GPU 1 and GPU 2 drop back to `0%` compute utilization and idle
     power (~25–35 W total across all three cards).
   - If you also want to verify P2 lock under load, run a short 256–512 token
     completion and confirm GPU 0 and GPU 1 hold full SM/memory clocks instead
     of collapsing to 225–345 MHz SM / 810–5001 MHz mem.

## Step 6 — Cleanup and rollback

- Always delete the temporary upstream clone when done:
  ```sh
  rm -rf test-results/llama-update-work
  ```
- If any check fails after rollout:
  1. Restore the previous `LLAMA_CPP_IMAGE` (or set `GGML_CUDA_KEEPALIVE=0` to
     disable the patch without even rebuilding) in `.env`.
  2. Either re-run `docker compose up --build -d` from WSL 2, or retag the
     saved rollback image and recreate without building:
     ```sh
     docker tag llama-monitor-monitor:rollback-<stamp> llama-monitor-monitor:latest
     wsl -d Ubuntu -- bash -lc "cd /mnt/c/Users/Tom/Documents/Repos/llama-monitor && docker compose up -d --no-build"
     ```
  3. Re-run `cli.py wait --backend`, `doctor`, and `launch --config "$ACTIVE_CONFIG" --wait`.
- If the patch file or `Dockerfile.cuda-keepalive` defaults were updated, commit
  only repository files on a feature branch (never `.env`), run repo tests, and
  push.
