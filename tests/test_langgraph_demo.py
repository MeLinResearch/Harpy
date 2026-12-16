import json
import os
import subprocess
import sys

import pytest

pytest.importorskip("langgraph", exc_type=ModuleNotFoundError)


def test_offline_demo(tmp_path):
    guard = tmp_path / "sitecustomize.py"
    guard.write_text(
        "import os, sys\ndef block(event, args):\n"
        "    if event in ('socket.connect', 'socket.getaddrinfo', 'socket.sendto'):\n"
        "        os._exit(92)\nsys.addaudithook(block)\n"
    )
    env = {k: v for k, v in os.environ.items() if not k.endswith(("API_KEY", "AUTH_TOKEN"))}
    env.update(PYTHONPATH=str(tmp_path), LANGSMITH_TRACING="true", LANGCHAIN_TRACING_V2="true")

    def run(*args):
        return subprocess.run(args, env=env, check=False).returncode

    for name in ("one", "two"):
        out = tmp_path / name
        cmd = (sys.executable, "examples/langgraph_demo.py", "--out", str(out))
        assert run(*cmd) == 0
        assert run("harpy", "verify", "--manifest", out / "manifest.json") == 0
        assert run(*cmd) != 0
        cases = json.loads((out / "attribution.json").read_text())["cases"]
        assert cases[0]["status"] == "clean" and cases[0]["attribution"] is None
        assert cases[1]["detected_claim"] == "c003"
        assert cases[1]["attribution"] == dict(
            status="TRACED", origin_agent_id="transform", origin_claim_id="c002", hops=1
        )
    for path in (
        "corpus/observations.jsonl",
        "corpus/labels.jsonl",
        "corpus/dataset.json",
        "attribution.json",
    ):
        assert (tmp_path / "one" / path).read_bytes() == (out / path).read_bytes()
    (out / "attribution.json").write_text("{}")
    assert run("harpy", "verify", "--manifest", out / "manifest.json") != 0
