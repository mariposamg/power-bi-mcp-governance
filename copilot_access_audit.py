"""List the Copilot / MCP access state of every semantic model you can manage,
then apply explicit choices from a CSV file.

    export POWERBI_TOKEN=$(az account get-access-token \
        --resource https://analysis.windows.net/powerbi/api --query accessToken -o tsv)
    python copilot_access_audit.py audit --out models.csv
    # fill the "decision" column with Enabled or Disabled, then:
    python copilot_access_audit.py apply models.csv          # dry run
    python copilot_access_audit.py apply models.csv --yes    # writes

The API returns the setting only for models on which the caller has Write
permission. Other models are reported as "NotReadable".
"""
from __future__ import annotations

import argparse
import csv
import os
import re
import sys
import time

import requests

API = "https://api.powerbi.com/v1.0/myorg"
FIELDS = ["workspace", "model", "state", "flag", "decision", "workspaceId", "modelId"]
SUSPECT = re.compile(r"(?<![a-z])(dev|test|tmp|temp|copy|copie|old|backup|poc)(?![a-z])", re.I)


def call(session, method, url, **kw):
    while True:
        r = session.request(method, url, timeout=30, **kw)
        if r.status_code != 429:
            r.raise_for_status()
            return r
        time.sleep(int(r.headers.get("Retry-After", "30")))


def workspaces(session, page=1000):
    skip = 0
    while True:
        rows = call(session, "GET", f"{API}/groups?$top={page}&$skip={skip}").json()["value"]
        yield from rows
        if len(rows) < page:
            return
        skip += page


def audit(session):
    rows = []
    for ws in workspaces(session):
        base = f"{API}/groups/{ws['id']}/datasets"
        for ds in call(session, "GET", base).json()["value"]:
            # copilotSettings is not in the list call: read each model.
            detail = call(session, "GET", f"{base}/{ds['id']}").json()
            state = (detail.get("copilotSettings") or {}).get("allowCopilotForReaders", "NotReadable")
            suspect = SUSPECT.search(f"{ws['name']} {ds['name']}")
            rows.append({
                "workspace": ws["name"], "model": ds["name"], "state": state,
                "flag": "review" if suspect and state in ("Default", "Enabled") else "",
                "decision": "", "workspaceId": ws["id"], "modelId": ds["id"],
            })
    return rows


def apply(session, rows, write=False):
    """Return the changes. Nothing is sent unless write=True."""
    todo = [r for r in rows if r["decision"].strip()]
    for r in todo:  # validate everything before the first write
        if r["decision"].strip() not in ("Enabled", "Disabled"):
            raise ValueError(f"{r['model']}: decision must be Enabled or Disabled, got {r['decision']!r}")
    todo = [r for r in todo if r["decision"].strip() != r["state"]]
    if write:
        for r in todo:
            call(session, "PATCH", f"{API}/datasets/{r['modelId']}",
                 json={"copilotSettings": {"allowCopilotForReaders": r["decision"].strip()}})
    return todo


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("audit")
    a.add_argument("--out", default="models.csv")
    b = sub.add_parser("apply")
    b.add_argument("csv")
    b.add_argument("--yes", action="store_true", help="write the changes")
    args = p.parse_args(argv)
    token = os.environ.get("POWERBI_TOKEN")
    if not token:
        print("Set POWERBI_TOKEN (see the module docstring).", file=sys.stderr)
        return 2
    session = requests.Session()
    session.headers["Authorization"] = f"Bearer {token}"

    if args.cmd == "audit":
        rows = audit(session)
        with open(args.out, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.DictWriter(fh, FIELDS)
            w.writeheader()
            w.writerows(rows)
        for s in ("Default", "Enabled", "Disabled", "NotReadable"):
            print(f"{s:12} {sum(r['state'] == s for r in rows)}")
        print(f"To review    {sum(bool(r['flag']) for r in rows)}")
    else:
        with open(args.csv, newline="", encoding="utf-8-sig") as fh:
            changes = apply(session, list(csv.DictReader(fh)), write=args.yes)
        for r in changes:
            print(f"{r['workspace']} / {r['model']}: {r['state']} -> {r['decision'].strip()}")
        print(f"{len(changes)} change(s) {'applied' if args.yes else 'planned, nothing written (add --yes)'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
