"""Read local Lingtu CLI authorization and product balances."""

from site_config import SITE
import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


SETUP = (
    Path(__file__).resolve().parents[1]
    / ".agents/skills/lingtu-content-inspiration/scripts/setup_cli.py"
)
PRODUCTS = ("create", "lingtuai", "audio", "link2")
PRODUCT_STATES = {
    "verified": "authorized",
    "identity_unavailable": "authorized",
    "unconfigured": "unauthorized",
    "authentication_required": "expired",
}
BALANCE_STATES = {
    "ready": "ready",
    "unselected": "workspace_required",
    "invalid_selection": "workspace_required",
    "missing_scope": "permission_required",
    "unauthorized": "permission_required",
    "authorization_required": "permission_required",
}
UNITS = {"create": "算力", "lingtuai": "点", "audio": "算力", "link2": "积分"}


def run_json(command):
    try:
        result = subprocess.run(command, capture_output=True, timeout=7)
        payload = json.loads(result.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return {}
    return payload if isinstance(payload, dict) else {}


def cli_data(cli, *args):
    return result_data(cli_result(cli, *args))


def cli_result(cli, *args):
    return run_json([cli, *args, "--env", SITE, "--request-timeout", "4s", "--json"])


def result_data(payload):
    data = payload.get("data")
    return data if payload.get("ok") is True and isinstance(data, dict) else {}


def balance_overview(cli):
    products = cli_data(cli, "balance", "--all").get("products")
    if not isinstance(products, list):
        return {}
    return {
        product["system"]: product
        for product in products
        if isinstance(product, dict) and product.get("system") in PRODUCTS
    }


def checked_cli(command=("auth", "status")):
    check = run_json([
        sys.executable, str(SETUP), "--check", "--capability", "inspiration",
        "--require-command", *command, "--json",
    ])
    state = check.get("state")
    if state in ("missing", "upgrade_required"):
        return state, None
    cli = check.get("cli")
    if state != "ready" or not isinstance(cli, str) or not Path(cli).is_absolute():
        return "unavailable", None
    return "ready", cli


def read_cli_status():
    state, cli = checked_cli()
    if cli is None:
        return {"state": state}

    auth_command = ("auth", "status", "--system", "create")
    auth = cli_data(cli, *auth_command)
    if auth.get("configured") is False:
        return {"state": "signed_out"}
    auth = cli_data(cli, *auth_command, "--verify")
    if auth.get("verified") is not True:
        return {"state": "unverified"}

    status = {"state": "signed_in"}
    account_id = auth.get("accountId")
    if type(account_id) is int and account_id > 0:
        status["accountId"] = str(account_id)
    overview = balance_overview(cli).get("create", {})
    nickname = overview.get("account_name")
    if overview.get("state") == "verified" and isinstance(nickname, str) and nickname.strip():
        status["nickname"] = nickname.strip()[:120]

    name = overview.get("workspace_name")
    if not isinstance(name, str) or not name.strip():
        workspace = cli_data(cli, "workspace", "current").get("workspace")
        name = workspace.get("name") if isinstance(workspace, dict) else None
    if isinstance(name, str) and name.strip():
        status["workspace"] = name.strip()[:120]
    return status


def verify_authorization(cli, system):
    command = ("auth", "status", "--system", system)
    auth = cli_data(cli, *command)
    if auth.get("configured") is False:
        return "unauthorized"
    if auth.get("configured") is not True:
        return "unavailable"
    result = cli_result(cli, *command, "--verify")
    if result_data(result).get("verified") is True:
        return "authorized"
    error = result.get("error")
    if isinstance(error, dict) and error.get("type") in ("authentication", "authorization"):
        return "expired"
    return "unavailable"


def amount(value):
    if type(value) is int:
        value = str(value)
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,30}(?:\.[0-9]{1,12})?", value):
        return value
    return None


def public_product(system, overview, state):
    row = {"system": system, "state": state}
    if state != "authorized":
        return row

    for source, target in (("account_name", "account"), ("workspace_name", "workspace")):
        value = overview.get(source)
        if isinstance(value, str) and value.strip():
            row[target] = value.strip()[:120]

    balance = BALANCE_STATES.get(overview.get("balance_state"), "unavailable")
    row["balanceState"] = balance
    if balance == "ready":
        available = amount(overview.get("points" if system == "link2" else "available"))
        if available is None:
            row["balanceState"] = "unavailable"
        else:
            row.update(available=available, unit=UNITS.get(system, ""))
        frozen = amount(overview.get("frozen"))
        if frozen is not None and available is not None:
            row["frozen"] = frozen

    shared = overview.get("shared_credits")
    if system == "link2" and isinstance(shared, dict):
        if shared.get("status") == "unauthorized":
            row["sharedState"] = "permission_required"
        elif shared.get("status") == "authorized":
            units = shared.get("availableUnits")
            if isinstance(units, str) and re.fullmatch(r"[0-9]{1,30}", units):
                row["sharedAvailable"] = f"{units[:-1] or '0'}.{units[-1]}"
    return row


