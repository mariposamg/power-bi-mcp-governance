"""Snapshot the Fabric tenant settings that decide what AI assistants can do
with Power BI semantic models over MCP, before the 15 January 2027 default change.

Usage:
    export FABRIC_TOKEN=$(az account get-access-token \
        --resource https://api.fabric.microsoft.com --query accessToken -o tsv)
    python pbi_mcp_audit.py --out snapshot.json

The caller must be a Fabric administrator (or a service principal allowed to
call read-only admin APIs). Scope: Tenant.Read.All.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone

import requests

API = "https://api.fabric.microsoft.com/v1/admin/tenantsettings"

# Matched on the title shown in the admin portal, because Microsoft does not
# document the internal settingName of every switch. Titles are matched
# case-insensitively on a stable fragment ("(preview)" suffixes come and go).
WATCHED = {
    "mcp_endpoint": "model context protocol server endpoint",
    "sp_public_apis": "service principals can call fabric public apis",
    "xmla": "allow xmla endpoints",
    "copilot_aoai": "users can use copilot and other features powered by azure openai",
    "execute_queries_api": "semantic model execute queries rest api",
}


def fetch_settings(token: str, session: requests.Session | None = None) -> list[dict]:
    """Return every tenant setting, following continuation tokens and 429s."""
    s = session or requests.Session()
    headers = {"Authorization": f"Bearer {token}"}
    url, out = API, []
    while url:
        r = s.get(url, headers=headers, timeout=30)
        if r.status_code == 429:
            time.sleep(int(r.headers.get("Retry-After", "10")))
            continue
        r.raise_for_status()
        body = r.json()
        out.extend(body.get("value", []))
        url = body.get("continuationUri")
    return out


def scope_of(setting: dict) -> str:
    """Human-readable scope, mirroring the admin portal's states."""
    if not setting.get("enabled"):
        return "Disabled for the entire organization"
    inc = [g.get("name", g.get("graphId")) for g in setting.get("enabledSecurityGroups") or []]
    exc = [g.get("name", g.get("graphId")) for g in setting.get("excludedSecurityGroups") or []]
    if inc and exc:
        return f"Enabled for {', '.join(inc)} except {', '.join(exc)}"
    if inc:
        return f"Enabled for {', '.join(inc)}"
    if exc:
        return f"Enabled for the entire organization except {', '.join(exc)}"
    return "Enabled for the entire organization"


def audit(settings: list[dict]) -> dict:
    found: dict[str, dict | None] = {k: None for k in WATCHED}
    for st in settings:
        title = (st.get("title") or "").lower()
        for key, fragment in WATCHED.items():
            if fragment in title and found[key] is None:
                found[key] = st

    findings = []
    mcp = found["mcp_endpoint"]
    if mcp is None:
        findings.append("MCP endpoint setting not returned by the API: check the admin portal manually.")
    elif mcp.get("enabled") and not mcp.get("enabledSecurityGroups"):
        findings.append(
            "Hosted Power BI MCP endpoints are open to the whole tenant. "
            "Decide whether that is intended before 15 Jan 2027, or scope it to a security group."
        )
    if mcp and mcp.get("enabled") and found["sp_public_apis"] and found["sp_public_apis"].get("enabled"):
        findings.append(
            "Service principals can reach the MCP endpoint. RLS is not enforced for service "
            "principal queries: review which apps hold Build permission on RLS-protected models."
        )
    if found["xmla"] and found["xmla"].get("enabled"):
        findings.append(
            "XMLA endpoints are enabled: the local Power BI Authoring MCP server works whatever "
            "the MCP tenant setting says."
        )
    findings.append(
        "Fabric IQ MCP (read-only, GA) is not controlled by the MCP tenant setting. "
        "Govern it with Entra user consent for Item.Read.All / Item.Execute.All and the "
        "per-model 'Copilot and Microsoft's MCP tools' setting."
    )

    return {
        "captured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "settings": {
            k: None if v is None else {
                "title": v.get("title"),
                "settingName": v.get("settingName"),
                "scope": scope_of(v),
                "raw": v,
            }
            for k, v in found.items()
        },
        "findings": findings,
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--out", help="write the JSON snapshot to this file")
    args = p.parse_args(argv)
    token = os.environ.get("FABRIC_TOKEN")
    if not token:
        print("Set FABRIC_TOKEN (see the module docstring).", file=sys.stderr)
        return 2
    report = audit(fetch_settings(token))
    for key, s in report["settings"].items():
        print(f"{key:20} {'(not found)' if s is None else s['scope']}")
    print("\nFindings:")
    for f in report["findings"]:
        print(f" - {f}")
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
