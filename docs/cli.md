# CLI reference

The CLI is a noninteractive client for an already running llama-monitor backend.
It uses the same HTTP controls as the dashboard. It does not start the backend,
install llama-server, or install Windows integrations.

- [Connection and global options](#connection-and-global-options)
- [Commands](#commands)
- [Investigating a reported inference error](#investigating-a-reported-inference-error)
- [Configuration JSON](#configuration-json)
- [Examples](#examples)
- [Output and exit codes](#output-and-exit-codes)
- [Timeouts and verification](#timeouts-and-verification)

See the [README](../README.md#command-line-verification) for a quick start and the
[HTTP API reference](api.md) for response fields and endpoint contracts.

## Connection and global options

Native installation, from the checkout and its Python environment:

```sh
python cli.py [GLOBAL_OPTIONS] COMMAND [COMMAND_OPTIONS]
```

Docker includes Python and the CLI:

```sh
docker compose exec -T monitor python cli.py status --json
# CPU-only Compose installation:
docker compose -f compose.yaml exec -T monitor python cli.py status --json
```

Use the same project/file selection as the backend you intend to control. Inside
the container, the default URL works regardless of published host ports. Rebuild
the image after source changes to exercise the updated CLI and backend.

| Option | Default | Behavior |
| --- | --- | --- |
| `--url URL` | `LLAMA_MONITOR_URL`, otherwise `http://127.0.0.1:8500` | Backend URL; the explicit option takes precedence. Must be HTTP(S), without credentials, query, or fragment. |
| `--json` | Off | Write exactly one result object to stdout, including on handled failures. |
| `--request-timeout SECONDS` | `10` | Positive finite per-request timeout; see the wait and smoke exceptions below. |
| `-h`, `--help` | — | Print help and exit without connecting. Available at each command level. |

Global options can appear before or after subcommands. Requests ignore inherited
HTTP proxy settings and do not follow redirects. Point the client directly at
the backend. The backend has no built-in dashboard authentication; use the
[trusted-network deployment guidance](../README.md#install-with-docker-compose-recommended).

## Commands

All examples below can be prefixed with `python cli.py` or the Docker invocation
above. Results are the referenced API response in `data` when using `--json`,
except for the aggregation performed by `status` and additions from `--wait`.

| Command and options | Result and effects |
| --- | --- |
| `status` | Reads health, launcher state, and fresh managed readiness; returns `{backend, launcher, readiness}`. Exit 0 means the backend answered, even with a stopped or unready model. Readiness can contact the inference health endpoint. |
| `stats` | Returns [telemetry](api.md#telemetry-and-health) from `GET /api/stats`. May poll the monitored inference server; cached/log-driven data is not proof of readiness. |
| `proxy status` | Reads proxy settings, bind address, target, listener state and capture errors. |
| `proxy settings [--enabled on\|off] [--log-prompts on\|off] [--log-responses on\|off]` | Reads settings without options; otherwise persists partial updates. Enabling starts the listener; capture toggles apply to new requests. Inspect `listening` and `listener_error` after enabling. |
| `proxy smoke [--stream] [--timeout SECONDS] [--api-key-env NAME]` | Sends a fixed 16-token chat probe through the actual proxy listener, for a managed or external target. Deadline defaults to 60 seconds, maximum 300. Returns monitor request ID, elapsed/first-chunk seconds and response. Optional key is read from the CLI environment, never persisted. |
| `requests list [--model NAME] [--endpoint PATH] [--state STATE] [--from-ts TS] [--to-ts TS] [--cursor CURSOR] [--limit N]` | Lists proxy request metadata, newest first. Limit 1–200, default 50. Dates are Unix seconds; upper bound is exclusive. `next_cursor` provides the next page. Payloads are excluded. |
| `requests show ID` | Fetches one request with saved prompt/settings, response, truncation flags, usage and outcome. |
| `requests clear --yes` | Deletes proxy request history and content. Requires `--yes`, does not clear log-derived Activity history. |
| `doctor` | Returns the [diagnostic report](api.md#diagnostics). Runs bounded device/NVIDIA probes without loading a model; a failed check gives exit 1 and retains the report in `data`. |
| `configs list` | Returns `{configs: [...]}` with saved configurations. |
| `configs show NAME` | Returns one configuration matched by its exact name; missing names fail with exit 1. |
| `launch (--config NAME \| --config-file PATH) [--wait] [--timeout SECONDS]` | Exactly one configuration source is required. Launches an existing saved configuration or unsaved JSON; `PATH=-` reads stdin. Replaces the currently managed model and returns launcher state. `--wait` adds a `readiness` result pinned to this launch. Wait timeout defaults to 300 seconds. Does not save the supplied configuration. |
| `restart [--wait] [--timeout SECONDS]` | Restarts the manager's current launch configuration, including unsaved settings; fails if none is available or switching blocks it. Returns launcher state; optional readiness behaves like launch. Timeout defaults to 300 seconds. |
| `stop` | Stops both managed models and cancels pending launches/restoration; use `--role embeddings` to stop only the companion. Returns launcher state. Does not stop an arbitrary external watch target. |
| `wait (--backend \| --ready) [--timeout SECONDS]` | Exactly one condition is required. Backend mode returns health; ready mode returns readiness for the first observed managed run. Timeout defaults to 300 seconds. |
| `smoke [--timeout SECONDS]` | Sends one short chat completion through the managed primary model. Returns `run_id`, `elapsed_seconds`, `message`, `finish_reason`, and `usage`. Default 60 seconds; positive finite maximum 300. Consumes inference resources and may create history. |
| `test-prompt [--timeout SECONDS]` | Sends the same fixed Python FizzBuzz request as Monitor's **Test prompt** button. Uses the configured proxy when enabled, otherwise the current upstream directly, including external watch targets. Default 120 seconds; positive finite maximum 300. Returns route, target/model, reply, elapsed time, finish reason, optional usage and proxy request ID. Output limit is 2,048 tokens. An unavailable enabled proxy fails without direct fallback. |
| `logs [--tail N]` | Returns a snapshot of the last N complete lines in the console API's bounded initial window; default 100, positive integer. Includes console metadata. Text mode prints only content. Does not follow logs indefinitely. A final unterminated startup line can be included after a crash. |
| `logs --runs [--limit N] [--cursor CURSOR]` | Lists retained managed runs, newest first, with lifecycle status and retention/capture errors. Default page size 50 (1–200); pass `next_cursor` for older runs. |
| `logs --run ID [--tail N]` | Reads filtered diagnostics for a retained run, including lifecycle events and final crash output. Does not change the running model. |
| `history list [FILTERS]` | Returns a [history page](api.md#history-and-prompts), including `items`, `next_cursor`, `models`, `database_path`, and `log_status`. Filters are listed below. |
| `activity list [FILTERS]` | Returns the [combined timeline](api.md#unified-activity-timeline). Supports history filters plus `--source all\|proxy\|monitored` (default all) and `--endpoint PATH`. Limit 1–200; missing sort values come last. Payload text is excluded. Existing history and requests commands retain their behavior. |
| `gaming status` | Returns [gaming state](api.md#gaming-integration); it does not enable, install, or alter the integration. |
| `startup status` | Returns [Windows startup state](api.md#windows-startup); it does not install or remove a scheduled task. |

There are no CLI commands to create/delete saved configurations, clear history,
read individual saved prompts, change launcher settings, or mutate gaming/startup
settings. Use the dashboard or the corresponding HTTP API for those operations.

### History filters

| Option | Default | Meaning |
| --- | --- | --- |
| `--model NAME` | All models | Exact model/launch alias match, not necessarily the saved configuration name. |
| `--state STATE` | All states | Exact stored state: `running`, `complete`, `incomplete`, `ambiguous`, `error`, or `prompt_only`. |
| `--from-ts NUMBER` | No lower bound | Inclusive observation time, Unix seconds. |
| `--to-ts NUMBER` | No upper bound | Exclusive observation time, Unix seconds. |
| `--sort KEY` | `time` on backend | `time`, `duration`, `prompt_tokens`, or `generated_tokens`. |
| `--order ORDER` | `desc` on backend | `asc` or `desc`. |
| `--limit N` | `50` | Integer; the backend clamps it to 1–200. |
| `--cursor STRING` | First page | Opaque `next_cursor` from the previous page; keep the same filters, sort, and order. |

Managed history is collected independently of dashboard/stats requests. Its model
identity uses the launch alias, otherwise the GGUF filename. Ingestion is
asynchronous, so a just-finished request may not appear immediately.

### Investigating a reported inference error

Start with the monitored history row. Use its `run_id` in the last command
and match the same `slot_id` and `task_id` within that run. These commands
are read-only. In Docker, prefix them with `docker compose exec -T monitor`.

```sh
python cli.py history list --state error --limit 20 --json
python cli.py logs --runs --limit 20 --json
python cli.py logs --run RUN_ID --tail 200 --json
```

- **Server failure.** Check the run's exit code and stop reason, then look
  for a specific diagnostic such as a failed CUDA allocation. An abort
  alone cannot establish the cause. A retention gap can hide earlier lines.
- **Output limit.** A client can receive `finish_reason=length` and no
  final answer if reasoning consumes the token budget. Check the client's
  response and server timings before counting this as a crash.
- **Older history rows.** Earlier versions could flag the word `Error`
  inside a prompt, generated token or streamed chunk. Check for final
  prompt, decode and total timings on that task. A normal slot release
  also says `stop processing`. The parser fix applies to newly ingested
  events and leaves existing SQLite rows unchanged.

For a regression check, see `tests/test_history.py` and
`tests/test_managed_logs.py`. The isolated `python tests/container_smoke.py`
fixture emits a generated `Error` token and checks for one completed row.
Keep raw diagnostic output local because older logs can include private text.

## Configuration JSON

Use this configuration object for `launch --config-file`, HTTP launch, or saving
a configuration through the API. This is one configuration, not the entire
`state.json` file or a `{configs: [...]}` wrapper:

```json
{
  "name": "My model",
  "model_path": "/models/model.gguf",
  "port": 8001,
  "log_prompts": false,
  "flags": [
    {"flag": "--ctx-size", "value": "4096"},
    {"flag": "--alias", "value": "my-model"},
    {"flag": "--mlock", "value": "", "enabled": false}
  ]
}
```

| Field | Meaning |
| --- | --- |
| `name` | String saved configuration identifier; nonblank name required when saving. The launch alias/filename identifies history independently. |
| `model_path` | String path to an existing `.gguf` on the backend filesystem. Docker uses `/models/...`; native uses a path accessible to the backend account. Required to launch. |
| `port` | Required launch port, integer 1–65535. Docker requires internal port 8001; change the host mapping through `INFERENCE_PORT`. |
| `log_prompts` | Optional boolean, defaults off. Requests prompt capture via the binary's `--log-prompts-dir` capability; launch fails if requested but unsupported. |
| `flags` | Optional list of flag objects; absent/empty means no user flags. Each string `flag` is an argument and nonblank string `value` is its next argument. Use an empty value for a switch. |
| `flags[].enabled` | Optional; omitted/true includes the flag, false retains it in the configuration but skips it at launch. |

Configure the executable separately in **Manage** or through
[`POST /api/launcher/settings`](api.md#configurations-and-filesystem-browsing).
Do not put a binary path in this JSON. The launcher injects its managed port,
metrics, and log-file arguments, plus supported logging options. Flag values are
individual arguments, not shell command strings; do not add shell quoting around
paths inside JSON strings. Windows backslashes must be JSON-escaped, or use
forward slashes.

## Examples

### Launch, verify, inspect, and stop

Use a backend whose managed model you intend to replace. Save a configuration
named `My model` through the dashboard first:

```sh
python cli.py wait --backend --timeout 30 --json
python cli.py status --json
python cli.py configs show "My model" --json
python cli.py launch --config "My model" --wait --timeout 300 --json
python cli.py smoke --timeout 60 --json
python cli.py history list --model my-model --limit 10 --json
python cli.py stats --json
python cli.py logs --tail 100 --json
python cli.py restart --wait --json
python cli.py stop --json
```

Check each exit code before continuing: in PowerShell use `$LASTEXITCODE`, in a
POSIX shell use `$?`. For an existing launch, use `wait --ready --json` separately.
Use `doctor --json` and `logs --json` to investigate failures before retrying.

### Unsaved file or stdin

Save the configuration object above as `config.json`. Native:

```sh
python cli.py launch --config-file config.json --wait --json
```

The CLI reads this file on the machine/container where it runs, while model paths
are resolved on the backend. Pass a host file into Docker over stdin:

```sh
# POSIX shell:
docker compose exec -T monitor python cli.py launch --config-file - --wait --json < config.json
```

```powershell
# PowerShell:
Get-Content -Raw ./config.json | docker compose exec -T monitor python cli.py launch --config-file - --wait --json
```

### Pagination in PowerShell

```powershell
$page = python cli.py history list --model my-model --limit 10 --json | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { throw $page.error.message }
$page.data.items
if ($page.data.next_cursor) {
    $next = python cli.py history list --model my-model --limit 10 --cursor $page.data.next_cursor --json | ConvertFrom-Json
    if ($LASTEXITCODE -ne 0) { throw $next.error.message }
    $next.data.items
}
```

## Application observability

```sh
python cli.py app-logs --level warning --since 2h --json
python cli.py app-logs --component launcher --run RUN_ID --json
python cli.py app-logs --follow --json
python cli.py app-stats --role embeddings --since 7d --json
python cli.py app-stats --model MODEL_KEY --run RUN_ID --json
```

Both commands support existing `--url`, `--request-timeout`, `--json`, and optional
`--role`. Without a role filter, both managed roles are included. `--model` is the
normalized absolute path reported by metrics, rather than a configuration label.
`--run` filters an exact managed run; an expired/unknown metric run returns
`available:false` with exit 0, so callers must inspect availability and coverage.
The CLI never opens SQLite directly.

`--since` accepts a positive duration suffixed with `s`, `m`, `h`, or `d`; fractional
values are accepted. It cannot be combined with `--from-ts`. Both commands accept
`--from-ts` and `--to-ts` Unix seconds. Metrics default to the current UTC day;
logs default to all retained history. Date/model filters do not change retention.

`app-logs` additionally supports minimum `--level info|warning|error`,
`--component`, `--limit` (1–200), `--cursor`, and `--follow`. Ordinary output is
newest insertion first. Follow mode reads retained history oldest first, then
polls once per second using a forward cursor; use `--since` to limit its initial
history. It reports retention gaps. JSON follow output is newline-delimited,
with one `{ok:true,data:...}` envelope per batch, including empty batches.
Transport errors end following using normal CLI exit codes. Ctrl+C exits 130 and
emits the normal interruption error envelope. It creates no inference requests.

`app-stats` returns totals, daily buckets, retained sessions, definitions,
coverage, retention information, and recording health. Missing coverage is not
idle time. Expired detail is available only at UTC daily granularity; partially
intersecting coarse buckets are explicitly excluded from exact range totals.
See [the API contract](api.md#application-observability) for metric definitions,
freshness, bounded storage, and upgrade behavior. There is no new clear command;
automatic retention is independent of request-history clear actions.

## Output and exit codes

JSON success contains `ok` and `data`. Handled errors contain `ok: false` and an
`error` with a message and numeric exit code. For example, `wait --backend --json`:

```json
{"ok": true, "data": {"status": "ok"}}
```

Readiness with `state: "stopped"` can be returned successfully by HTTP or inside
`status`; `wait --ready` instead treats that condition as a CLI failure:

```json
{"ok": false, "error": {"message": "No managed server is running.", "code": 1}}
```

| Exit | Meaning |
| --- | --- |
| `0` | Command succeeded; interpret the returned state for backend-only commands. |
| `1` | Backend operation/verification failed, configuration name not found, logs unavailable, or diagnostics unhealthy. Non-504 HTTP error responses also map here, including backend validation errors. |
| `2` | Invalid CLI arguments, URL, unreadable/malformed configuration file, or configuration JSON not an object. |
| `3` | Connection failure, invalid JSON/protocol response, or unexpected response structure. |
| `4` | Request/wait/probe timeout or HTTP 504. |
| `130` | Interrupted. |

On diagnostic failure, `doctor` returns **both** `data` (the full report) and
`error`, with `ok: false` and exit 1. Without `--json`, successful results print
formatted `data` JSON; logs print plain content. Errors print to stderr, except
`doctor` prints its failure report to stdout. Help always prints ordinary text.

## Timeouts and verification

- **Backend available:** `/api/health` answers. No model is required.
- **Process started:** launch/restart returns after startup checks; it does not
  establish that the model has finished loading.
- **Model ready:** the same managed run owns its inference listener and its
  fresh health request succeeds. Gaming/recovery transitions block verification.
- **Inference verified:** `smoke` accepts nonempty answer or reasoning text from
  one nonstreaming chat request with a 16-token output limit. It does not assert
  an exact answer, performance, an embedding endpoint, or an external watch target.

Waits poll about every 0.5 seconds under a deadline. `--timeout` on launch/restart
applies only with `--wait`, to the wait after the launch HTTP call, not the whole
command. Each wait request is capped by the remaining deadline and
`--request-timeout`. Ready waits fail if the run changes, exits, or is blocked.
Only `wait --backend` retries transport connection/timeout failures; protocol
errors are not retried. Mutations and inference are never automatically retried.

Smoke and test-prompt use their own overall deadlines; their HTTP timeout is
that value plus two seconds, rather than `--request-timeout`. A timed-out
submitted operation may still finish. Inspect state before resubmitting it.


## Proxy verification addresses

`proxy smoke` reaches the inference listener directly, using the management
backend hostname and advertised proxy port over HTTP. When that is not the
published client address, set `LLAMA_MONITOR_PROXY_URL` to a root URL such as
`http://server:9001`, without `/v1`. This is useful for remapped Docker ports or a
TLS reverse proxy. Commands run inside the standard container need no override.
API keys supplied with `--api-key-env NAME` must exist in that CLI process's
environment. The smoke result does not prove durable capture: use the returned
`request_id` with `requests show` and bounded polling until the record is terminal.

## Embedding models

Add `--role embeddings` to `status`, `launch`, `restart`, `stop`, `wait`,
`configs list/show`, `logs`, or `smoke`. The default remains `--role primary`.
Configuration files use backend paths; Docker mounts both models under `/models`.
For example, after saving an embedding configuration through the dashboard:

```sh
python cli.py launch --role embeddings --config "Embeddings" --wait --timeout 660 --json
python cli.py status --role embeddings --json
python cli.py smoke --role embeddings --timeout 60 --json
python cli.py logs --role embeddings --runs --json
python cli.py stop --role embeddings --json
```

For Docker, prefix the commands with `docker compose exec -T monitor` as usual.
Embedding starts can wait for a loading primary, or run standalone when primary
is stopped. Wait pins an operation identity across queuing and an optional CPU
retry, and fails if cancelled or replaced. `--timeout` is the caller's overall
wait limit, independent of the backend's five-minute deadline per attempt;
allow additional time if waiting for primary loading and CPU fallback.
Embedding smoke verifies `/v1/embeddings` and reports vector dimensions.
Primary `launch --wait` continues waiting only for primary readiness.
Primary `stop` now stops both managed models and cancels queued companion work.