def read_cli_authorizations():
    state, cli = checked_cli()
    overview, verified = {}, {}
    if cli is not None:
        with ThreadPoolExecutor(max_workers=len(PRODUCTS)) as executor:
            overview = balance_overview(cli)
            pending = {
                system: executor.submit(verify_authorization, cli, system)
                for system in PRODUCTS
                if overview.get(system, {}).get("state") not in PRODUCT_STATES
            }
            verified = {system: future.result() for system, future in pending.items()}

    rows = []
    for system in PRODUCTS:
        product = overview.get(system, {})
        product_state = PRODUCT_STATES.get(product.get("state"), verified.get(system, "unavailable"))
        rows.append(public_product(system, product, product_state))
    return {"state": state, "products": rows}


def delivery_rows(data):
    rows = data.get("deliveries")
    if not isinstance(rows, list):
        return None
    result = []
    for row in rows:
        if (not isinstance(row, dict)
                or row.get("state") not in ("offered", "working", "revision")
                or type(row.get("platform")) is not bool
                or type(row.get("position")) is not int or row["position"] < 1
                or not isinstance(row.get("projectId"), str)
                or not re.fullmatch("[a-z0-9]{12}", row["projectId"])
                or not all(isinstance(row.get(k), str) and row[k] for k in ("product", "code"))):
            return None
        result.append({k: row[k] for k in ("projectId", "position", "product", "code", "state", "platform")})
        if row["state"] == "revision" and isinstance(row.get("feedback"), str) and row["feedback"].strip():
            result[-1]["feedback"] = row["feedback"].strip()
        if (isinstance(row.get("id"), str) and re.fullmatch("[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", row["id"])
                and type(row.get("version")) is int and row["version"] > 0
                and type(row.get("accountId")) is int and row["accountId"] == data.get("accountId")):
            result[-1].update(id=row["id"], version=row["version"], accountId=row["accountId"])
    return result


def cover_directions(item):
    result = {}
    language = item.get("coverLanguage")
    if isinstance(language, str) and language.strip() and len(language) <= 64 and language.isprintable():
        result["coverLanguage"] = language.strip()
    values = item.get("coverDirections")
    if isinstance(values, list) and 0 < len(values) <= 10 and all(
        isinstance(v, str) and v.strip() and len(v) <= 200 for v in values
    ):
        result["coverDirections"] = values
    return result


def read_creator_hall(page, *, development_cli=None):
    command = ("inspiration", "hall")
    if development_cli:
        state, cli = "ready", development_cli
    else:
        state, cli = checked_cli(command)
    if cli is None:
        return {"state": state}
    unavailable = {"state": "unavailable"}
    try:
        result = subprocess.run(
            [cli, *command, "--page", str(page), *(["--env", "development"] if development_cli else []), "--request-timeout", "12s", "--json"],
            capture_output=True, timeout=15,
        )
        payload = json.loads(result.stderr if result.returncode else result.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return unavailable
    if not isinstance(payload, dict):
        return unavailable
    if result.returncode:
        error = payload.get("error")
        if isinstance(error, dict) and error.get("type") == "authentication":
            return {"state": "signed_out"}
        return unavailable
    data = result_data(payload)
    state = data.get("state")
    if state in ("apply", "pending", "rejected"):
        return {"state": state}
    if state != "enabled" or not isinstance(data.get("items"), list):
        return unavailable
    items = []
    for item in data["items"]:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str) or type(item.get("suggestedCount")) is not int:
            return unavailable
        if not isinstance(item.get("id"), str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,191}", item["id"]):
            return unavailable
        summary = {"id": item["id"], "name": item["name"], "suggestedCount": item["suggestedCount"]}
        for field in ("description", "sellingPoints"):
            if isinstance(item.get(field), str):
                summary[field] = item[field]
        for field in ("imageCount", "coverCount"):
            if type(item.get(field)) is int and item[field] >= 0:
                summary[field] = item[field]
        summary.update(cover_directions(item))
        items.append(summary)
    if type(data.get("accountId")) is not int or data["accountId"] <= 0:
        return {"state": "upgrade_required"}
    result = {"state": state, "items": items, "accountId": data["accountId"], "hasMore": data.get("hasMore") is True}
    if isinstance(data.get("directionProducts"), list):
        result["directionProducts"] = [
            {"id": p["id"], "name": p["name"], **directions}
            for p in data["directionProducts"]
            if isinstance(p, dict) and isinstance(p.get("name"), str)
            and isinstance(p.get("id"), str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,191}", p["id"])
            and (directions := cover_directions(p))
        ]
    deliveries = delivery_rows(data)
    if deliveries is not None:
        result["deliveries"] = deliveries
    for field in ("tier", "submittedCount", "acceptedCount", "submissionLimit"):
        if type(data.get(field)) is int and data[field] >= 0:
            result[field] = data[field]
    if "productLimit" in data and (data["productLimit"] is None or (type(data["productLimit"]) is int and data["productLimit"] >= 0)):
        result["productLimit"] = data["productLimit"]
    if isinstance(data.get("productStats"), dict):
        stats = {}
        for pid, entry in data["productStats"].items():
            if not isinstance(pid, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,191}", pid) or not isinstance(entry, dict):
                continue
            submitted = entry.get("submitted")
            selected = entry.get("selected")
            if type(submitted) is int and submitted >= 0 and type(selected) is int and selected >= 0:
                stats[pid] = {"submitted": submitted, "selected": selected}
        if stats:
            result["productStats"] = stats
    return result
