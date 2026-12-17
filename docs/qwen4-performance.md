# Qwen4 performance on three NVIDIA GPUs

Updated 16 December 2026. This is the running record for Qwen4-35B-A3B
UD-Q5_K_XL on the hardware below. It describes a recommended profile.
It does not change the monitor defaults or the saved automatic profile.

## Current recommendation

Use **13/9/18 with the 3060 Ti first, MTP depth 2 and prompt reuse** for
mixed coding workloads. The 4,096-token fresh run took 101.49 seconds
versus 100.99 on 14/9/17. Minimum observed free VRAM on the busiest card
was 952 versus 455 MiB. Choose the extra headroom given the small timing
difference. Retain automatic fitting as a fallback when other GPU workloads
need memory. Keep the existing NVIDIA power policy pending a controlled test.

| Physical ID | Card | VRAM | PCIe | Main layers | Execution position |
|---|---|---:|---|---:|---:|
| CUDA0 | RTX 4070 SUPER | 12 GB | 4.0 ×16 | 13 | 2 |
| CUDA1 | RTX 3060 Ti | 8 GB | 3.0 ×1 | 9 | 1 |
| CUDA2 | RTX 5060 Ti | 16 GB | 4.0 ×4 | 18 | 3 |

Use llama.cpp v1.2.0 (CUDA 13, build `b13368-7b923e60a`). Set the model
to the first GGUF shard. The following are the inference flags for the
monitor's launcher. Leave model path, alias, listener and logging under
local control. Check device IDs before reusing these on another host.

```sh
-c 120000 -t 12 --load-mode dio --jinja -ctk q8_0 -ctv q8_0 -mg 2 \
  --temp 1.0 --top-k 20 --min-p 0.0 \
  --spec-type draft-mtp --spec-draft-n-max 2 \
  --fit off --gpu-layers all --split-mode layer \
  --device CUDA1,CUDA0,CUDA2 --tensor-split 9,13,20 \
  --override-tensor '^blk[.]40[.]ffn_(gate|up|gate_up|down).*=CUDA2'
```

Splits in this document always list **physical** GPUs 0/1/2. The tensor
split follows **execution** order and counts two additional blocks on
CUDA2 for MTP and output. Use the regex without shell quotes in a launcher
value. Check for 13/9/18 primary layers, output on CUDA2 and eight block
40 feed-forward tensor overrides on CUDA2. Four slots were available.
For native `/completion` requests use `cache_prompt: true` when reusing a
prefix. Benchmarks pinned slot zero to control reuse.

For automatic fitting, remove the device, tensor split, split mode, GPU
layers and tensor override options and set `--fit on`. For predominantly
short, uncached answers with automatic fitting, also try removing both
`--spec-` flags. That combination won the first short-output sweep.
Depth 1 also merits consideration for fresh 1,024-token replies on 14/9/17.

### Where the 75 tokens/s result came from

**MTP depth 2 with the draft experts on CUDA2** reached 75.68 tokens/s
on 14/9/17 and 75.31 tokens/s on 13/9/18 in order 102. Both are medians
for a 32K prompt and **256 generated tokens**. With MTP off and automatic
fitting, the median was 58.18 tokens/s for the same workload. MTP off
still finished sooner because it processed the prompt faster.

The roughly 42 tokens/s result covers **4,096 generated tokens** after
an 8K prompt. On the recommended split with depth 2, the fresh runs in
section 6 reached 70.6 tokens/s at 256 output tokens and 41.2 at 4,096.
Those runs show how response length affects the measured rate. They
cannot establish which MTP setting is fastest on that split.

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

## Next experiment

**Compare MTP off, depth 1 and depth 2 on 13/9/18 in order 102.**
The manual depth sweep in section 5 used 14/9/17. Only depth 2 has been
tested across the full output range on the recommended split, so the
depth recommendation remains provisional. Verify actual layer placement
after each launch. Use the same 8K prompt and paired seeds at 256, 512,
1,024, 2,048 and 4,096 generated tokens. Alternate fresh and cached
requests and compare first-token latency, decode rate and total time.

## Follow-up clock test

With Windows administrator consent, compare stock behavior against a
temporary in-range 3060 Ti memory clock floor without background work.
Alternate conditions across at least three paired seeds, prioritize
4,096-token responses and record actual clocks, total time and energy
per token. Verify clock restoration. Test additional cards only if the
first comparison shows a repeatable benefit.

## Maintaining this record

After each Qwen4 test, append its date, build, workload, controlled
changes, measured results and limitations here. Update the recommendation
and exact flags at the top if the evidence changes them. Record failed
or unsupported controls and whether the saved profile changed. Keep raw
requests, launcher files and host-specific logs local. The initial evidence
is in the ignored `test-results/qwen4-*` directories named `phase1`,
`mtp`, `placement`, `splits` and `sustained`. The CUDA workload results are
in `test-results/qwen4-clocks/traffic`.
