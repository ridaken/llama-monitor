# Qwen4 performance on three NVIDIA GPUs

Updated 17 December 2026. This is the running record for Qwen4-35B-A3B
UD-Q5_K_XL on the hardware below. It documents the tuned profile saved and
running live as `Qwen-4-35B-A3B-Q5-192K-Fast` (the original automatic profile
`Qwen-4-35B-A3B-Q5` remains saved untouched as a fallback).

## Current recommendation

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
in `test-results/qwen4-opt`.
