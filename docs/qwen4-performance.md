# Qwen4 performance on three NVIDIA GPUs

Updated 17 December 2026. This is the running record for Qwen4-35B-A3B
UD-Q5_K_XL on the hardware below. It describes a recommended profile.
It does not change the monitor defaults or the saved automatic profile.

## Current recommendation

Use **13/9/18 with the 3060 Ti first, MTP depth 2, single-slot backend
sampling (`-np 1 -ctkd q8_0 -ctvd q8_0 -bs --poll 0`), prompt reuse, and
the `ggml-cuda` pipeline keepalive patch (`GGML_CUDA_KEEPALIVE=1`)** for
agentic coding workloads. On the three-seed 8K→4,096 fresh benchmark,
this cuts median wall time from **94.92 to 46.88 seconds** (**43.80 to
91.67 tokens/s**, 2.09× decode; cached 4,096 drops from **100.70 to
42.34 seconds**, **94.44 tokens/s**), eliminates the order-reversal
clock collapse completely, and returns all GPUs to idle power (~28 W
total, 0% compute util) within seconds after generation ends.

For **192K agentic coding context** (`-c 196608`), the same single-slot
layout fits cleanly with **743 / 1,251 / 807 MiB** minimum free VRAM
under a live 128K-token prompt (**75.89 tokens/s** fresh, **74.19
tokens/s** and **0.76 s** first token on a cached 128K follow-up turn).
Keep `-c 120000` (1,128 / 1,551 / 1,517 MiB free) if you want extra
headroom for desktop apps on the 4070 SUPER, or use `-np 4` if you need
multiple simultaneous client slots.

| Physical ID | Card | VRAM | PCIe | Main layers | Execution position |
|---|---|---:|---|---:|---:|
| CUDA0 | RTX 4070 SUPER | 12 GB | 4.0 ×16 | 13 | 2 |
| CUDA1 | RTX 3060 Ti | 8 GB | 3.0 ×1 | 9 | 1 |
| CUDA2 | RTX 5060 Ti | 16 GB | 4.0 ×4 | 18 | 3 |

Use llama.cpp v1.2.0 (CUDA 13, build `b13368-7b923e60a`) with
[docs/patches/ggml-cuda-pipeline-keepalive.patch](patches/ggml-cuda-pipeline-keepalive.patch)
applied to `libggml-cuda.so` and `GGML_CUDA_KEEPALIVE=1` set in the
container environment (explicit equivalent:
`blocks=1,threads=32,ms=40,sleep=5000,mask=3,mode=0`). Set the model to
the first GGUF shard. The following are the inference flags for the
monitor's launcher. Leave model path, alias, listener and logging under
local control. Check device IDs before reusing these on another host.

```sh
-c 196608 -np 1 -t 12 --poll 0 --load-mode dio --jinja \
  -ctk q8_0 -ctv q8_0 -ctkd q8_0 -ctvd q8_0 -mg 2 -bs \
  --temp 1.0 --top-k 20 --min-p 0.0 \
  --spec-type draft-mtp --spec-draft-n-max 2 \
  --fit off --gpu-layers all --split-mode layer \
  --device CUDA1,CUDA0,CUDA2 --tensor-split 9,13,20 \
  --override-tensor '^blk[.]40[.]ffn_(gate|up|gate_up|down).*=CUDA2'
```

Use `-c 120000` in place of `-c 196608` when tighter desktop VRAM safety
margin is preferred. **Without rebuilding `llama.cpp`**, the same flags
on stock v1.2.0 still improve 4,096-token fresh latency over the earlier
4-slot baseline (95.30 vs. 101.49 s on seed 145) while freeing ~300 MiB
on CUDA2, though sustained decode still decays to ~44 tokens/s under
Windows WDDM P-state downclocking.

Splits in this document always list **physical** GPUs 0/1/2. The tensor
split follows **execution** order and counts two additional blocks on
CUDA2 for MTP and output. Use the regex without shell quotes in a launcher
value. Check for 13/9/18 primary layers, output on CUDA2 and eight block
40 feed-forward tensor overrides on CUDA2. For native `/completion`
requests use `cache_prompt: true` when reusing a prefix. Benchmarks pinned
slot zero to control reuse.

For automatic fitting, remove the device, tensor split, split mode, GPU
layers and tensor override options and set `--fit on`. With the keepalive
patch active, MTP depth 1 (`--spec-draft-n-max 1`) is a close runner-up
on long 4K outputs (47.43 s median vs. 46.88 s for depth 2, slightly lower
energy at 2.48 vs. 2.55 J/tok), while depth 2 remains slightly faster
across 256–1,024-token replies.

### Where the throughput numbers come from

