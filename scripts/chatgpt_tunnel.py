"""Run from the project root with Python. Only the temporary gateway is public."""

import csv
import json
import os
import re
import secrets
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
URL_FILE = ROOT / ".venv" / "chatgpt-mcp-url.txt"
TUNNEL = "sfda-test-tunnel"
GATEWAY = "sfda-test-gateway"
LABEL = "sfda.temporary-chatgpt=true"


def docker(*args, env=None):
    result = subprocess.run(
        ["docker", *args],
        check=False,
        cwd=ROOT,
        env=env,
        encoding="utf-8",
        errors="replace",
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    if result.returncode:
        raise SystemExit(result.stdout[-600:])
    return result.stdout.strip()


def stop():
    ids = docker("ps", "-q", "--filter", f"label={LABEL}").split()
    if ids:
        docker("stop", *ids)
    URL_FILE.unlink(missing_ok=True)


def check_session(client, url):
    def rpc(method, params, number=None):
        payload = {"jsonrpc": "2.0", "method": method, "params": params}
        if number is not None:
            payload["id"] = number
        response = client.post(url, json=payload).raise_for_status()
        if number is not None:
            return response.json()["result"]

    init = rpc(
        "initialize",
        {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "sfda-check", "version": "1"},
        },
        1,
    )
    client.headers["MCP-Protocol-Version"] = init["protocolVersion"]
    rpc("notifications/initialized", {})
    names = {item["name"] for item in rpc("tools/list", {}, 2)["tools"]}
    if not {"execute_readonly_sql", "rank_manufacturers", "query_csv"} <= names:
        raise ValueError("Required tools missing")
    result = rpc(
        "tools/call",
        {
            "name": "execute_readonly_sql",
            "arguments": {
                "sql_query": "SELECT count(*) AS records FROM latest_drugs",
                "filename": "connection_check.csv",
            },
        },
        3,
    )["structuredContent"]
    link = result["download_url"]
    if not link.startswith(url.rsplit("/", 2)[0] + "/csv/"):
        raise ValueError("Incorrect download host")
    response = client.get(link, headers={"Accept": "text/csv"}).raise_for_status()
    rows = list(csv.reader(response.content.decode("utf-8-sig").splitlines()))
    if len(rows) != 2 or rows[0] != ["records"] or int(rows[1][0]) <= 0:
        raise ValueError("Invalid CSV")
    print(f"SQL and CSV verified ({rows[1][0]} records).")
    return len(names)


def verify(url):
    for attempt in range(3):
        try:
            with httpx.Client(
                timeout=40, headers={"Accept": "application/json, text/event-stream"}
            ) as client:
                return check_session(client, url)
        except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError) as error:
            print("Public check failed:", type(error).__name__, flush=True)
            if attempt < 2:
                time.sleep(2)
    raise SystemExit("Public MCP or CSV check failed. Check Docker and network access.")


def start():
    docker("compose", "up", "-d", "--wait", "dbt-mcp")
    container = docker("compose", "ps", "-q", "dbt-mcp")
    network = next(
        iter(
            json.loads(
                docker(
                    "inspect",
                    "--format",
                    "{{json .NetworkSettings.Networks}}",
                    container,
                )
            )
        )
    )
    image = docker("inspect", "--format", "{{.Image}}", container)
    common = ("run", "-d", "--rm", "--label", LABEL, "--network", network)
    docker("build", "-t", "sfda-test-ssh", "-f", "scripts/tunnel.Dockerfile", "scripts")
    stop()
    started = int(time.time())
    try:
        docker(
            *common, "--name", TUNNEL, "--init", "--cap-drop", "ALL", "sfda-test-ssh"
        )
        for _ in range(25):
            match = re.search(
                r"https://[a-z0-9-]+\.free\.pinggy\.net\b", docker("logs", TUNNEL)
            )
            if match:
                break
            time.sleep(1)
        else:
            raise SystemExit("Pinggy did not issue a URL.")
        base = match.group()
        key = secrets.token_urlsafe(36)
        expires = started + 3600
        gateway = Path(__file__).with_name("chatgpt_gateway.py").resolve()
        docker(
            *common,
            "--name",
            GATEWAY,
            "--init",
            "--read-only",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--env",
            "PUBLIC_BASE",
            "--env",
            "TEST_KEY",
            "--env",
            "EXPIRES_AT",
            "--mount",
            f"type=bind,source={gateway},target=/app/gateway.py,readonly",
            image,
            "python",
            "gateway.py",
            env=dict(
                os.environ, PUBLIC_BASE=base, TEST_KEY=key, EXPIRES_AT=str(expires)
            ),
        )
        url = f"{base}/{key}/mcp"
        count = verify(url)
        URL_FILE.parent.mkdir(exist_ok=True)
        URL_FILE.write_text(url, encoding="ascii")
        print(
            f"Verified {count} tools. Access expires at {datetime.fromtimestamp(expires):%H:%M} local time."
        )
        print(f"Private URL saved to {URL_FILE}")
    except BaseException:
        stop()
        raise


if __name__ == "__main__":
    if sys.argv[1:] == ["start"]:
        start()
    elif sys.argv[1:] == ["status"]:
        if not URL_FILE.exists():
            raise SystemExit("No saved endpoint. Run start.")
        url = URL_FILE.read_text(encoding="ascii").strip()
        if not re.fullmatch(
            r"https://[a-z0-9-]+\.free\.pinggy\.net/[A-Za-z0-9_-]{48}/mcp", url
        ):
            raise SystemExit("No valid saved endpoint. Run start.")
        print(f"Online. Verified {verify(url)} tools.")
    elif sys.argv[1:] == ["stop"]:
        stop()
    else:
        raise SystemExit("Use start, status or stop.")
