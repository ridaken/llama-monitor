"""Build and exercise Compose with isolated ports, models, state, and cleanup.

Run: python tests/container_smoke.py [--gpu]
No real GGUF or GPU is required for the default CPU check.
"""
import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def eventually(check, seconds=40):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            result = check()
            if result:
                return result
        except (OSError, urllib.error.URLError):
            pass
        time.sleep(0.5)
    raise AssertionError("Timed out waiting for container smoke assertion")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gpu", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="llama-monitor-smoke-") as directory:
        # Linux tempfile directories default to 0700; the container uses UID 10001.
        Path(directory).chmod(0o755)
        Path(directory, "smoke.gguf").touch()
        env = {**os.environ, "MODELS_DIR": Path(directory).as_posix(),
               "BIND_ADDRESS": "127.0.0.1", "DASHBOARD_PORT": str(free_port()),
               "INFERENCE_PORT": str(free_port()), "PROXY_PORT": str(free_port()), "EMBEDDING_PORT": str(free_port()), "PROXY_BIND_ADDRESS": ""}
        env.pop("LLAMA_CPP_IMAGE", None)
        compose = ["docker", "compose", "-p", f"llama-monitor-smoke-{os.getpid()}", "-f", "compose.yaml"]
        if args.gpu:
            compose += ["-f", "compose.override.yaml"]

        def run(*command, capture=False, environment=None):
            return subprocess.run([*compose, *command], cwd=ROOT, env=environment or env, check=True,
                                  text=True, stdout=subprocess.PIPE if capture else None).stdout

        def request(path, body=None, inference=False, proxy=False, embedding=False):
            port = env["EMBEDDING_PORT" if embedding else "PROXY_PORT" if proxy else "INFERENCE_PORT" if inference else "DASHBOARD_PORT"]
            req = urllib.request.Request(f"http://127.0.0.1:{port}{path}",
                data=json.dumps(body).encode() if body is not None else None,
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=5) as response:
                return json.load(response)

        def exec_python(source):
            return run("exec", "-T", "monitor", "python", "-c", source, capture=True).strip()

        def cli(*arguments, expected=0, input=None):
            result = subprocess.run([*compose, "exec", "-T", "monitor", "python", "cli.py", *arguments, "--json"],
                                    cwd=ROOT, env=env, input=input, capture_output=True, text=True)
            assert result.returncode == expected, (arguments, result.returncode, result.stdout, result.stderr)
            assert not result.stderr, result.stderr
            body = json.loads(result.stdout)
            assert body["ok"] == (expected == 0), body
            return body.get("data") if expected == 0 else body["error"]

        try:
            # Resolve the real Compose interpolation without starting services.
            # Explicit empty values also isolate these checks from the host .env.
            for bind, proxy_bind, expected in [
                ("", "", "0.0.0.0"),
                ("127.0.0.1", "", "127.0.0.1"),
                ("192.0.2.10", "", "192.0.2.10"),
                ("0.0.0.0", "127.0.0.1", "127.0.0.1"),
                ("127.0.0.1", "192.0.2.20", "192.0.2.20"),
            ]:
                config = json.loads(run("config", "--format", "json", capture=True,
                    environment={**env, "BIND_ADDRESS": bind, "PROXY_BIND_ADDRESS": proxy_bind}))
                assert config["services"]["monitor"]["environment"]["MONITOR_MODELS_HOST_PATH"] == env["MODELS_DIR"]
                ports = {port["target"]: port["host_ip"] for port in config["services"]["monitor"]["ports"]}
                assert ports == {8500: bind or "0.0.0.0", 8001: bind or "0.0.0.0", 8081: bind or "0.0.0.0", 8501: expected}, ports
            example_env = {key: value for key, value in env.items()
                           if key not in {"BIND_ADDRESS", "PROXY_BIND_ADDRESS"}}
            config = json.loads(run("--env-file", ".env.example", "config", "--format", "json",
                                    capture=True, environment=example_env))
            assert all(port["host_ip"] == "0.0.0.0" for port in config["services"]["monitor"]["ports"])
            run("config", "--quiet")
            run("up", "--build", "--wait", "--wait-timeout", "120", "-d")
            assert request("/api/health") == {"status": "ok"}
            cli("wait", "--backend", "--timeout", "10")
            report = cli("doctor")
            assert report["healthy"] and report["checks"][0]["state"] == "pass"
            if args.gpu:
                assert report["checks"][1]["state"] == "pass"
            assert cli("status")["readiness"]["state"] == "stopped"
            eventually(lambda: any(e["code"] == "ready" and e["component"] == "backend"
                                   for e in cli("app-logs")["items"]))
            assert cli("app-stats")["available"]
            cli("wait", "--ready", expected=1)
            cli("smoke", expected=1)
            cli("launch", expected=2)
            cli("stats", "--url", "http://127.0.0.1:9", expected=3)
            cli("wait", "--backend", "--timeout", "0.1", "--url", "http://127.0.0.1:9", expected=4)
            assert exec_python("import os; print(os.getuid())") == "10001"
            state = request("/api/launcher/state")
            assert state["binary_valid"] and state["status"]["state"] == "stopped"
            host_path = state["runtime"]["models_host_path"]
            if os.name == "nt":
                assert Path(host_path) == Path(directory), host_path
            else:
                assert host_path == str(Path(directory).resolve()), host_path
            bundled = state["settings"]["llama_server_path"]
            assert request("/api/launcher/flags")["source"] == "help"
            assert "/models/smoke.gguf" in request("/api/browse?path=/models&ext=.gguf")["files"]
            assert request("/api/browse?ext=.gguf")["path"] == "/models"
            assert request("/api/browse?path=/models/smoke.gguf")["path"] == "/models"
            try:
                request("/api/browse?path=C%3A%2FModels")
                raise AssertionError("Container accepted a Windows host path")
            except urllib.error.HTTPError as error:
                assert error.code == 400
                assert "MODELS_DIR" in json.load(error)["error"]
            with urllib.request.urlopen(f"http://127.0.0.1:{env['DASHBOARD_PORT']}/") as response:
                html = response.read().decode()
            import re
            asset = re.search(r'src="([^"]+\.js)"', html)[1]
            with urllib.request.urlopen(f"http://127.0.0.1:{env['DASHBOARD_PORT']}{asset}") as response:
                assert response.status == 200
            source = (ROOT / "tests/fixtures/llama-server-smoke").read_text()
            # Keep the fake executable across Compose container recreation.
            exec_python("from pathlib import Path; p=Path('/data/llama-server-smoke'); "
                        f"p.write_text({source!r}); p.chmod(0o755)")
            request("/api/launcher/settings", {"llama_server_path": "/data/llama-server-smoke"})
            config = {"name": "smoke", "model_path": "/models/smoke.gguf", "port": 8001, "flags": []}
            request("/api/configs", config)
            assert cli("configs", "list")["configs"][0] == config
            assert cli("configs", "show", "smoke") == config
            assert cli("launch", "--config", "smoke", "--wait", "--timeout", "30")["readiness"]["ready"]
            run_id = cli("status")["launcher"]["status"]["run_id"]
            # Real Linux procfs identity must tolerate wall-clock shifts without
            # changing the host clock or the backend's persisted state.
            assert exec_python("import processes, store; r=store.get_running()['identity']; "
                               "assert r['boot_id'] and isinstance(r['start_ticks'], int); "
                               "r['created_at'] -= 1; print(processes.identity_matches(r))") == "True"
            eventually(lambda: request("/health", inference=True)["status"] == "ok")
            assert cli("smoke", "--timeout", "10")["message"]["content"] == "smoke response"
            assert not cli("proxy", "status")["enabled"]
            direct = cli("test-prompt", "--timeout", "10")
            assert direct["route"] == "direct" and direct["message"]["content"] == "smoke response"
            assert direct["request_id"] is None and cli("requests", "list")["items"] == []
            cli("proxy", "smoke", expected=1)
            assert cli("proxy", "settings", "--enabled", "on")["listening"]
            assert request("/health", proxy=True)["status"] == "ok"
            probe = cli("test-prompt", "--timeout", "10")
            assert probe["route"] == "proxy"
            eventually(lambda: cli("requests", "show", probe["request_id"])["state"] == "complete")
            assert "FizzBuzz" in cli("requests", "show", probe["request_id"])["request_text"]
            probe = cli("proxy", "smoke", "--stream", "--timeout", "10")
            assert probe["response"]["choices"][0]["content"] == "smoke response"
            assert probe["first_chunk_seconds"] < probe["elapsed_seconds"] - 0.1
            eventually(lambda: cli("requests", "show", probe["request_id"])["state"] == "complete")
            saved = cli("requests", "show", probe["request_id"])
            assert "Reply with OK" in saved["request_text"] and "smoke response" in saved["response_text"]
            assert cli("proxy", "settings", "--log-responses", "off")["log_responses"] is False
            probe = cli("proxy", "smoke", "--timeout", "10")
            eventually(lambda: cli("requests", "show", probe["request_id"])["state"] == "complete")
            assert cli("requests", "show", probe["request_id"])["response_text"] is None
            assert cli("requests", "list")["items"]
            eventually(lambda: cli("activity", "list", "--source", "monitored")["items"])
            activity = cli("activity", "list", "--limit", "200")
            assert {row["source"] for row in activity["items"]} == {"proxy", "monitored"}
            proxied = cli("activity", "list", "--source", "proxy", "--endpoint", "/v1/chat/completions")
            assert proxied["items"] and all(row["source"] == "proxy" for row in proxied["items"])
            assert all("request_text" not in row and "response_text" not in row for row in activity["items"])
            cli("activity", "list", "--cursor", "invalid", expected=1)
            cli("requests", "clear", expected=2)
            cli("requests", "clear", "--yes")
            assert cli("requests", "list")["items"] == []
            assert cli("activity", "list", "--source", "monitored")["items"]
            assert cli("proxy", "settings", "--enabled", "off")["listening"] is False
            eventually(lambda: cli("app-stats", "--run", run_id)["totals"].get("busy_seconds", 0) > 0)
            eventually(lambda: cli("app-stats", "--run", run_id)["totals"].get("idle_seconds", 0) > 0)
            assert request("/health", inference=True)["status"] == "ok"
            assert cli("stats")["runtime"]["containerized"]
            eventually(lambda: cli("stats")["layer_placement"]["status"] == "available")
            memory = cli("stats")
            assert memory["split_source"] == "log"
            assert memory["split"] == [{"label": "CPU", "bytes": 1024**2, "kind": "cpu"}]
            placement = cli("stats")["layer_placement"]
            assert placement["total_layers"] == 2 and placement["output_device"] == "CPU"
            assert placement["devices"] == [{"label": "CPU", "layers": 2}]
            assert cli("logs", "--tail", "2")["available"]
            assert "waiting for new tasks" not in cli("logs", "--tail", "1000")["content"]
            assert cli("logs", "--runs")["items"][0]["run_id"] == run_id
            assert cli("gaming", "status")["supported"] is False
            assert cli("startup", "status")["supported"] is False
            eventually(lambda: cli("history", "list")["items"])
            assert cli("stop")["status"]["state"] == "stopped"
            assert cli("stats")["layer_placement"]["status"] == "no_model"
            assert exec_python("from pathlib import Path; print(Path('/data/smoke-stopped').read_text())") == "graceful"
            assert cli("launch", "--config-file", "-", "--wait", "--timeout", "30",
                       input=json.dumps(config))["readiness"]["ready"]
            assert cli("restart", "--wait", "--timeout", "30")["readiness"]["ready"]
            eventually(lambda: request("/health", inference=True)["status"] == "ok")
            restarted = cli("status")["readiness"]["run_id"]
            # Both roles load from the same read-only /models mount.
            embedding_config = {"name": "embedding", "model_path": "/models/smoke.gguf", "port": 8081, "flags": []}
            request("/api/configs?role=embeddings", embedding_config)
            request("/api/configs/default?role=embeddings", {"name": "embedding"})
            assert cli("configs", "show", "embedding", "--role", "embeddings")["port"] == 8081
            assert cli("launch", "--config", "embedding", "--role", "embeddings", "--wait", "--timeout", "30")["readiness"]["ready"]
            assert cli("smoke", "--role", "embeddings")["dimensions"] == 3
            assert request("/health", embedding=True)["status"] == "ok"
            embedding_run = cli("status", "--role", "embeddings")["readiness"]["run_id"]
            eventually(lambda: cli("app-stats", "--run", embedding_run)["available"])
            assert cli("app-stats", "--run", embedding_run)["sessions"][0]["role"] == "embeddings"
            eventually(lambda: cli("app-stats", "--run", restarted)["totals"].get("ready_outcomes") == 1)
            assert cli("logs", "--runs", "--role", "embeddings")["items"][0]["run_id"] == embedding_run
            assert cli("logs", "--runs")["items"][0]["run_id"] == restarted
            # Primary restart gives allocations priority and restores the companion.
            cli("restart", "--wait", "--timeout", "30")
            cli("wait", "--ready", "--role", "embeddings", "--timeout", "30")
            assert cli("status", "--role", "embeddings")["readiness"]["run_id"] != embedding_run
            cli("stop")
            assert cli("status", "--role", "embeddings")["readiness"]["state"] == "stopped"
            # Explicit standalone start, bounded fallback, and saved flags unchanged.
            request("/api/launcher/settings?role=embeddings", {"cpu_fallback": True})
            fallback = {**embedding_config, "flags": [{"flag": "--smoke-fail-gpu", "value": ""}]}
            fallback_result = cli("launch", "--role", "embeddings", "--config-file", "-", "--wait", "--timeout", "30", input=json.dumps(fallback))
            assert fallback_result["readiness"]["mode"] == "cpu"
            assert cli("smoke", "--role", "embeddings")["dimensions"] == 3
            cli("stop", "--role", "embeddings")
            request("/api/launcher/settings?role=embeddings", {"cpu_fallback": False, "autostart_after_primary": True})
            cli("launch", "--config", "smoke", "--wait", "--timeout", "30")
            cli("wait", "--ready", "--role", "embeddings", "--timeout", "30")
            restarted = cli("status")["readiness"]["run_id"]
            cli("smoke", "--timeout", "10")
            # No stats/UI request: the new run must already be filterable by model.
            eventually(lambda: any(row["run_id"] == restarted and row["state"] == "complete"
                                   for row in cli("history", "list", "--model", "smoke.gguf")["items"]))
            rows = [row for row in cli("history", "list")["items"] if row["run_id"] == restarted]
            assert [(row["state"], row["generated_tokens"]) for row in rows] == [("complete", 7)]
            exec_python("from pathlib import Path; Path('/data/smoke-stopped').unlink()")
            run("stop")
            assert run("ps", "--all", "--format", "json", capture=True)
            run("up", "--wait", "--wait-timeout", "60", "-d")
            assert exec_python("from pathlib import Path; print(Path('/data/smoke-stopped').read_text())") == "graceful"
            assert cli("status")["launcher"]["status"]["state"] == "stopped"
            assert cli("app-stats", "--since", "7d")["daily"]
            # Opt-in startup must work without a browser or a manual launch.
            request("/api/configs/default", {"name": "smoke"})
            request("/api/launcher/settings", {"autostart_default_model": True})
            # Old verbose logs must not hold the dashboard behind model startup.
            exec_python("from pathlib import Path\n"
                        "for suffix in ('', '.startup'):\n"
                        "    with Path('/data/llama-server.log' + suffix).open('wb') as stream:\n"
                        "        stream.write(b'startup warning from legacy log\\n')\n"
                        "        stream.seek(128 * 1024 * 1024)\n"
                        "        stream.write(b'\\nrecent legacy loader error\\n')\n")
            run("up", "--force-recreate", "--wait", "--wait-timeout", "60", "-d")
            cli("wait", "--backend", "--timeout", "30")
            startup_state = request("/api/launcher/state")
            assert startup_state["autostart_error"] is None, startup_state["autostart_error"]
            assert cli("wait", "--ready", "--timeout", "30")["ready"]
            auto_run = cli("status")["launcher"]["status"]["run_id"]
            assert auto_run and auto_run != restarted
            imported = next(row for row in cli("logs", "--runs")["items"]
                            if row["stop_reason"] == "legacy_import")
            assert imported["gap"] and imported["startup_truncated"]
            imported_content = cli("logs", "--run", imported["run_id"], "--tail", "1000")["content"]
            assert "startup warning from legacy log" in imported_content
            assert "recent legacy loader error" in imported_content and "omitted middle" in imported_content
            assert cli("status")["launcher"]["settings"]["autostart_default_model"] is True
            assert cli("stop")["status"]["state"] == "stopped"
            # Allow several coordinator/poll intervals to expose accidental retries.
            stopped_until = time.monotonic() + 4
            while time.monotonic() < stopped_until:
                assert cli("status")["launcher"]["status"]["state"] == "stopped"
                time.sleep(.25)
            request("/api/launcher/settings", {"autostart_default_model": False})
            # A loader may fail before --log-file is initialized, without even
            # a trailing newline. Both the console and doctor must retain it.
            exec_python("from pathlib import Path; p=Path('/tmp/llama-server-crash'); "
                        "p.write_text('#!/opt/venv/bin/python\\nimport sys\\nsys.stderr.write(\"early loader fault\")\\nsys.exit(7)\\n'); p.chmod(0o755)")
            request("/api/launcher/settings", {"llama_server_path": "/tmp/llama-server-crash"})
            cli("launch", "--config", "smoke")
            eventually(lambda: cli("status")["launcher"]["status"]["state"] == "exited")
            assert "early loader fault" in cli("logs")["content"]
            assert "code 7" in cli("logs")["content"]
            past = cli("logs", "--runs")["items"]
            assert any(item["stop_reason"] == "container_shutdown" for item in past)
            assert cli("logs", "--run", run_id)["available"]
            cli("doctor", expected=1)
            cli("wait", "--ready", expected=1)
            request("/api/launcher/settings", {"llama_server_path": bundled})
            run("up", "--force-recreate", "--wait", "--wait-timeout", "60", "-d")
            assert request("/api/launcher/state")["binary_valid"]
            assert cli("configs", "list")["configs"][0]["name"] == "smoke"
            assert cli("history", "list")["items"]
            assert cli("status")["launcher"]["status"]["state"] == "stopped"
            print("Container smoke passed: bundled CLI, exit codes, readiness, inference, telemetry, logs, history, lifecycle, persistence, graceful shutdown.")
        finally:
            run("logs", "--tail", "40")
            run("down", "--volumes", "--remove-orphans")


if __name__ == "__main__":
    main()