- **~92–94 tokens/s sustained (4,096 tokens)**: Patched `libggml-cuda.so`
  (`GGML_CUDA_KEEPALIVE` 1-warp on GPU 0 and GPU 1) on 13/9/18 order 102
  with `-np 1 -ctkd q8_0 -ctvd q8_0 -bs --poll 0` and MTP depth 2. Three
  paired seeds (145–147) on an 8K prompt produced a median of **91.67
  tokens/s** fresh (**46.88 s** total) and **94.44 tokens/s** cached
  (**42.34 s** total, seed 145), with tail 256-token bursts up to 112.8
  tokens/s.
- **~74–81 tokens/s at 64K–128K context**: Same patched stack with
  `-c 196608` (192K capacity) reached **81.18 tokens/s** after a 64K
  prompt, **75.89 tokens/s** after a 128K prompt, and **74.19 tokens/s**
  (**0.76 s** TTFT) on a cached 128K follow-up turn.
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
container with native WSL 2 `/models` mount. We first screened structural
alternatives that had not yet been tested:

- **Tensor parallelism (`--split-mode tensor` with NCCL)**: Supported by
  `qwen4exp`, but replicated ~3.78 GiB of tensors per GPU across all three
  cards (requiring `-ncmoe 6` to fit in 34.3 GiB free VRAM) and was
  severely bottlenecked by the 3060 Ti's PCIe 3.0 ×1 link: `llama bench`
  measured **410.2 pp2048 / 27.9 tg256** versus **2,122.2 pp2048 / 49.6
  tg256** on `--split-mode layer`. Ruled out.
- **Loading and lazy modes (`--load-mode` / `--lazy-mode`)**: The
  14,648 MiB `per_layer_token_embd.weight` table exceeds the 4 GiB
  `--lazy-mode auto` threshold. Using `--load-mode mmap` in the 23.5 GiB
  WSL 2 VM thrashed the page cache (dropping `pp2048` to 491–926 tok/s
  and `tg256` to 20.8–42.0 tok/s). Using `--load-mode dio --lazy-mode off`
  allocated 14.6 GiB in pinned `CUDA_Host` RAM (3+ minute load and 1.4 GiB
  swap); forcing `per_layer_token_embd.weight=CPU` avoided pinning but
  gave no decode gain. Keep `--load-mode dio` with default `--lazy-mode
  auto`.
- **Combined speculative decoding (`--spec-type draft-mtp,ngram-cache`)**:
  Regressed 8K→1,024 decode to **22.27 tokens/s** fresh / **23.35
  tokens/s** cached (acceptance fell to 25.9–35.2%). Ruled out.
- **Fewer layers on the 3060 Ti under stock clocks**: Shifting layers
  off CUDA1 (`14/7/19 012`, `13/8/19 102`) lowered CUDA1's duty cycle
  and triggered P5 (`810 MHz` memory) downclocking faster, dropping cached
  8K→1,024 decode to **29.06–31.17 tokens/s**.
- **Single-slot + quantized draft KV + backend sampling (`-np 1 -ctkd
  q8_0 -ctvd q8_0 -bs --poll 0`)**: Freed +126 / +102 / +284 MiB VRAM per
  GPU across CUDA0/1/2 (expanding headroom for 192K context), improved
  stock fresh 8K→1,024 from 44.27 to 57.09 tokens/s, and added a clean
  **+3.1 tokens/s (+3.5%)** on locked-clock decode (90.23 vs. 87.12
  tokens/s) by running top-k sampling on CUDA2 instead of copying 248K
  float logits to the host.
- **CUDA graph diagnostics (`GGML_CUDA_GRAPH_DEBUG=1`)**: Confirmed that
  CUDA graphs *do* capture and replay cleanly across all three GPU splits
  (`splits = 4`: CPU + CUDA1 + CUDA0 + CUDA2). Per-split timestamps
  confirmed that warm splits took only ~3.8 ms on CUDA0 (13 layers) and
  ~6.9 ms on CUDA2 (18 layers), whereas downclocked splits slowed 6–10×
  because **both SM clocks and memory clocks** decayed during inter-split
  pipeline idle bubbles (4070 SUPER stuck in P3 `5,001 MHz` mem and
  decaying to `225–345 MHz` SM; 3060 Ti decaying to `255–345 MHz` SM and
  `810 MHz` mem). That also explained why the DMA-only `cuMemsetD32Async`
  test in section 7 yielded only +3.4%: it did not keep SM clocks up.
