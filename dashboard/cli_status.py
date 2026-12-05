"""Read the local Lingtu CLI and its sign-in status for the header."""

import json
import subprocess
import sys
from pathlib import Path


SETUP = (
    Path(__file__).resolve().parents[1]
    / ".agents/skills/lingtu-content-inspiration/scripts/setup_cli.py"
)


def run_json(command):
    try:
        result = subprocess.run(command, capture_output=True, timeout=7)
        payload = json.loads(result.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return {}
    return payload if isinstance(payload, dict) else {}


def cli_data(cli, *args):
    payload = run_json([cli, *args, "--request-timeout", "4s", "--json"])
    data = payload.get("data")
    return data if payload.get("ok") is True and isinstance(data, dict) else {}


def read_cli_status():
    check = run_json([
        sys.executable, str(SETUP), "--check", "--capability", "inspiration",
        "--require-command", "auth", "status", "--json",
    ])
    state = check.get("state")
    if state == "missing":
        return {"state": "missing"}
    if state == "upgrade_required":
        return {"state": "upgrade_required"}
    cli = check.get("cli")
    if state != "ready" or not isinstance(cli, str) or not Path(cli).is_absolute():
        return {"state": "unavailable"}

    auth_command = ("auth", "status", "--system", "create")
    auth = cli_data(cli, *auth_command)
    if auth.get("configured") is False:
        return {"state": "signed_out"}
    auth = cli_data(cli, *auth_command, "--verify")
    if auth.get("verified") is not True:
        return {"state": "unverified"}

    return {"state": "signed_in"}
