# Qwen4 performance on three NVIDIA GPUs

Updated 29 December 2026. This record compares Qwen4-35B-A3B UD-Q5_K_XL
and Unsloth Dynamic 3.5 UD-Q6_K on a 4070 SUPER driving the desktop,
a 3060 Ti and a 5060 Ti. Sections 1–13 cover the original Q5 tuning.
[Section 14](#14-qwen4-dynamic-35-q6_k-on-the-same-three-cards) compares
the quantizations and documents the Q6 placement tests.
[Section 15](#15-q5_k_xl-with-the-q8-engram) compares the original Q6 profile,
Q5 with the Q8 Engram, and Q5 with its original table.
[Section 16](#16-redistributing-q6-experts-for-the-display) tests Q6
expert placement, prompt batches and KV cache precision.

[Section 17](#17-q8-kv-at-144k-to-192k) supersedes earlier Q6 settings.
Sections 14–16 record historical tests with lower cache precisions.

## Q6 recommendation for a multi-display desktop

The minimum KV precision on this machine is **Q8_0 for both keys and
values, including any draft cache**. Use at least 128K context and
target 144K or more. All current Q6 profiles use the same Q6_K model,
lazy Q8_0 Engram, CPU F16 projector and patched CUDA 13 v1.2.0 image
with `GGML_CUDA_KEEPALIVE=1`. The Q5 alias is for existing clients.

### 144K MTP default

On 29 December 2026 the operator chose
`Qwen-4-35B-A3B-Dynamic3.5-Q6_K-144K-Q8-MTP` for daily coding.
This is the saved default. Autostart remains off. Check the active
profile and saved default separately with `python cli.py status --json`
before a restart. The older 144K Fast and Display presets have different
expert placements.

The [matched coding tests](#18-144k-q8-with-mtp-and-display-headroom)
favored MTP for generation. Use 164K for more display headroom or large
fresh prompts, and 192K for longer sessions. The Q8 Engram works with
both MTP and n-gram speculation. Only the MTP profile below allocates
a separate draft cache.

```sh
llama-server -m /models/Qwen4-35B-A3B-UD-Q6_K-00001-of-00002.gguf --port 8001 \
--host 0.0.0.0 --alias Qwen-4-35B-A3B-Dynamic3.5-Q6_K,Qwen-4-35B-A3B-Q5 \
-c 147456 -np 1 -t 12 --poll 0 --batch-size 512 --ubatch-size 192 \
--load-mode dio --jinja -ctk q8_0 -ctv q8_0 -ctkd q8_0 -ctvd q8_0 -mg 2 -bs \
--temp 1.0 --top-k 20 --min-p 0.0 --spec-type draft-mtp --spec-draft-n-max 2 \
--fit off --gpu-layers all --split-mode layer --device CUDA1,CUDA0,CUDA2 --tensor-split 10,12,20 \
--override-tensor '^blk[.]40[.]ffn_(gate|up|gate_up|down).*=CUDA2,^blk[.]10[.]ffn_(up|gate|down)_exps[.]weight=CUDA1,^blk[.]21[.]ffn_(down)_exps[.]weight=CUDA2' \
--mmproj /models/Qwen4-35B-A3B-mmproj-F16.gguf --no-mmproj-offload
```

### 164K display profile

Select `Qwen-4-35B-A3B-Dynamic3.5-Q6_K-164K-Q8-Display` for 167,936 tokens.
It leaves more room on all three GPUs and processes fresh prompts faster
than the 192K option. Recheck the display margin with the intended
monitors and applications running.

```sh
llama-server -m /models/Qwen4-35B-A3B-UD-Q6_K-00001-of-00002.gguf --port 8001 \
--host 0.0.0.0 --alias Qwen-4-35B-A3B-Dynamic3.5-Q6_K,Qwen-4-35B-A3B-Q5 \
-c 167936 -np 1 -t 12 --poll 0 --batch-size 1536 --ubatch-size 384 \
--load-mode dio --jinja -ctk q8_0 -ctv q8_0 -ctkd q8_0 -ctvd q8_0 -mg 2 -bs \
--temp 1.0 --top-k 20 --min-p 0.0 --spec-type ngram-simple --spec-draft-n-max 2 \
--fit off --gpu-layers all --split-mode layer --device CUDA1,CUDA0,CUDA2 --tensor-split 11,10,21 \
--override-tensor '^blk[.]10[.]ffn_(up|gate)_exps[.]weight=CUDA2' \
--mmproj /models/Qwen4-35B-A3B-mmproj-F16.gguf --no-mmproj-offload
```

### 192K long-context profile

Use `Qwen-4-35B-A3B-Dynamic3.5-Q6_K-192K-Q8-Long` for sessions
that need an extra 48K tokens over the 144K default.

```sh
llama-server -m /models/Qwen4-35B-A3B-UD-Q6_K-00001-of-00002.gguf --port 8001 \
--host 0.0.0.0 --alias Qwen-4-35B-A3B-Dynamic3.5-Q6_K,Qwen-4-35B-A3B-Q5 \
-c 196608 -np 1 -t 12 --poll 0 --batch-size 1024 --ubatch-size 256 \
--load-mode dio --jinja -ctk q8_0 -ctv q8_0 -ctkd q8_0 -ctvd q8_0 -mg 2 -bs \
--temp 1.0 --top-k 20 --min-p 0.0 --spec-type ngram-simple --spec-draft-n-max 2 \
--fit off --gpu-layers all --split-mode layer --device CUDA1,CUDA0,CUDA2 --tensor-split 11,10,21 \
--override-tensor '^blk[.]10[.]ffn_(up)_exps[.]weight=CUDA2,^blk[.]10[.]ffn_(gate)_exps[.]weight=CUDA0' \
--mmproj /models/Qwen4-35B-A3B-mmproj-F16.gguf --no-mmproj-offload
```

The launcher supplies the model and port separately. The 164K and 192K layouts run
blocks 0–10 on CUDA1, 11–20 on CUDA0 and 21–39 plus output on CUDA2.
Block 10's routed up and gate tensors are 176 MiB each. At 164K,
both move to CUDA2. At 192K, up moves to CUDA2 and gate moves to
CUDA0 to leave enough space on CUDA2. Both layouts omit the MTP
head and use n-gram speculation with no separate draft KV allocation.

## Previous Q5 recommendation

Use **12/10/18 with the 3060 Ti first (`--device CUDA1,CUDA0,CUDA2
--tensor-split 10,12,20`), 192K context (`-c 196608`), MTP depth 2,
single-slot backend sampling (`-np 1 -ctkd q8_0 -ctvd q8_0 -bs --poll 0`),
prompt reuse, and the `ggml-cuda` pipeline keepalive patch
(`GGML_CUDA_KEEPALIVE=1`)** for agentic coding on this workstation when the
RTX 4070 SUPER (`CUDA0`) also drives a 4K HDR high-refresh monitor.

Shifting one layer (~610 MiB) from display GPU 0 (`13/9/18`) to headless
GPU 1 (`12/10/18`) more than **doubles** GPU 0's free VRAM margin at 192K
context (**1,501 MiB free** under a live 128K-token prompt vs. 743 MiB on
`13/9/18`) while preserving full ~90–94 tokens/s sustained decode (**93.53
tokens/s** cached 8K→1K, **80.95 tokens/s** at 64K, **73.2–76.1 tokens/s**
at 128K, **97.73 tokens/s** on the live FizzBuzz check) and dropping all
three GPUs to **P8 idle (14.5–25.2 W total, 0% compute util on GPU 1/2)**
within seconds after generation ends. On the three-seed 8K→4,096 fresh
validation (`13/9/18`), the keepalive patch cut median wall time from
**94.92 to 46.88 seconds** (**43.80 to 91.67 tokens/s**, 2.09× decode;
cached 4,096 dropped from **100.70 to 42.34 seconds**, **94.44 tokens/s**)
and completely eliminated the WDDM order-reversal clock collapse.

| Physical ID | Card | VRAM | PCIe | Role | Main layers | Execution position |
|---|---|---:|---|---|---:|---:|
| CUDA0 | RTX 4070 SUPER | 12 GB | 4.0 ×16 | 4K HDR display | 12 | 2 |
| CUDA1 | RTX 3060 Ti | 8 GB | 3.0 ×1 | Headless | 10 | 1 |
| CUDA2 | RTX 5060 Ti | 16 GB | 4.0 ×4 | Headless | 18 (+MTP/out) | 3 |

Use llama.cpp v1.2.0 (CUDA 13, build `b13368-7b923e60a`) built with
[docs/patches/Dockerfile.cuda-keepalive](patches/Dockerfile.cuda-keepalive)
and
[docs/patches/ggml-cuda-pipeline-keepalive.patch](patches/ggml-cuda-pipeline-keepalive.patch)
(`llama-cpp-local:server-cuda13-v1.2.0-ka`), with `GGML_CUDA_KEEPALIVE=1`
in `.env` (passed through by `compose.override.yaml`; explicit equivalent:
`blocks=1,threads=32,ms=40,sleep=5000,mask=3,mode=0`). For future upstream
updates, use the workspace skill
[.agents/skills/update-llama-server-keepalive/SKILL.md](../.agents/skills/update-llama-server-keepalive/SKILL.md).

Set the model to the first GGUF shard. The following are the exact inference
flags saved in `Qwen-4-35B-A3B-Q5-192K-Fast` (keeping `--alias
Qwen-4-35B-A3B-Q5` so existing coding clients work unchanged):

```sh
-c 196608 -np 1 -t 12 --poll 0 --load-mode dio --jinja \
  -ctk q8_0 -ctv q8_0 -ctkd q8_0 -ctvd q8_0 -mg 2 -bs \
  --temp 1.0 --top-k 20 --min-p 0.0 \
  --spec-type draft-mtp --spec-draft-n-max 2 \
  --fit off --gpu-layers all --split-mode layer \
  --device CUDA1,CUDA0,CUDA2 --tensor-split 10,12,20 \
  --override-tensor '^blk[.]40[.]ffn_(gate|up|gate_up|down).*=CUDA2'
```

Adjustments for alternate needs:
- **Extra 4K HDR desktop VRAM margin**: Lower `-c 196608` to `-c 163840`
  (1,624 / 723 / 1,069 MiB free) or `-c 131072` (~1.75 GiB free on GPU 0).
- **More headless GPU 1 margin (non-display-constrained)**: Swap
  `--tensor-split 10,12,20` to `9,13,20` (`13/9/18`: 743 / 1,251 / 807 MiB
  free at 192K, 1,128 / 1,551 / 1,517 MiB free at 120K).
- **Concurrent client sessions**: Raise `-np 1` to `-np 2` or `-np 4`
  (reduces free VRAM slightly and may warrant `-c 120000`).
- **Without rebuilding `llama.cpp`**: The same flags on stock v1.2.0 still
  improve 4,096-token fresh latency over the earlier 4-slot baseline
  (95.30 vs. 101.49 s on seed 145) while freeing ~300 MiB on CUDA2, though
  sustained decode still decays to ~44 tokens/s under Windows WDDM P-state
  downclocking.

Splits in this document always list **physical** GPUs 0/1/2. The tensor
split follows **execution** order and counts two additional blocks on
CUDA2 for MTP and output. Use the regex without shell quotes in a launcher
value. Check for 12/10/18 primary layers (or 13/9/18 for `9,13,20`),
output on CUDA2 and eight block 40 feed-forward tensor overrides on CUDA2.
For native `/completion` requests use `cache_prompt: true` when reusing a
prefix. Benchmarks pinned slot zero to control reuse.

For automatic fitting, switch back to the saved `Qwen-4-35B-A3B-Q5`
profile (or remove the device, tensor split, split mode, GPU layers and
tensor override options and set `--fit on`). With the keepalive patch
active, MTP depth 1 (`--spec-draft-n-max 1`) is a close runner-up on long
4K outputs (47.43 s median vs. 46.88 s for depth 2, slightly lower energy
at 2.48 vs. 2.55 J/tok), while depth 2 remains slightly faster across
256–1,024-token replies.

### Where the throughput numbers come from

- **~90–94 tokens/s sustained (8K prompt)**: Patched `libggml-cuda.so`
  (`GGML_CUDA_KEEPALIVE=1`, 1-warp on GPU 0 and GPU 1) with `-np 1 -ctkd
  q8_0 -ctvd q8_0 -bs --poll 0` and MTP depth 2. On `12/10/18` at 192K,
  8K→1,024 cached reached **93.53 tokens/s** (`10.75 s`, `0.13 s` TTFT)
  and 8K→4,096 fresh reached **89.69 tokens/s** (`90.99 tokens/s` at
  160K). On `13/9/18` three paired seeds (145–147) at 120K produced a
  median of **91.67 tokens/s** fresh (**46.88 s** total) and **94.44
  tokens/s** cached (**42.34 s** total, seed 145), with tail 256-token
  bursts up to 112.8 tokens/s.
- **~73–81 tokens/s at 64K–128K context**: At `-c 196608` (192K capacity),
  `12/10/18` reached **80.95 tokens/s** at 64K and **73.22–76.10 tokens/s**
  at 128K with **1,501 MiB** free on the 4070 SUPER; `13/9/18` reached
  **81.18 tokens/s** at 64K, **75.89 tokens/s** at 128K, and **74.19
  tokens/s** (**0.76 s** TTFT) on a cached 128K follow-up turn with
  **743 MiB** free on the 4070 SUPER.
- **Historical stock v1.2.0 baselines (sections 1–7)**: On unmodified
  v1.2.0 with `-np 4`, 32K→256 reached 75.31 tokens/s on 13/9/18 order
  102, while 8K→4,096 dropped to ~41.2 tokens/s (101.49 s) because WDDM
  downclocked GPU 0 and GPU 1 during inter-split pipeline bubbles.

## How to read the measurements

This host used a Ryzen 9 9900X with 32 GB DDR5-4800, Docker Desktop on
WSL 2 and a read-only model mount. Each isolated launch had a 64-token
warmup. One active client streamed a coding task with frozen prompt token
IDs and varying amounts of code. Input lengths 512, 8K and 32K mean 512,
8,192 and 32,768 tokens. The initial sweeps used seeds 145–147, rotating
input sizes. Each figure is a median of three requests unless labeled
otherwise. Draft acceptance pools counts within a group.

Total seconds include prompt processing and streaming. First token means
first nonempty content, including reasoning. Rates in tokens/s come from
server timings unless explicitly measured between streamed tokens. Runs
were sequential. Sampling, background load and free VRAM vary. These tests
measure latency and throughput for one workload. Quality, simultaneous
requests and a full 120K context remain untested.

## 1. Image upgrade

Both images auto-fit 15/8/17 at depth 2. Each generated 256 tokens per
request. The old build was v1.1.1 (`b12977-1579b0254`). These figures
compare deployed stacks, including their dependencies.

| Input | Build | Prompt tok/s | First token (s) | Decode tok/s | Total (s) |
|---:|---|---:|---:|---:|---:|
| 512 | v1.1.1 | 762.33 | 1.44 | 49.21 | 6.57 |
| 512 | v1.2.0 | 946.60 | 1.23 | 54.79 | 5.84 |
| 8K | v1.1.1 | 1,158.95 | 7.67 | 51.83 | 12.56 |
| 8K | v1.2.0 | 1,692.20 | 5.00 | 57.40 | 9.38 |
| 32K | v1.1.1 | 1,069.37 | 31.23 | 48.81 | 36.46 |
| 32K | v1.2.0 | 1,865.30 | 18.12 | 61.44 | 22.04 |

Adopted v1.2.0 as the baseline. CUDA host model allocation fell from
1,451.98 to 1,032.32 MiB. Overall acceptance rose from 54.3% to 55.6%.

## 2. Automatic fitting and draft depth

Each cell by input length gives **total seconds / decode tokens per second**
for 256 generated tokens. The depth 2 row is a fresh repeat of the baseline.

| MTP | 512 | 8K | 32K | Accepted |
|---|---:|---:|---:|---:|
| Off | 4.96 / 62.65 | 7.99 / 62.13 | 18.68 / 58.18 | — |
| 1 | 5.67 / 56.66 | 8.98 / 64.78 | 22.47 / 58.44 | 74.8% |
| 2 | 5.77 / 55.66 | 9.25 / 56.97 | 22.84 / 62.54 | 55.6% |
| 3 | 6.57 / 47.30 | 9.84 / 49.53 | 22.68 / 53.02 | 39.8% |
| 4 | 7.00 / 44.86 | 10.44 / 46.55 | 24.06 / 47.21 | 32.3% |

Off won all nine paired total-time comparisons against the initial baseline.
With MTP enabled, automatic fitting used an extra 634.47 MiB of CUDA host
model memory. That prompted a controlled placement comparison.

## 3. MTP expert placement

Depth 2, same 256-token format. The first two runs below kept the same
partial layer 14 placement. Only the destination of the eight MTP tensors
changed. The final run moved the entire layer to CUDA1.

| Physical split and MTP location | 512 | 8K | 32K | CUDA host MiB | Minimum free MiB by GPU |
|---|---:|---:|---:|---:|---|
| 15/8/17 host control | 5.76 / 54.30 | 9.58 / 57.81 | 22.76 / 59.97 | 1,032.32 | 99 / 1,916 / 2,499 |
| 15/8/17 CUDA2 | 5.00 / 64.45 | 8.81 / 63.19 | 21.38 / 67.86 | 397.85 | 88 / 1,916 / 1,865 |
| 14/9/17 CUDA2 | 4.40 / 77.23 | 8.09 / 71.04 | 19.08 / 75.68 | 397.85 | 135 / 1,506 / 1,865 |

Moving the MTP tensors alone improved decode by 9–19%. The separate
14,648.77 MiB memory-mapped lookup table remained on the host. Loader
logs confirm allocation, without establishing continuous VRAM residency.

## 4. Whole layers and device order

Fresh depth 2 sweep, same format. All layouts kept MTP and output on CUDA2.

| Physical split | Order | 512 | 8K | 32K | Sum of medians (s) | Minimum free MiB by GPU |
|---|---|---:|---:|---:|---:|---|
| 14/9/17 | 012 | 4.47 / 73.00 | 8.08 / 70.17 | 19.60 / 77.05 | 32.15 | 443 / 1,506 / 1,865 |
| 13/10/17 | 012 | 4.53 / 72.41 | 7.85 / 79.29 | 20.40 / 77.39 | 32.78 | 1,065 / 886 / 1,865 |
| 13/9/18 | 012 | 4.79 / 67.54 | 7.87 / 72.86 | 19.84 / 74.70 | 32.50 | 1,065 / 1,506 / 1,245 |
| 13/9/18 | 102 | 4.71 / 69.04 | 7.65 / 72.45 | 19.81 / 75.31 | 32.18 | 1,098 / 1,464 / 1,245 |

14/9/17 had the smallest sum, so it was used for the depth comparison.
13/9/18 in order 102 became the everyday recommendation for its VRAM margin.

## 5. Draft depth after manual placement

8K input, 14/9/17 in order 012. Each response column gives total seconds /
decode tokens per second. Each cached run immediately followed its matched
fresh 1,024-token run. The last two depths were screened at 256 tokens only.

| MTP | Fresh 256 | Fresh 1,024 | Cached 1,024 | Accepted at 256 |
|---|---:|---:|---:|---:|
| Off | 8.48 / 52.84 | 33.44 / 34.01 | 52.51 / 19.26 | — |
| 1 | 7.53 / 73.62 | 21.76 / 57.12 | 37.25 / 27.22 | 76.4% |
| 2 | 7.62 / 72.15 | 23.47 / 52.48 | 26.82 / 37.86 | 54.4% |
| 3 | 7.92 / 69.67 | — | — | 44.2% |
| 4 | 8.34 / 60.05 | — | — | 35.7% |

Depth 1 won fresh 1,024-token replies. Depth 2 won repeated prompts.
Each repeat reused 8,188 tokens but took longer overall. Request order
was a confounder, which led to the next test.

## 6. Sustained generation and prompt reuse

8K input, depth 2, seed 145. Each pair started after an uncached 8K
prefill and eight generated tokens, excluded from the timings. One pair
per row, with both orders tested at 1,024 tokens. EOS was ignored to reach
the requested length. Output text matched within all 12 pairs by SHA-256
and differed across layouts. Times are total seconds / decode tokens per second.

| Split and order | Output | First measured | Fresh | Cached |
|---|---:|---|---:|---:|
| 14/9/17 012 | 256 | Fresh | 7.06 / 79.2 | 3.88 / 66.8 |
| 14/9/17 012 | 512 | Cached | 11.31 / 71.1 | 7.25 / 70.5 |
| 14/9/17 012 | 1,024 | Fresh | 21.33 / 57.6 | 24.67 / 41.0 |
| 14/9/17 012 | 1,024 | Cached | 20.40 / 61.5 | 16.63 / 60.9 |
| 14/9/17 012 | 2,048 | Cached | 47.22 / 46.5 | 44.53 / 45.3 |
| 14/9/17 012 | 4,096 | Fresh | 100.99 / 41.4 | 100.06 / 40.2 |
| 13/9/18 102 | 256 | Fresh | 7.43 / 70.6 | 4.46 / 57.6 |
| 13/9/18 102 | 512 | Cached | 11.51 / 68.5 | 7.57 / 67.5 |
| 13/9/18 102 | 1,024 | Fresh | 23.55 / 51.2 | 27.47 / 36.9 |
| 13/9/18 102 | 1,024 | Cached | 23.81 / 51.7 | 19.40 / 52.3 |
| 13/9/18 102 | 2,048 | Cached | 51.18 / 42.5 | 47.41 / 42.5 |
| 13/9/18 102 | 4,096 | Fresh | 101.49 / 41.2 | 100.70 / 40.0 |

Caching cut median first-token time from 3.93 to 0.14 seconds. Reversing
order changed the outcome at 1,024 tokens on both layouts. Keep reuse on.

Across 280 streamed 128-token intervals, 44 matched positions in identical
responses had markedly different memory clocks. In the low group the
3060 Ti and 5060 Ti ran at 810 and 7,001 MHz. The higher group ran at
least 5,001 and 13,801 MHz respectively. All 44 low intervals were slower,
with median paired loss of 38.7% (40.6% on 14/9/17 and 38.3% on 13/9/18).
The low state occurred 16 times on fresh requests and 28 times on cached
requests. Intervals within one response are correlated.

Clock-event monitoring began partway through the first layout. All 416
sampled 3060 Ti readings at 810 MHz during decode had the idle flag.
No thermal slowdown or software power cap flags appeared in 4,098 sampled
GPU readings during decode. Median server CPU use was about one logical
core. Several clocks changed together, so the comparison cannot assign
the slowdown to one card or predict a fixed-clock speedup.

## 7. Clock behavior under extra CUDA work

16 December 2026, same v1.2.0 build and recommended 13/9/18 profile.
Windows denied the memory clock change without administrator rights.
The elevation request was cancelled. No driver settings changed.

As a separate test, a Windows CUDA process repeatedly wrote a 32 MiB
buffer six times about every 20 ms on each selected card. This consumes
GPU resources and cannot isolate the effect of clock speed. Each row is
one fresh 8K request at seed 145. The text matched the earlier response
for that length. Watts sum mean board power across all three GPUs during
decode. The last column shows the fraction of 3060 Ti samples at or below
810 MHz during decode.

| Extra work | Output | Total (s) | Decode tok/s | Watts | Peak °C | Low clock |
|---|---:|---:|---:|---:|---:|---:|
| None | 1,024 | 24.74 | 50.02 | 117.5 | 44 | 10.2% |
| 3060 Ti | 1,024 | 21.28 | 57.73 | 131.2 | 55 | 0% |
| 3060 Ti and 5060 Ti | 1,024 | 21.53 | 58.62 | 138.8 | 63 | 0% |
| None | 4,096 | 99.13 | 42.29 | 101.6 | 52 | 31.2% |
| 3060 Ti | 4,096 | 96.30 | 43.71 | 109.8 | 61 | 0% |

**Leave the extra workload off.** On the long response it eliminated
sampled low clocks on the 3060 Ti, but throughput rose only 3.4% and
power rose 8.1%. The second card added little on the short run. We stopped
before completing the two-card long run, the three-card runs or a repeat
control. The single observations cannot establish a repeatable gain.
The original saved automatic profile remains unchanged.

## 8. Screening split modes, loading modes, and single-slot flags

17 December 2026, same v1.2.0 build (`b13368-7b923e60a`), isolated
container with native WSL 2 `/models` mount (23.47 GiB WSL 2 VM RAM).

### Model anatomy (`qwen4exp`)

Inspecting GGUF metadata and loader allocations clarified why memory and
placement behave the way they do:
- **Total size**: 40.22 GiB across 2 shards (`56.38B` total parameters,
  `general.architecture = qwen4exp`).
- **Per-layer token embeddings (PLE)**: `blk.1.per_layer_token_embd.weight`
  alone is **14,648.77 MiB**, exceeding llama.cpp's 4 GiB `--lazy-mode auto`
  threshold so it is read lazily from storage instead of occupying VRAM or
  RAM.
- **Trunk & MTP**: 40 trunk layers (**30 Gated DeltaNet SSM** layers + **10
  QSA sparse-indexer full-attention** layers with `top_k = 2048`,
  `compress_ratios = 4`), 4-stream hyper-connections (`n_embd_out = 8192`),
  plus 1 MTP draft layer (`blk.40`, whose 8 FFN tensors total 634.47 MiB).

### Structural `llama-bench` screen (split mode and loading mode)

| Configuration | `pp2048` (tok/s) | `tg256` (tok/s) | Notes |
|---|---:|---:|---|
| `--split-mode layer` + `--load-mode dio` (default `--lazy-mode auto`) | 2,122.2 | 49.6 | Fast load (~20 s), low RSS (~1.5 GiB) |
| `--split-mode tensor` (NCCL, `-ncmoe 6` to fit) | 410.2 | 27.9 | Replicated ~3.78 GiB/GPU; 3060 Ti PCIe 3.0 ×1 choked NCCL all-reduce |
| `--split-mode layer` + `--load-mode mmap` | 491–926 | 20.8–42.0 | Thrashed page cache in 23.5 GiB WSL 2 VM |
| `--split-mode layer` + `--load-mode dio --lazy-mode off` | **5,303** (rep 2) | ~49 | Surprising 2.5× prefill jump, but pinned 14.6 GiB `CUDA_Host` RAM (3+ min load, 1.4 GiB swap); unusable |
| Same with `per_layer_token_embd.weight=CPU` | ~2,100 | ~49 | Avoided pinning, no decode gain; kept `--load-mode dio` with `--lazy-mode auto` |

### Stock v1.2.0 server flag & split screen (8K→1,024, seed 145)

Each row ran one fresh and one cached 8K→1,024 pair (`-c 120000`, `dio`,
MTP + output on CUDA2 unless noted). Values are **total seconds / decode
tokens per second**.

| Variant | Slots | Fresh 1K | Cached 1K | Acc % | Min free MiB (0/1/2) | Key observation |
|---|---:|---:|---:|---:|---|---|
| `13/9/18 102`, depth 2 (baseline) | 4 | 26.48 / 44.27 | 22.59 / 44.48 | 56.7% | 634 / 1,459 / 1,235 | Stock WDDM clock collapse |
| `13/9/18 102`, depth 1 | 4 | 24.34 / 48.86 | 25.36 / 39.62 | 74.0% | 648 / 1,461 / 1,237 | Cached slowed by downclocking |
| `13/9/18 102`, MTP off | 4 | 34.79 / 31.78 | 31.61 / 31.74 | — | 449 / 1,025 / 1,949 | Slowest baseline |
| `13/9/18 102`, `-np 1 -ctkd/-ctvd q8_0 -bs --poll 0` | 1 | **21.45 / 57.09** | 23.99 / 41.92 | 56.9% | **1,003 / 1,561 / 1,519** | Freed +126/+102/+284 MiB VRAM; faster fresh |
| `13/9/18 102`, `--spec-type draft-mtp,ngram-cache` | 1 | 48.74 / 22.27 | 42.88 / 23.35 | 25.9–35.2% | 899 / 1,561 / 1,519 | Severe regression; ruled out |
| `14/7/19 012`, `-np 1 -bs` | 1 | 25.67 / 45.75 | 32.23 / **31.17** | 56.4% | 367 / 2,839 / 907 | Lower CUDA1 duty cycle triggered 810 MHz P5 |
| `13/8/19 102`, `-np 1 -bs` | 1 | 26.03 / 45.05 | 34.55 / **29.06** | 54.3% | 1,039 / 2,175 / 907 | Worst stock cached; CUDA1 fell to 810 MHz |
| `13/6/21 021`, `-np 1 -bs` | 1 | 26.57 / 45.36 | 26.29 / 38.16 | 60.9% | 1,003 / 2,237 / 875 | Reordering 3060 Ti last hurt prefill (1,742 pp) |
| `13/9/18 102`, `token_embd.weight=CUDA1` | 1 | 23.69 / 50.39 | 24.83 / 40.48 | 56.9% | 1,039 / 1,163 / 1,519 | Consumed 398 MiB on CUDA1, no decode win |

- **CUDA graph diagnostics (`GGML_CUDA_GRAPH_DEBUG=1`)**: Confirmed that
  CUDA graphs *do* capture and replay cleanly across all three GPU splits
  (`splits = 4`: CPU + CUDA1 + CUDA0 + CUDA2). Per-split timestamps
  confirmed that warm splits took only ~3.8 ms on CUDA0 (13 layers) and
  ~6.9 ms on CUDA2 (18 layers), whereas downclocked splits slowed 6–10×
  because **both SM clocks and memory clocks** decayed during inter-split
  pipeline idle bubbles (4070 SUPER stuck in P3 `5,001 MHz` mem and
  decaying to `225–345 MHz` SM; 3060 Ti decaying to `255–345 MHz` SM and
  `810 MHz` mem). That explained why the DMA-only `cuMemsetD32Async` test
  in section 7 yielded only +3.4%: it did not keep SM clocks up.
- **`GGML_CUDA_GRAPH_OPT=1` and `token_embd.weight=CUDA2`**: Both were
  tested under locked P2 clocks and found neutral to slightly slower
  (89.1–90.2 and 88.4–88.5 tok/s vs. 89.8–90.2 tok/s at the same
  keepalive setting; `token_embd=CUDA2` also slowed 8K prefill from 2,151
  to 1,760 tok/s when CUDA1 runs first). Both left off.

## 9. Custom `llama.cpp` pipeline keepalive (`GGML_CUDA_KEEPALIVE`)

17 December 2026. To eliminate WDDM P-state decay without Windows
administrator privileges, driver changes, or idle power draw, we patched
`ggml/src/ggml-cuda/ggml-cuda.cu` at exact commit `7b923e60a`
([docs/patches/ggml-cuda-pipeline-keepalive.patch](patches/ggml-cuda-pipeline-keepalive.patch))
and rebuilt `libggml-cuda.so` for `sm_86;sm_89;sm_120` in Docker on top
of `llama-monitor-monitor:qwen4-v1.2.0` (image tag
`llama-monitor-monitor:qwen4-v1.2.0-ka`).

Mechanism: when `GGML_CUDA_KEEPALIVE` is enabled on multi-GPU runs, a
1-thread device flag kernel (`busy_flag`) brackets each GPU's
`ggml_backend_cuda_graph_compute` on the main stream. After a GPU's
graph completes (`busy_flag = 0`), a low-priority non-blocking stream
runs a tiny keepalive kernel during the inter-split pipeline bubble while
the other GPUs execute. The microsecond the next graph begins on that
GPU (`busy_flag = 1`), the keepalive kernel exits immediately (zero
contention with inference). If no new graph arrives within `ms` (default
40 ms), the kernel self-terminates via `clock64()` so GPUs drop back to
idle P8 power (~28 W total across all three cards, 0% GPU 1/2 util).

Tuning sweep on 13/9/18 order 102 (`-np 1 -ctkd q8_0 -ctvd q8_0 -bs
--poll 0`, MTP depth 2, 8K→1,024 seed 145, identical binary; every run
matched SHA-256 `44870a60`):

| `GGML_CUDA_KEEPALIVE` setting | Fresh 1K | Cached 1K | SM MHz (0/1/2) | Mem MHz (0/1/2) | Watts | J/tok |
|---|---:|---:|---|---|---:|---:|
| `0` (stock control) | 22.05 / 55.17 | 25.38 / 39.57 | 345 / 255 / 2130 | 5001 / 5001 / 13801 | 105.0 | 2.65 |
| `blocks=32,threads=128,sleep=0,mask=7` | 27.01 / 44.41 | 22.53 / 44.85 | 2850 / 1995 / 2925 | 10251 / 6801 / 13801 | 187.7 | 4.19 |
| `blocks=32,threads=128,sleep=0,mask=3` | 16.90 / 77.22 | 12.50 / 80.81 | 2865 / 1995 / 2917 | 10251 / 6801 / 13801 | 217.8 | 2.70 |
| `blocks=8,threads=128,sleep=0,mask=3` | 14.86 / 88.96 | 11.35 / 89.07 | 2850 / 1995 / 2910 | 10251 / 6801 / 13801 | 233.4 | 2.62 |
| `blocks=16,threads=128,sleep=200,mask=3` | 14.81 / 89.84 | 11.27 / 89.87 | 2850 / 1995 / 2910 | 10251 / 6801 / 13801 | 234.7 | 2.61 |
| `blocks=16,threads=128,sleep=500,mask=3` | 14.80 / 90.07 | 11.28 / 89.79 | 2850 / 1995 / 2910 | 10251 / 6801 / 13801 | 235.6 | 2.62 |
| `blocks=2,threads=64,sleep=0,mask=3` | 14.30 / 92.67 | 10.91 / 92.78 | 2850 / 1980 / 2902 | 10251 / 6801 / 13801 | 239.5 | 2.58 |
| `blocks=4,threads=64,sleep=2000,mask=3` | 14.19 / 93.18 | 10.87 / 93.03 | 2850 / 1980 / 2902 | 10251 / 6801 / 13801 | 239.1 | 2.57 |
| `blocks=4,threads=64,sleep=5000,mask=3` | 14.23 / 92.89 | 10.86 / 93.17 | 2850 / 1980 / 2910 | 10251 / 6801 / 13801 | 236.3 | 2.54 |
| `blocks=1,threads=32,sleep=5000,mask=3` | **14.21 / 93.20** | **10.84 / 93.25** | 2850 / 1980 / 2910 | 10251 / 6801 / 13801 | 237.4 | **2.55** |

### Locked-P2 ablations and split comparisons

Once P2 clocks were locked (`blocks=16,threads=128,sleep=200,mask=3`, 8K→1,024
seed 145, `-c 120000` unless noted), we isolated each flag and compared
layer splits without clock noise:

| Configuration | Fresh 1K | Cached 1K | Acc % | Tail 256 tok/s | Min free MiB (0/1/2) |
|---|---:|---:|---:|---:|---|
| `13/9/18 102`, `-np 4`, no `-bs`, depth 2 | 15.18 / 87.09 | 11.48 / 87.15 | 56.7% | 89.2 | 896 / 1,455 / 1,235 |
| `13/9/18 102`, `-np 1 -ctkd/-ctvd q8_0`, no `-bs`, depth 2 | 15.07 / 87.12 | 11.56 / 87.14 | 56.9% | 88.3 | 1,022 / 1,557 / 1,519 |
| `13/9/18 102`, `-np 1 -ctkd/-ctvd q8_0 -bs --poll 0`, depth 2 | 14.76 / 90.23 | 11.28 / 89.62 | 56.9% | 91.3 | 1,022 / 1,557 / 1,519 |
| `13/9/18 102`, same, MTP off | 18.43 / 65.44 | 14.83 / 67.99 | — | 70.5 | 860 / 1,397 / 2,367 |
| `13/9/18 102`, same, depth 1 | 15.56 / 84.37 | 11.40 / 88.71 | 74.0% | 99.4 | 1,013 / 1,559 / 1,519 |
| `13/9/18 102`, same, depth 3 | 17.66 / 71.37 | 12.94 / 77.96 | 39.2% | 80.6 | 1,022 / 1,557 / 1,517 |
| `14/8/18 012`, `-np 1 -bs`, depth 2 | 15.58 / 85.00 | 11.20 / 90.69 | 57.5% | 93.2 | 482 / 2,223 / 1,519 |
| `14/7/19 012`, `-np 1 -bs`, depth 2 | 15.15 / 87.37 | 11.24 / 90.08 | 56.4% | 87.3 | 507 / 2,835 / 907 |
| `14/9/17 012`, `-np 1 -bs`, depth 2 | 14.92 / 89.66 | **10.75 / 94.28** | 62.8% | **102.4** | 496 / 1,609 / 2,131 |
| `13/9/18 102`, `-np 1 -bs`, `token_embd=CUDA2` | 15.78 / 88.38 | 11.45 / 88.50 | 56.9% | 90.0 | 926 / 1,565 / 1,115 |
| `13/9/18 102`, `-np 1 -bs`, `-c 196608` (192K) | 14.91 / 90.03 | 11.27 / 89.31 | 56.9% | 91.0 | 526 / 1,259 / 821 |

Key findings:
- **Exclude GPU 2 (`mask=3`, GPU 0 + GPU 1 only)**: GPU 2 (5060 Ti)
  executes the final 18 layers plus MTP draft steps back-to-back and
  already holds P1 (`2,910 MHz SM / 13,801 MHz mem`) naturally; enabling
  keepalive on GPU 2 (`mask=7`) interfered with back-to-back draft steps
  and halved speed to 44.85 tokens/s.
- **One warp (`blocks=1, threads=32, sleep=5000`) is optimal**: Fewer
  blocks exit instantaneously when `busy_flag = 1` with zero SM or L2
  contention, outperforming `blocks=32, threads=128, sleep=0` by +12–16
  tokens/s (`77.2 → 93.2 tokens/s`), holding full P2 clocks on the 4070
  SUPER (`2,850 / 10,251 MHz`) and 3060 Ti (`1,980 / 6,801 MHz`), and
  using **less energy per token** (`2.55 J/tok`) than stock control
  (`2.65 J/tok`). This setting is the default for `GGML_CUDA_KEEPALIVE=1`
  in the saved patch file.
- **Backend sampling (`-bs --poll 0`) isolated gain**: `-np 1 -ctkd q8_0
  -ctvd q8_0` alone freed +126 / +102 / +284 MiB VRAM with identical speed
  (`87.12` vs. `87.09 tokens/s`); adding `-bs --poll 0` added a clean
  **+3.1 tokens/s (+3.5%)** by keeping 248K-vocab sampling on CUDA2.
- **Splits at locked P2 clocks**: `14/9/17 012` reached 94.28 tokens/s
  cached (102.4 tokens/s tail) with higher text-specific acceptance (62.8%
  vs. 56.9%), but left only ~496–507 MiB free on GPU 0 (too tight for a
  4K HDR display). Moving one layer in the *other* direction (`12/10/18`,
  section 11) preserved full ~93.5 tokens/s throughput while raising GPU 0
  free VRAM to **1,501 MiB** at 192K context.

### Building and updating the patched image

Use [docs/patches/Dockerfile.cuda-keepalive](patches/Dockerfile.cuda-keepalive)
to build a local patched base image that swaps only `/app/libggml-cuda.so`
on top of the exact upstream `ghcr.io/ggml-org/llama.cpp:server-cuda13-*`
image (whose OCI label `org.opencontainers.image.revision` gives the exact
40-character upstream git commit SHA):

```sh
docker build -f docs/patches/Dockerfile.cuda-keepalive \
  --build-arg BASE_LLAMA_IMAGE=ghcr.io/ggml-org/llama.cpp:server-cuda13-v1.2.0 \
  --build-arg CUDA_DEVEL_IMAGE=nvidia/cuda:13.5.0-devel-ubuntu24.04 \
  --build-arg LLAMA_CPP_REV=7b923e60af99239b876f33c192b736623ab573cf \
  --build-arg CUDA_ARCHS="86;89;120" \
  -t llama-cpp-local:server-cuda13-v1.2.0-ka \
  docs/patches
```

Set `LLAMA_CPP_IMAGE=llama-cpp-local:server-cuda13-v1.2.0-ka` and
`GGML_CUDA_KEEPALIVE=1` in local `.env` (`compose.override.yaml` passes
`GGML_CUDA_KEEPALIVE` through with a safe default of `0`), then rebuild
and recreate `llama-monitor`. For repeatable autonomous upstream upgrades
(including semantic patch re-porting if `ggml-cuda.cu` changes upstream,
CLI verification, and rollback), follow
[.agents/skills/update-llama-server-keepalive/SKILL.md](../.agents/skills/update-llama-server-keepalive/SKILL.md).

## 10. Paired A/B and MTP depth validation on 13/9/18 (order 102)

17 December 2026. All runs below used the same `qwen4-v1.2.0-ka` binary,
`13/9/18` order `102`, `-c 120000 -np 1 -t 12 --poll 0 --load-mode dio
-ctk q8_0 -ctv q8_0 -bs` (plus `-ctkd q8_0 -ctvd q8_0` when MTP was on),
toggling only `GGML_CUDA_KEEPALIVE` (`0` vs. 1-warp `mask=3`) and MTP
depth. All 14 paired stock-vs-keepalive requests (9 short prompt-sweep
runs and 5 4,096-token runs) matched output text bit-for-bit by SHA-256.

### Prompt-size medians (256 output tokens, seeds 145–147, MTP depth 2)

| Input | Condition | Prompt tok/s | First token (s) | Decode tok/s | Total (s) |
|---:|---|---:|---:|---:|---:|
| 512 | Stock (`KA=0`) | 989.3 | 1.16 | 71.22 | 4.66 |
| 512 | Patched (`KA` 1-warp) | 1,185.3 | 1.11 | 89.84 | 3.87 |
| 8K | Stock (`KA=0`) | 1,895.9 | 4.40 | 71.55 | 7.73 |
| 8K | Patched (`KA` 1-warp) | 2,284.4 | 3.74 | 90.74 | 6.46 |
| 32K | Stock (`KA=0`) | 2,005.3 | 16.07 | 75.45 | 19.63 |
| 32K | Patched (`KA` 1-warp) | 2,292.6 | 14.31 | 88.25 | 17.23 |

Sum of medians dropped from **32.02 s** (stock) to **27.56 s** (patched).

### Paired 8K→4,096 fresh responses across seeds 145–147

| Condition | Seed 145 | Seed 146 | Seed 147 | Median total / decode | Median W / J/tok |
|---|---:|---:|---:|---:|---:|
| Stock (`KA=0`), depth 2 | 95.30 / 43.68 | 88.59 / 47.07 | 94.92 / 43.80 | 94.92 / 43.80 | 105.6 / 2.41 |
| Patched (`KA`), depth 2 | 46.00 / 93.72 | 46.88 / 91.67 | 49.18 / 87.32 | 46.88 / 91.67 | 231.3 / 2.55 |
| Patched (`KA`), depth 1 | 45.81 / 94.16 | 48.32 / 88.88 | 47.43 / 90.60 | 47.43 / 90.60 | 225.0 / 2.48 |
| Stock (`KA=0`), depth 1 | 88.96 / 46.85 | — | — | — | 103.5 / 2.21 |
| Stock (`KA=0`), MTP off | 124.40 / 32.93 | — | — | — | 100.2 / 3.04 |

### Full output-length and MTP depth sweep with keepalive (8K prompt, seed 145)

Each cell shows **total seconds / decode tokens per second** (EOS ignored
to reach the exact target length; alternating fresh and cached order as in
section 6).

| Output | First measured | MTP off (Fresh / Cached) | Depth 1 (Fresh / Cached) | Depth 2 (Fresh / Cached) |
|---:|---|---:|---:|---:|
| 256 | Fresh | 6.63 / 68.72 \| 3.63 / 71.29 | 6.30 / 90.26 \| 2.90 / 90.56 | 6.24 / 91.30 \| 2.89 / 91.67 |
| 512 | Cached | 10.15 / 69.71 \| 7.30 / 69.55 | 8.92 / 91.73 \| 5.62 / 90.94 | 8.73 / 95.55 \| 5.50 / 93.96 |
| 1,024 | Fresh | 17.29 / 69.64 \| 14.43 / 69.77 | 14.26 / 92.29 \| 10.98 / 92.20 | 14.21 / 93.12 \| 10.82 / 93.34 |
| 1,024 | Cached | 17.32 / 69.89 \| 14.42 / 69.68 | 14.32 / 91.98 \| 10.94 / 92.37 | 14.16 / 93.51 \| 10.84 / 93.14 |
| 2,048 | Cached | 31.72 / 69.42 \| 29.24 / 68.35 | 24.94 / 92.79 \| 22.32 / 90.11 | 25.45 / 90.73 \| 22.14 / 90.58 |
| 4,096 | Fresh | 61.25 / 68.30 \| 57.73 / 69.18 | 45.81 / 94.16 \| 41.47 / 96.41 | 46.00 / 93.72 \| 42.34 / 94.44 |

- **Order-reversal penalty eliminated**: Cached 1,024-token runs differed
  by at most 0.04 s between `Fresh→Cached` and `Cached→Fresh` across all
  three depths (down from an 8.07 s reversal in section 6).
- **Depth 2 vs. depth 1**: Depth 2 won every 256–1,024-token comparison
  and the 3-seed 4K fresh median (46.88 vs. 47.43 s), while depth 1 was
  nearly identical at 4K and ~3% more energy-efficient (2.48 vs. 2.55
  J/tok). MTP off stayed flat at ~69 tok/s with ~0.5 s faster fresh TTFT
  (3.01 vs. 3.51 s) but took ~15 s longer at 4,096 tokens.
- **Idle restoration**: Six seconds after generation ended (model still
  loaded), all three GPUs returned to low-power states (`P8 / P8 / P3`,
  `210 / 210 / 300 MHz` SM, `12.8 / 6.3 / 8.8 W` = 27.9 W total, 0%
  compute util on GPU 1 and GPU 2).

## 11. 192K context and 4K HDR monitor VRAM sizing (`13/9/18` vs. `12/10/18`)

17 December 2026. Both layouts used the patched keepalive stack
(`GGML_CUDA_KEEPALIVE=1` 1-warp on GPU 0 and GPU 1), `-np 1 -t 12 --poll 0
--load-mode dio -ctk q8_0 -ctv q8_0 -ctkd q8_0 -ctvd q8_0 -mg 2 -bs`, and
MTP depth 2.

Because the RTX 4070 SUPER (`CUDA0`) drives a 4K HDR high-refresh monitor
(~1.2–1.75 GiB baseline desktop VRAM, with transient spikes under HDR
compositing, browsers, and IDEs), we compared `13/9/18` (`--tensor-split
9,13,20`) against `12/10/18` (`--tensor-split 10,12,20`), which moves one
layer (~610 MiB) from display GPU 0 to headless GPU 1 (3060 Ti):

### 8K prompt comparison on `12/10/18` (seed 145, `llama-cpp-local:server-cuda13-v1.2.0-ka`)

| Layout & Context | Fresh 1K | Cached 1K | Fresh 4K | Watts | Idle 6s W | Min free MiB (0/1/2) |
|---|---:|---:|---:|---:|---:|---|
| `12/10/18 102`, 192K (`-c 196608`) | 14.83 / 91.34 | **10.75 / 93.53** | 47.85 / 89.69 | 228–233 | 25.2 | **1,504 / 647 / 821** |
| `12/10/18 102`, 160K (`-c 163840`) | 14.25 / 93.35 | 10.77 / 93.38 | 47.18 / 90.99 | 238–241 | 26.9 | **1,624 / 723 / 1,069** |

### 64K and 128K live-prompt checks at `-c 196608` (192K)

Prompts of 65,536 and 131,072 tokens were constructed from the frozen 32K
coding prompt body.

| Split | Request | Cached / New | Prompt tok/s | First token (s) | Decode tok/s | Total (s) | Min free MiB (0/1/2) |
|---|---|---:|---:|---:|---:|---:|---|
| `13/9/18` | 64K → 512 fresh | 0 / 65,496 | 2,156.3 | 29.67 | 81.18 | 35.80 | 760 / 1,259 / 821 |
| `13/9/18` | 128K → 512 fresh | 0 / 130,952 | 1,951.3 | 65.35 | 75.89 | 71.93 | 752 / 1,251 / 807 |
| `13/9/18` | 128K → 512 cached turn | 130,436 / 532 | 732.3 | **0.76** | 74.19 | 7.48 | 743 / 1,251 / 807 |
| `12/10/18` | 64K → 512 fresh | 0 / 65,536 | 2,061.5 | 30.88 | 80.95 | 37.01 | **1,513** / 647 / 821 |
| `12/10/18` | 128K → 512 fresh (run 1) | 0 / 131,072 | 1,931.4 | 65.85 | 73.22 | 72.63 | **1,501** / 639 / 807 |
| `12/10/18` | 128K → 512 fresh (run 2) | 0 / 131,072 | 1,928.7 | 65.98 | 76.10 | 72.50 | **1,505** / 639 / 807 |

`-c 262144` (256K) loaded on `13/9/18` but OOM'd on the 4070 SUPER during
warmup. **`12/10/18` at 192K (`-c 196608`)** is therefore the ideal daily
profile on this PC: it keeps **1,501 MiB** completely free on the 4K HDR
display GPU (more than `13/9/18` left even at 120K: 1,128 MiB) while
leaving 639 MiB and 807 MiB free on headless GPUs 1 and 2 and matching
full ~90–94 tokens/s throughput.

**Live rollout verification (`Qwen-4-35B-A3B-Q5-192K-Fast`)**: Deployed
into `llama-monitor-monitor-1` on `llama-cpp-local:server-cuda13-v1.2.0-ka`
with `GGML_CUDA_KEEPALIVE=1` (original `Qwen-4-35B-A3B-Q5` preserved).
Verified `doctor` healthy, 20 s cold load to ready, `12/10/18` layer
placement (`output_device = CUDA2`), keepalive enabled on GPU 0 and GPU 1,
`smoke` pass (`1.81 s`), built-in FizzBuzz inference test pass (**97.73
tokens/s** generation, 87.5% MTP acceptance), and full P8 idle return
(**14.51–14.79 W** total across all three GPUs, 0% util on GPU 1/2,
**1,501 MiB** free on GPU 0).

## 12. Summary of surprising findings

1. **One warp beat 32 blocks by +12–16 tokens/s and beat stock energy
   efficiency**: `blocks=1,threads=32,sleep=5000` reached 93.25 tokens/s
   (2.55 J/tok) vs. 77.22–80.81 tokens/s (2.70 J/tok) for
   `blocks=32,threads=128,sleep=0` and 39.57 tokens/s (2.65 J/tok) for
   stock control, because a single warp exits immediately on `busy_flag=1`
   with zero SM/L2 contention.
2. **Enabling keepalive on GPU 2 (`mask=7`) halved throughput**: Adding
   the 5060 Ti to the keepalive mask dropped decode from ~90 to 44.85
   tokens/s because GPU 2 runs the final 18 layers plus MTP draft steps
   back-to-back and already holds P1 naturally.
3. **Removing layers from the slowest GPU (3060 Ti) *slowed down* stock
   decode**: Under stock WDDM clocking, moving from 9 layers (`13/9/18`)
   down to 7–8 layers (`14/7/19`, `13/8/19`) lowered CUDA1's duty cycle
   enough to trigger P5 (`810 MHz` mem) sooner, cutting cached 1K decode
   from 44.5 to 29.1–31.2 tokens/s.
4. **Keepalive sped up prompt prefill too**: Locking P2 before prefill
   lifted median 8K prompt processing from 1,895.9 to 2,284.4 tokens/s
   (+20.5%) and 32K prompt processing from 2,005.3 to 2,292.6 tokens/s
   (cutting 32K TTFT by 1.76 s).
5. **DMA-only traffic could not fix the collapse**: `GGML_CUDA_GRAPH_DEBUG`
   showed both SM clocks (225–345 MHz) and memory clocks decayed during
   inter-split bubbles, explaining why Section 7's `cuMemsetD32Async`
   traffic gained only +3.4%.
6. **`--load-mode dio --lazy-mode off` doubled prefill (`5,303 pp2048`)
   but broke usability**: Preloading the 14.6 GiB PLE table eliminated
   storage latency during batch prefill, but pinned 14.6 GiB in `CUDA_Host`
   RAM, stretched startup past 3 minutes, and pushed the 23.5 GiB WSL 2 VM
   into 1.4 GiB of swap.
7. **Moving one layer *onto* the 3060 Ti (`12/10/18`) doubled 4K HDR
   display VRAM headroom at zero speed cost**: Once clocks are locked,
   `12/10/18` matched `13/9/18` throughput (~93.5 tokens/s cached 1K,
   ~81 tokens/s at 64K) while doubling GPU 0 free VRAM at 192K from 743 to
   1,501 MiB.

## 13. Downsides, risks, and operational caveats

- **Patch maintenance across upstream `llama.cpp` updates**: The keepalive
  patch modifies `ggml/src/ggml-cuda/ggml-cuda.cu`, which upstream may
  refactor in future releases. Mitigated by
  [.agents/skills/update-llama-server-keepalive/SKILL.md](../.agents/skills/update-llama-server-keepalive/SKILL.md),
  [docs/patches/Dockerfile.cuda-keepalive](patches/Dockerfile.cuda-keepalive),
  the tagged rollback image (`llama-monitor-monitor:rollback-pre-ka`), and
  the zero-rebuild kill switch (`GGML_CUDA_KEEPALIVE=0` in `.env`).
- **Local base image lifecycle (`docker compose pull` / pruning)**: `.env`
  points `LLAMA_CPP_IMAGE` at local tag
  `llama-cpp-local:server-cuda13-v1.2.0-ka`. Running `docker compose pull`
  will not update `llama-server`, and aggressive `docker image prune -a`
  could remove the local base tag (rebuilding takes ~9 min with cached
  CUDA devel layers). Also `-DGGML_CUDA_NCCL=OFF` is compiled into the
  custom `libggml-cuda.so` since `--split-mode tensor` was ruled out on
  this rig (override `--build-arg GGML_CUDA_NCCL=ON` if ever needed).
- **4K HDR monitor interaction and desktop VRAM spikes on GPU 0**:
  Keepalive runs 1 warp on the lowest-priority stream (`mask=3`) only
  during active generation (self-terminating after 40 ms idle). If any
  desktop/video micro-stutter is ever noticed while generating, set
  `GGML_CUDA_KEEPALIVE=mask=2` (3060 Ti only) or `0`. If heavy GPU desktop
  apps (games, video editors, large WebGPU tabs) compete with the 1,501
  MiB free margin on GPU 0, either lower `-c` to `163840`/`120000` or
  stop the model in `llama-monitor`.
- **Higher active power draw, heat, and fan noise during bursts**: Active
  three-GPU board power rises from ~105 W (throttled ~41 tokens/s) to
  ~230–240 W (full P2/P1 ~92 tokens/s). Energy *per token* is essentially
  identical or slightly lower (2.48–2.55 vs. 2.65 J/tok) and all GPUs
  return to ~15–28 W idle within seconds, but sustained generation produces
  more instantaneous heat and fan noise than the throttled baseline.
- **Single-slot serialization (`-np 1`)**: Concurrent requests queue
  behind the active slot rather than batching in parallel. For parallel
  agent sessions, increase `-np` (e.g. `-np 2` with `-c 120000`–`163840`).
- **Experimental backend sampling (`-bs`) and `q8_0` KV cache**: `-bs` is
  marked experimental in `llama.cpp`; it produced bit-exact SHA-256
  outputs across our Qwen4 coding runs, but remove `-bs` first if you hit
  unexpected sampler or grammar edge cases. Quantized `q8_0` KV cache
  (main and draft) has minimal quality impact vs. `f16` and is required to
  fit 120K–192K context cleanly on 36 GB total VRAM.

## 14. Qwen4 Dynamic 3.5 Q6_K on the same three cards

29 December 2026. The [Unsloth Q6_K release](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/commit/5aea7075fef1a6dfdd317e8e70de2fa608038e57)
changed the first `UD-Q6_K` shard. The Q5 variants and `UD-Q6_K_XL`
kept their previous file hashes. We verified both Q6_K shards against
[revision b068eecc](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/tree/b068eeccbecff93347583944ec4d42bca763b8ce/UD-Q6_K)
and reused the matching F16 projector on CPU.

### Where the extra memory goes

The 50.95 GB download includes the complete Q8_0 Engram table in shard 2.
Put both identically prefixed shards together on the native WSL filesystem
and select shard 1 in the launcher. Check for `lazy read enabled` in the
startup log. The launcher needs no separate Engram flag. Keep direct I/O
and automatic lazy reads. Loading this table eagerly would consume most
of this machine's WSL memory budget.

| Allocation in MiB | Q5_K_XL | Q6_K before moving experts | Change |
|---|---:|---:|---:|
| CUDA0 model | 7,308.61 | 7,716.61 | +408 |
| CUDA1 model | 6,132.73 | 6,132.73 | 0 |
| CUDA2 model, including MTP and output | 12,699.33 | 13,577.22 | +877.89 |
| CUDA host | 397.85 | 397.85 | 0 |
| CPU mapped Engram | 14,648.77 | 20,752.42 | +6,103.65 |

The two models share the same 40 main blocks and one MTP block. Routed
gate and up tensors in blocks 16–31 move from Q5_K to Q6_K (+68 MiB per
block). The MTP block also grows by about 198 MiB. In execution order
CUDA1 runs blocks 0–9, CUDA0 runs 10–21 and CUDA2 runs 22–39 plus MTP
and output. This explains why the increase falls on the two larger cards.
The CUDA keepalive patch wraps graph execution independently of tensor
precision. Both models used the same patched CUDA 13 v1.2.0 build
(`b13368-7b923e60a`) with keepalive enabled on GPUs 0 and 1.

### Measurement controls

We used one isolated monitor on the same image and read-only WSL mount,
with one model at a time. We warmed up with 64 tokens and streamed
the original frozen 8,192-token coding prompt. Fixed lengths ignore EOS
to isolate throughput. Separate chat requests let the model stop normally
and tested the resulting code in an offline container. We measured free
VRAM every 250 ms and checked idle power after 6.5 seconds.

The initial live Q5 run during downloads took 76.95 seconds for 4,096
tokens. A later Q5 pilot reported a CUDA launch error on device 2 during
64K prefill. Host paging was high during this period. The cause remains
unconfirmed. Q5 recovered after a managed stop and relaunch. We excluded
the overlapping pilots and ran the comparison after both checksums
completed. The isolated Q5 median was 47.40 seconds.

### Placement, context and batch screen

These are individual 8K → 1,024 trials with seed 145, followed by a
repeat on the same slot. Free memory is the minimum across both requests,
in physical GPU order. The default physical split was 12/10/18, MTP
depth 2 and Q8 caches. The 11/11/18 split moves main block 10 from
the display card to CUDA1. In the table, "down", "gate" and "up" refer
to routed expert tensors only. The output and MTP remain on CUDA2.

| Context | Batch / microbatch | Change | Fresh s | Cached tok/s | Free MiB 0/1/2 |
|---|---:|---|---:|---:|---|
| 128K | 2048 / 256 | Original split | 15.68 | 98.93 | 930 / 1029 / 674 |
| 128K | 2048 / 512 | Block 22 down to CUDA1 | 15.34 | 88.97 | 823 / 679 / 740 |
| 160K | 2048 / 256 | Block 22 down to CUDA1 | 15.50 | 95.76 | 758 / 665 / 564 |
| 160K | 2048 / 128 | Block 22 down to CUDA1 | 18.47 | 86.65 | 805 / 695 / 596 |
| 160K | 512 / 256 | Block 22 down to CUDA1 | 16.01 | 94.42 | 783 / 665 / 612 |
| 192K | 2048 / 128 | Block 22 routed experts on CPU | 51.10 | 89.02 | 612 / 753 / 694 |
| 192K | 512 / 256 | Block 22 down to CUDA1, block 23 down to CUDA0 | 16.20 | 93.63 | 628 / 509 / 500 |
| 128K | 512 / 256 | 11/11/18, block 10 up to CUDA2 | 16.67 | 91.56 | 1773 / 593 / 546 |
| 128K | 512 / 256 | Same, MTP depth 1 | 17.34 | 88.03 | 1649 / 593 / 546 |
| 128K | 512 / 256 | Same, MTP off | 18.78 | 71.35 | 1662 / 587 / 1712 |
| 144K | 512 / 256 | 12/10/18, block 10 down and up to CUDA1 | 16.09 | 95.80 | 1324 / 565 / 558 |
| 144K | 512 / 256 | 11/11/18, block 10 up to CUDA2, Q4_0 draft cache | 16.87 | 90.48 | 1806 / 517 / 472 |

At 160K with the original split and a 256-token microbatch, the server
reached readiness but ran out of CUDA memory on the first smoke request.
At 192K with a 128-token microbatch, moving both gate and up tensors
of block 22 to CUDA1 failed during CUDA warmup. Moving the entire
routed expert set of that block to the CPU worked but took 39.64 s to
first token. The all-GPU 192K profile left too little space on the
4070 SUPER for multiple displays and accelerated desktop applications.
Variations in desktop usage affect the measured margins. No triple-monitor
load was simulated.

### Paired coding and long-context results

The first table shows medians over seeds 145–147 for 8K → 4,096 fresh
responses. Acceptance pools all draft tokens. Watts sum per-card median
board power during decode. All three configurations used the CPU F16
projector. These comparisons include the cache, batch and placement
changes needed to fit each configuration.

| Profile | Total s | First token s | Prompt tok/s | Decode tok/s | MTP accepted | Watts | Min free MiB 0/1/2 |
|---|---:|---:|---:|---:|---:|---:|---|
| Q5 192K | 47.40 | 3.59 | 2,217 | 90.50 | 56.4% | 235 | 374 / 653 / 832 |
| Q6 192K | 49.11 | 5.57 | 1,428 | 91.21 | 64.3% | 232 | 616 / 503 / 496 |
| Q6 144K | 49.30 | 5.75 | 1,382 | 91.22 | 61.0% | 236 | 1505 / 511 / 468 |

Long prompts repeat the middle of the frozen 32K source excerpt. Each
row is one fresh request and one follow-up, with 512 generated tokens
each. The follow-up appends the previous response and 64 more tokens.
The server reused 66,047 tokens at 64K and 127,487 at 124K. An earlier
pilot that *replaced* 532 trailing input tokens got zero reuse, so verify
`cache_n` before interpreting a cached timing. This test measures speed
and memory under load. It does not measure retrieval accuracy.

| Profile | Input | Fresh first token s | Fresh decode tok/s | Follow-up first token s | Follow-up total s |
|---|---:|---:|---:|---:|---:|
| Q5 192K | 64K | 30.55 | 79.40 | 0.37 | 5.88 |
| Q6 192K | 64K | 47.21 | 79.25 | 0.43 | 6.70 |
| Q6 144K | 64K | 47.95 | 81.50 | 0.43 | 6.08 |
| Q5 192K | 124K | 63.47 | 68.22 | 0.42 | 7.06 |
| Q6 192K | 124K | 97.38 | 80.05 | 0.41 | 7.18 |
| Q6 144K | 124K | 99.53 | 79.34 | 0.40 | 6.14 |
| Q6 144K | 140K | 116.91 | 73.75 | 0.43 | 6.35 |

At 140K the follow-up reused 143,871 tokens. The minima across this
pair were 1,710 / 507 / 462 MiB free. WSL recorded no swap writes
during the pair. Idle board power fell to 22.4 W total after 6.5 s.
The headless cards have limited room for additional GPU workloads.

The separate coding task asked for a Python priority scheduler with
simultaneous arrivals, worker tie-breaking and zero-duration jobs. We
used low reasoning, temperature 1, top-p 0.95, top-k 20, min-p 0 and an
8,192-token output limit. A preliminary high-reasoning Q5 attempt used
all 6,144 tokens on reasoning and was excluded. We checked each solution
against 108 cases, including 100 randomized workloads and a 100,000-job
sparse-time test. Times below include generation through natural stop
and exclude the test runner.

| Profile | Seed 145 | Seed 146 | Seed 147 | Median reasoning tokens |
|---|---:|---:|---:|---:|
| Q5 192K | 39.58 s pass | 38.67 s pass | 31.89 s pass | 2,939 |
| Q6 192K | 32.57 s fail | 72.67 s pass | 32.50 s fail | 2,381 |
| Q6 144K | 37.43 s pass | 42.75 s pass | 25.52 s fail | 2,832 |

The Q6 failures mishandled zero-duration jobs. Faster wrong answers
do not count as improvements. This one exercise and three seeds are
insufficient to rank general coding ability or isolate the effect of
Dynamic 3.5 calibration. The two Q6 finalists both passed a separate
vision color test, a required structured tool call and a request via the
legacy alias.

### Live rollout

The 144K profile was within 0.4% of the 192K Q6 median wall time for
4,096 tokens. It was the largest tested all-GPU configuration that also
kept roughly 1.5 GiB free on the display card through sustained testing.
The live monitor loaded it in 20.5 s, passed smoke, vision, tool and
legacy-name checks, and returned 90.26 / 91.68 tok/s on fresh / cached
8K → 1,024 requests. The minimum free VRAM was 1,712 / 511 / 468 MiB.
Idle power dropped to 21.8 W total. Both Q5 profiles remain saved.
To roll back, launch `Qwen-4-35B-A3B-Q5-192K-Fast` and select it as
default. The autostart setting remains off.

## 15. Q5_K_XL with the Q8 Engram

29 December 2026. We ran the live Q6 default first, then used a separate
monitor with the same patched image, one model at a time. The Q5 runs
used the exact same first shard. To change tables we mounted the Q6
second shard read-only under a matching Q5 split filename in the test
container. Both GGUF headers already identify the second file as part
2 of 2. The original files and saved profiles stayed intact.

All three matched profiles used the original 144K Fast settings, including
11/11/18 placement, the block 10 override, 512/256 batch sizes,
Q8 main and Q4 draft caches, MTP depth 2 and keepalive. Comparing the
two Q5 runs isolates the table change as closely as possible on a live
desktop. The Q6 and mixed Q5 runs share the same Q8 table. We confirmed
lazy reads at 20,752 MiB for Q8_0 and 14,648 MiB for Q5_1. The Q5
model buffers remained 6,698.53 / 6,566.81 / 12,875.33 MiB on physical
GPUs 0/1/2 with either table.

### Workloads and scoring

- For speed we used tokenized source from this repository, after a
  96-token warm-up. Each fresh 8K prompt generated 1,024 tokens, then
  a follow-up appended the response and 64 input tokens and generated
  512 more. We used seeds 213–215 and report medians. The single 64K
  pair used seed 216 and 512 output tokens each. Fixed-length runs
  ignored EOS. Prompt time and throughput come from server timings.
  Elapsed time is measured at the client.
- For quality we used fresh chat requests with low reasoning,
  temperature 1, top-p 0.95, top-k 20 and min-p 0. Each coding problem
  had three attempts (seeds 313–315), each capped at 4,096 tokens
  including reasoning. We stripped Markdown fences and ran generated
  code in a resource-limited, read-only Python 3.12 container with
  networking disabled and no host mounts.
- The Python cache problem combined TTL expiry, LRU eviction and
  replacement. The route problem combined a half-price edge with
  tie-breaking by hop count and lexicographic path. Each had 120
  randomized cases and one stress case. The SQLite query had to group
  events into sessions and preserve purchase ordering across 100
  randomized databases.
- Two 34K-token requests (seeds 313–314, 2,048 output tokens) each
  asked for the newest successful build and artifact for six targets
  in 1,350 out-of-order deployment records. We graded parsed JSON
  against the original data, including failed builds and older matches.
  A full pass requires all six pairs and no extra keys.

### Speed at the same context and batch sizes

| Weights + Engram | 8K prompt tok/s | 8K fresh s | 8K follow-up s | 64K prompt s | 64K fresh s | 64K follow-up s |
|---|---:|---:|---:|---:|---:|---:|
| Q6_K + Q8_0 | 1,367 | 17.41 | 5.16 | 53.76 | 56.18 | 5.04 |
| Q5_K_XL + Q8_0 | 1,389 | 17.41 | 4.70 | 48.93 | 52.47 | 5.23 |
| Q5_K_XL + Q5_1 | 1,386 | 15.84 | 4.89 | 50.51 | 53.14 | 5.93 |

Fresh requests reported zero prefix reuse. Each follow-up reused
9,215 tokens at 8K or 66,047 at 64K and processed 65 tokens. The
follow-ups include the model's own previous output, which can differ
between runs. The two Q5 tables gave virtually the same median 8K
prompt throughput. Simply replacing Q6 weights with Q5 at 512/256
did not recover the original Q5 profile's 2,217 tok/s.

### Quality and time spent generating code

We count a coding answer as correct only if it passes every case.
The record column counts individual build/artifact pairs. The overall
score counts each extraction request once. Coding time includes all
nine requests, even unsuccessful ones, and excludes the test runner.
Decode rate divides total generated tokens by total server decode time.

| Weights + Engram | Cache | SQL | Route | Records | Overall | Coding s | Code decode tok/s |
|---|---:|---:|---:|---:|---:|---:|---:|
| Q6_K + Q8_0 | 3/3 | 3/3 | 0/3 | 11/12 | 7/11 | 299.56 | 86.33 |
| Q5_K_XL + Q8_0 | 1/3 | 1/3 | 1/3 | 12/12 | 5/11 | 307.80 | 79.96 |
| Q5_K_XL + Q5_1 | 2/3 | 3/3 | 0/3 | 10/12 | 6/11 | 285.71 | 83.66 |

Q6 and original Q5 both ran out of tokens on all three route attempts.
Original Q5 also stopped once with an empty final answer on the cache
task. Mixed Q5 exhausted the budget twice on the cache and once on the
route. Two of its SQL queries referenced unavailable columns. Its second
completed route solution passed 87/121 checks and missed the case where
source and destination coincide. The retrieval errors on Q6 and original
Q5 were older successful builds.

Q6 delivered the most correct coding answers at this output limit.
The mixed model was the only one to solve a route attempt or retrieve
every record. We found no consistent advantage from increasing Q5's
Engram precision. Three problems with repeated seeds and two extraction
prompts are a small sample. The 4,096-token limit rewards concise
reasoning, and the results cannot establish a general quality ranking.

### Display margin and larger batches

At 144K, minimum free VRAM on the 4070 SUPER was 755 MiB with Q6,
1,128 MiB with mixed Q5 and 581 MiB with original Q5. The two Q5
profiles used identical GPU allocations. Desktop activity varied,
so these minima are observations across sequential tests. We did
not simulate a three-monitor load.

We also ran the speed tests alone with mixed Q5 at 160K and a
2,048/512 batch and microbatch. With block 21's routed experts on
CUDA2, the 3060 Ti failed to allocate a 528 MiB compute buffer.
Leaving block 21's down projection on CUDA0 and moving block 10's
down projection from CUDA1 to CUDA2 freed 210 MiB on the 3060 Ti.
The working override for the 11/11/18 split was

```sh
--override-tensor '^blk[.]40[.]ffn_(gate|up|gate_up|down).*=CUDA2,^blk[.]10[.]ffn_(up|down)_exps[.]weight=CUDA2,^blk[.]21[.]ffn_(up|gate)_exps[.]weight=CUDA2'
```

This profile reached 1,770 prompt tok/s at 8K, with 16.19 s fresh
and 4.77 s cached. At 64K it took 48.20 s to process the prompt,
53.33 s overall and 7.98 s on the follow-up. Minimum free VRAM was
1,316 / 502 / 439 MiB. This tests a 160K allocation with inputs up
to 64K. Quality at that placement and performance near the context
limit remain untested. We kept Q6 at 144K as the saved default.

## 16. Redistributing Q6 experts for the display

29 December 2026. We held the Q6_K weights, lazy Q8_0 Engram, patched
CUDA 13 v1.2.0 image, 144K context, physical split 11/11/18, MTP depth
2 and Q4_0 draft cache constant. We used the same real GPUs and the
section 15 speed test in an isolated monitor. The first live 8K prefill
after idle took 22.95 s. We repeated the control in isolation and used
that result for the placement comparison.

### Placement and batch screen

Each row uses seed 214, 8K input, 1,024 generated tokens and a cached
512-token follow-up. GPU numbers are physical IDs. All rows keep the
block 10 up projection on CUDA2. Only the CPU trial moves the MTP
feed-forward tensors to host memory. A single result can be affected by
desktop traffic and by the generated text's speculative acceptance rate.

| Main K/V | Batch / microbatch | Extra expert moves | Prompt tok/s | Fresh s | Cached s | Min free MiB 0/1/2 |
|---|---:|---|---:|---:|---:|---|
| Q8/Q8 | 512/256 | Control | 1,298 | 17.18 | 5.07 | 828 / 518 / 473 |
| Q8/Q8 | 512/256 | MTP on CPU, block 21 routed experts to GPU 2 | 249 | 45.05 | 6.66 | 1,458 / 500 / 661 |
| Q8/Q8 | 1152/288 | None | 1,486 | 15.71 | 6.18 | 867 / 510 / 449 |
| Q8/Q8 | 1536/384 | None | 1,643 | 14.06 | 5.44 | 881 / 486 / 407 |
| Q8/Q4 | 1024/256 | Block 11 up to GPU 2 | 1,372 | 16.78 | 6.93 | 1,112 / 590 / 459 |
| Q5/Q5 | 1024/256 | Block 21 down to GPU 2 | 1,238 | 17.04 | 4.67 | 1,240 / 654 / 583 |
| Q5/Q5 | 1536/384 | None | 1,612 | 13.28 | 4.61 | 1,000 / 622 / 745 |
| Q4/Q4 | 1024/256 | Block 11 gate to GPU 1, block 21 down to GPU 2 | 1,162 | 16.00 | 4.81 | 1,531 / 522 / 695 |
| Q5/Q5 | 1536/384 | Block 11 gate to GPU 1, block 21 down to GPU 2 | 1,541 | 14.02 | 4.85 | 1,469 / 446 / 533 |

All cache types above use the `_0` variant. The Q8/Q8 configuration
with 512/128 batches, block 11 gate to GPU 1 and block 21 up to GPU 2
reached readiness but exited with code -6 during smoke. Diagnostics
did not establish the cause. We excluded that configuration.

### Memory accounting

The two additional moves reduce GPU 0 model buffers from 7,106.53 to
6,720.53 MiB. GPU 1 takes the 176 MiB gate tensor and GPU 2 takes the
210 MiB down tensor. Switching both main caches to Q5_0 drops the total
KV and indexer buffers from 1,912.5 to 1,237.5 MiB across all cards.
On GPU 0 this saves another 202.5 MiB, while the larger microbatch
costs about 29 MiB more compute space. That leaves about 560 MiB more
for the desktop at the same background load. The headless cards have
little capacity for other GPU workloads.

### Validation at 144K

The historical `144K-Display` profile used both expert moves, 1,536/384 batches
and Q5_0 for the main keys and values. The model weights are still
Q6_K, the Engram is Q8_0 and the draft cache is Q4_0. The table
compares the matched section 15 Q6 tests with the same seeds and inputs.
The 8K rows are medians of three runs. Longer prompts had one run each.

| Profile | Input | Prompt tok/s | Fresh s | Cached s | Reused tokens |
|---|---:|---:|---:|---:|---:|
| Fast | 8K | 1,367 | 17.41 | 5.16 | 9,215 |
| Display | 8K | 1,507 | 14.14 | 4.76 | 9,215 |
| Fast | 64K | 1,219 | 56.18 | 5.04 | 66,047 |
| Display | 64K | 1,389 | 50.33 | 6.05 | 66,047 |
| Display | 132K | 1,295 | 105.37 | 7.39 | 135,679 |

At 132K the follow-up processed 65 tokens and generated 512 at
69.59 tok/s. At least 1,461 MiB remained free on GPU 0 during that
pair. This measures capacity and throughput. Retrieval accuracy was
checked separately at 34K. The 64K follow-up took about a second
longer on Display. Fresh requests were faster on Display,
but the generated output and draft acceptance vary across profiles.

We repeated the section 15 quality tests. Display ran both extraction
requests and seed 313 in isolation, then seeds 314 and 315 in the
installed monitor after checking vision, tool calling and the Q5 alias.

| Profile | Cache | SQL | Route | Records | Overall | Coding s | Code decode tok/s |
|---|---:|---:|---:|---:|---:|---:|---:|
| Fast | 3/3 | 3/3 | 0/3 | 11/12 | 7/11 | 299.56 | 86.33 |
| Display | 1/3 | 3/3 | 0/3 | 12/12 | 6/11 | 305.15 | 83.00 |

Display exhausted the limit on all three route attempts and one cache
attempt. Another cache solution lost LRU ordering and passed 83 of 121
checks. Changing cache precision, placement and batch sizes together
prevents attributing those differences to any one change.

We selected Display for its extra VRAM on the display GPU and faster
fresh prompts. Minimum observed free VRAM across the Display suite was
923 / 434 / 523 MiB, sampled every 250 ms. The live default was verified
with both aliases and the existing autostart preference stayed off.

## 17. Q8 KV at 144K to 192K

29 December 2026. We replaced the lower-precision Q6 settings, including
the draft KV cache. The 144K Fast profile still uses MTP depth 2 with
Q8_0 on both the main and draft paths. The 144K Display profile now
disables MTP and moves all three block 21 routed projections to CUDA2.
Disabling MTP releases the draft weights and cache. This makes room
for extra KV and an additional main block on CUDA2 at larger contexts.
All trials used the original Q6_K shards and the same keepalive patch.

### Fit and throughput

One paired seed (214) from section 15 per row, with 8,192 freshly
evaluated input tokens, 1,024 generated tokens and a cached 512-token
follow-up. GPU minima in MiB are in physical order, starting with
the display card. The measurements include desktop activity at the
time of each request. We did not simulate a triple-monitor load.

| Context | Speculation | Batch / microbatch | Prompt tok/s | Fresh s | Cached s | Min free MiB 0/1/2 |
|---|---|---|---:|---:|---:|---|
| 144K | draft-mtp | 1024/256 | 1,384 | 16.76 | 5.10 | 1,074 / 518 / 543 |
| 144K | none | 1024/256 | 1,410 | 20.19 | 7.51 | 1,521 / 512 / 939 |
| 160K | draft-mtp | 1024/256 | 1,379 | 17.31 | 5.17 | 780 / 442 / 597 |
| 160K | none | 1536/384 | 1,730 | 19.07 | 7.48 | 1,185 / 402 / 977 |
| 164K | none | 1536/384 | 1,950 | 17.75 | 7.19 | 1,772 / 558 / 505 |
| 164K | ngram-simple | 1536/384 | 1,948 | 10.61 | 1.86 | 1,793 / 558 / 501 |
| 176K | none | 1152/288 | 1,820 | 18.11 | 7.28 | 1,736 / 526 / 425 |
| 192K | none | 1024/256 | 1,642 | 18.70 | 7.33 | 1,470 / 456 / 469 |
| 192K | ngram-simple | 1024/256 | 1,574 | 14.35 | 6.77 | 1,456 / 456 / 469 |

The initial 192K placement kept 11 main blocks on each smaller GPU
and failed to allocate a 452 MiB compute buffer on the 3060 Ti.
Moving block 21 from the 4070 SUPER to the 5060 Ti and reassigning
the two block 10 tensors at the top of this document resolved it.
The successful 192K loader reported 2,040 MiB for main KV and
510 MiB for the indexer. The 164K buffers were 1,742.5 and 435.62 MiB.

### Fresh code and near-capacity retrieval

The fixed-length workload repeats source and ignores EOS. With n-gram
speculation, the 164K follow-up accepted 490 of 490 proposals and
reached 324 tok/s. That rate is unrepresentative of fresh code. We
also used the two section 15 tasks below with seed 313 and a 4,096-token
cap. Each cell gives checks passed and generation throughput.

| Profile | SQLite sessions | Python TTL/LRU cache |
|---|---:|---:|
| 164K without speculation | 100/100 at 71.0 tok/s | Hit limit at 70.5 tok/s |
| 164K n-gram | 100/100 at 61.7 tok/s | 121/121 at 64.8 tok/s |
| 192K n-gram | 100/100 at 62.6 tok/s | Hit limit at 66.3 tok/s |

We used the same six target pairs in two synthetic deployment logs
with older successes and higher-numbered failures. Each request used
seed 313, low reasoning, up to 3,072 output tokens and no prefix reuse.
Both n-gram profiles returned all six correct build and artifact pairs.

| Context | Records | Input tokens | Prompt s | Decode tok/s | Total s | Min free MiB 0/1/2 |
|---|---:|---:|---:|---:|---:|---:|
| 164K | 6,400 | 160,193 | 85.09 | 38.45 | 152.76 | 1,785 / 548 / 493 |
| 192K | 7,500 | 187,668 | 124.67 | 38.00 | 159.97 | 1,473 / 450 / 463 |

These are single runs with different input and completion lengths.
They demonstrate usable capacity on this workload. The sample is
too small to rank general answer quality. We selected 164K for daily
use and kept the 192K option. The installed 164K profile passed the
smoke, vision, structured tool call and legacy alias checks. Autostart
remains off.

## 18. 144K Q8 with MTP and display headroom

29 December 2026. We revisited MTP depth 2 with 147,456 tokens,
Q8_0 on all four cache flags, and the same Q6_K weights, lazy Q8
Engram, CPU projector and patched CUDA 13 image as section 17.
The loader confirmed 1,530 MiB main KV and 153 MiB draft KV, plus
382.5 MiB and 38.25 MiB for the two indexers.

### Expert placement

Physical GPU order is 4070 SUPER / 3060 Ti / 5060 Ti. We used the
section 17 fixed-length prompt and follow-up with seed 214. The GPU
column gives minimum free MiB across both requests. The earlier Fast
profile moved the block 10 up projection to the display card.

| Physical split and routed tensors | Batch / microbatch | Prompt tok/s | Fresh decode tok/s | Cached decode tok/s | Free MiB 0/1/2 |
|---|---|---:|---:|---:|---|
| Prior 144K Fast | 1024/256 | 1,384 | 86.3 | 101.4 | 1,074 / 518 / 543 |
| 11/11/18, no routed overrides | 512/128 | 1,043 | 97.2 | 113.9 | 1,301 / 370 / 595 |
| 11/11/18, move block 21 down | 512/128 | 978 | 95.2 | 115.7 | 1,511 / 370 / 385 |
| 11/11/18, move block 21 down | 512/192 | 1,126 | 104.5 | 115.6 | 1,497 / 354 / 367 |
| 12/10/18, move blocks 10 and 21 experts | 512/192 | 1,113 | 114.1 | 110.9 | 1,445 / 404 / 367 |

Moving the block 21 down projection to the 5060 Ti freed 210 MiB on
the display card. With 11/11/18 and a 512/256 batch, the first smoke
request failed with CUDA out of memory on the 3060 Ti. Three other
11/11/18 attempts at batch 1,024 exited with signal 6 on first
inference. These used the block 21 up projection at microbatch 192
or the down projection at 160 and 256. Their logs did not establish
the cause.

In the last row we moved block 10 from the 3060 Ti to the 4070 SUPER
but kept its three routed projections on the 3060 Ti. This freed
48 MiB on the 3060 Ti. The block 21 down projection stayed on the
5060 Ti. The model buffers measured 6,944.61 / 6,694.73 /
13,787.22 MiB. The MTP block stayed on the 5060 Ti. See the
[144K launch command](#144k-mtp-default) for the exact overrides.

### Coding results

At seeds 214 and 215, the 12/10/18 layout accepted 1,361 of 1,369
draft tokens during fixed-length fresh generation. The repetitive
output inflates the rates. We used this layout to repeat the three
section 15 coding tasks with seeds 313–315, the same offline grader
and a 4,096-token limit including reasoning. Throughput divides total
generated tokens by server decode time across all attempts. Elapsed
time sums client timings. A pass requires all cases to succeed.

| Task | Passed | Hit limit | Decode tok/s | Elapsed s |
|---|---:|---:|---:|---:|
| SQLite sessions | 3/3 | 0 | 100.0 | 40.0 |
| Python TTL/LRU | 2/3 | 1 | 82.7 | 100.9 |
| Python routing | 0/3 | 3 | 78.6 | 148.8 |
| All coding attempts | 5/9 | 4 | 82.9 | 289.6 |

On the two exercises shared with section 17 at seed 313, 144K MTP
passed 100/100 SQL databases at 100.8 tok/s and 121/121 cache cases
at 85.9 tok/s. Together they took 35.3 seconds at 93.4 tok/s versus
51.4 seconds at 63.5 tok/s for 164K n-gram. The outputs differed
in length. The 11/11/18 layout at 512/192 passed SQL at 104.2 tok/s
but generated a cache implementation with an unbound local variable
at 93.8 tok/s. This small sample cannot establish a quality ranking.

The five completed solutions averaged 91.9 tok/s. All four misses
exhausted the budget before returning usable answers. In a separate
check after a second launch, we allowed 8,192 output tokens on the
seed 313 routing prompt. It generated 8,192 tokens at
80.5 tok/s and reached the larger cap. This retry is excluded
from the table.

### Long input and desktop use

At 5,600 deployment records with the same six targets as section 17,
the 144K profile processed 140,166 tokens in 133.47 seconds
(1,050 tok/s), generated 1,483 tokens at 93.9 tok/s and returned
five correct pairs. It selected an older successful build for one
target. The 164K run obtained six of six at 160,193 tokens with
1,883 tok/s prompt processing. The different lengths and single
trials limit this comparison.

The 144K layout left 1,445 MiB free on the 4070 SUPER in both 8K
pairs. During the nine coding requests this dipped to 548 MiB on the
third cache run. The other two GPUs stayed at or above 400 and
363 MiB during coding. The long-input minima were 959 / 398 / 359
MiB. These samples include changing desktop activity. We did not
simulate a triple-monitor workload.

### Deployment check

We initially restored 164K after benchmarking. The operator then
selected 144K MTP as the default. On 29 December 2026 we deployed the
[history parser fix](https://github.com/ridaken/llama-monitor/pull/48)
on the installed image. Both `llama-server` and `libggml-cuda.so`
retained their pre-deployment SHA-256 hashes. The loader reported
keepalive on GPUs 0 and 1, lazy Engram reads, 147,456 cache cells,
Q8_0 keys and values for both caches, and active `draft-mtp`.

Generating the word `Error` produced one completed history row. A
separate seed 313 SQL speed check generated 512 tokens at 97.7 tok/s
with 306 of 409 MTP proposals accepted. This short run stopped at
the output cap and did not assess SQL correctness. Use the graded
results above for comparisons.

## Maintaining this record

After each Qwen4 test, append its date, build, workload, controlled
changes, measured results and limitations here. Update the recommendation
and exact flags at the top if the evidence changes them. Record failed
or unsupported controls and whether the saved profile changed. Keep raw
requests, launcher files and host-specific logs local. The initial evidence
is in the ignored `test-results/qwen4-*` directories named `phase1`,
`mtp`, `placement`, `splits` and `sustained`. The CUDA workload results
are in `test-results/qwen4-clocks/traffic`. The screening, keepalive
tuning, long-context, 4K-HDR `12/10/18`, and paired validation results are
in `test-results/qwen4-opt`. The Dynamic 3.5 measurements and launcher
details were recorded under `test-results/q6-d35`. Sections 15–18
used the ignored `test-results/paired` directory.