- **`GGML_CUDA_GRAPH_OPT=1` and `token_embd.weight=CUDA2`**: Both were
  neutral to slightly slower (89.1–90.2 and 88.4 tok/s vs. 90.2 tok/s at
  the same keepalive setting; `token_embd=CUDA2` also slowed 8K prefill
  from 2,151 to 1,760 tok/s when CUDA1 is first). Left off.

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
| `blocks=16,threads=128,sleep=200,mask=3` | 14.81 / 89.84 | 11.27 / 89.87 | 2850 / 1995 / 2910 | 10251 / 6801 / 13801 | 234.7 | 2.61 |
| `blocks=4,threads=64,sleep=5000,mask=3` | 14.23 / 92.89 | 10.86 / 93.17 | 2850 / 1980 / 2910 | 10251 / 6801 / 13801 | 236.3 | 2.54 |
| `blocks=1,threads=32,sleep=5000,mask=3` | 14.21 / 93.20 | 10.84 / 93.25 | 2850 / 1980 / 2910 | 10251 / 6801 / 13801 | 237.4 | 2.55 |

Key findings:
- **Exclude GPU 2 (`mask=3`, GPU 0 + GPU 1 only)**: GPU 2 (5060 Ti)
  executes the final 18 layers plus MTP draft steps back-to-back and
  already holds P1 (`2,910 MHz SM / 13,801 MHz mem`) naturally; enabling
  keepalive on GPU 2 (`mask=7`) interfered with back-to-back draft steps
  and regressed speed to 44.85 tokens/s.
- **One warp (`blocks=1, threads=32, sleep=5000`) is optimal**: It holds
  full P2 clocks on the 4070 SUPER (`2,850 / 10,251 MHz`) and 3060 Ti
  (`1,980 / 6,801 MHz`), minimizes exit latency, reaches **93.25
  tokens/s**, and uses **less energy per token** (`2.55 J/tok`) than
  stock control (`2.65 J/tok`). This setting is the default for
  `GGML_CUDA_KEEPALIVE=1` in the saved patch file.
- **Splits at locked P2 clocks**: `14/9/17 012` reached 94.28 tokens/s
  cached (10.75 s, tail 102.4 tokens/s) on seed 145 with higher
  text-specific acceptance (62.8% vs. 56.9%), but left only 507 MiB free
  on the 4070 SUPER versus 1,022–1,137 MiB on `13/9/18 102`. `13/9/18`
  remains the recommended everyday split for VRAM safety and 192K context
  headroom.

### Building the patched image

```sh
# Inside a temporary build directory containing ggml-cuda-pipeline-keepalive.patch:
# 1. Shallow-clone ggml-org/llama.cpp at 7b923e60af99239b876f33c192b736623ab573cf
# 2. Apply docs/patches/ggml-cuda-pipeline-keepalive.patch
# 3. Build target ggml-cuda with CUDA 13.5 devel, -DGGML_BACKEND_DL=ON,
#    -DGGML_CUDA_NCCL=OFF, -DCMAKE_CUDA_ARCHITECTURES="86;89;120"
# 4. Copy libggml-cuda.so into /app/libggml-cuda.so on llama-monitor-monitor:qwen4-v1.2.0
#    and set GGML_CUDA_KEEPALIVE=1 in the container environment.
```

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

## 11. 192K context agentic-coding check (64K and 128K prompts)

17 December 2026. Same `13/9/18` order `102` patched keepalive stack with
`-c 196608 -np 1 -ctkd q8_0 -ctvd q8_0 -bs --poll 0`, MTP depth 2.
Prompts of 65,536 and 131,072 tokens were constructed from the frozen 32K
coding prompt body; the cached follow-up turn appended 16 tokens near the
end of the 128K prompt (`cache_prompt: true`).

| Request | Cached / New | Prompt tok/s | First token (s) | Decode tok/s | Total (s) | Min free MiB (0/1/2) |
|---|---:|---:|---:|---:|---:|---|
| 64K → 512 fresh | 0 / 65,536 | 2,156.3 | 29.67 | 81.18 | 35.80 | 760 / 1,259 / 821 |
| 128K → 512 fresh | 0 / 131,072 | 1,951.3 | 65.35 | 75.89 | 71.93 | 752 / 1,251 / 807 |
| 128K → 512 cached turn | 130,436 / 532 | — | 0.76 | 74.19 | 7.48 | 743 / 1,251 / 807 |

`-c 262144` (256K) loaded on `13/9/18` but OOM'd on the 4070 SUPER during
warmup. **192K (`-c 196608`)** is therefore the highest verified safe
context on `13/9/18` with `-ctk q8_0 -ctv q8_0` and `-np 1`. The live
container's saved `Qwen-4-35B-A3B-Q5` profile remains unchanged.

## Maintaining this record

After each Qwen4 test, append its date, build, workload, controlled
changes, measured results and limitations here. Update the recommendation
and exact flags at the top if the evidence changes them. Record failed
or unsupported controls and whether the saved profile changed. Keep raw
requests, launcher files and host-specific logs local. The initial evidence
is in the ignored `test-results/qwen4-*` directories named `phase1`,
`mtp`, `placement`, `splits` and `sustained`. The CUDA workload results
are in `test-results/qwen4-clocks/traffic`. The screening, keepalive
tuning, long-context, and paired validation results are in
`test-results/qwen4-opt`.
