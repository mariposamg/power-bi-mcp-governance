import csv
import json
import pathlib
import sys

import pytest
import requests

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import copilot_access_audit as m

MODELS = {
    "w1": [("a", "Finance", "Default"), ("b", "Finance copy", "Default"), ("c", "Sales", "Enabled")],
    "w2": [("d", "Sales", "Disabled"), ("e", "Shared HR", None)],
}
NAMES = {"w1": "BI Prod", "w2": "BI Dev"}


class Resp:
    def __init__(self, body=None, status=200, headers=None):
        self.body, self.status_code, self.headers = body, status, headers or {}

    def json(self):
        return self.body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(self.status_code)


class Session:
    """Mimics the documented API: no copilotSettings in lists or without Write."""

    def __init__(self, throttle=0):
        self.headers, self.patches, self.throttle = {}, [], throttle

    def request(self, method, url, timeout=None, json=None):
        if self.throttle:
            self.throttle -= 1
            return Resp(status=429, headers={"Retry-After": "1"})
        if method == "PATCH":
            self.patches.append((url, json))
            return Resp({})
        path = url.removeprefix(m.API)
        if path.startswith("/groups?"):
            top, skip = (int(x.split("=")[1]) for x in path.split("?")[1].split("&"))
            return Resp({"value": [{"id": i, "name": n} for i, n in NAMES.items()][skip:skip + top]})
        parts = path.strip("/").split("/")
        if len(parts) == 3:
            return Resp({"value": [{"id": i, "name": n} for i, n, _ in MODELS[parts[1]]]})
        i, n, state = next(x for x in MODELS[parts[1]] if x[0] == parts[3])
        body = {"id": i, "name": n}
        if state:
            body["copilotSettings"] = {"allowCopilotForReaders": state}
        return Resp(body)


def test_states_and_flags():
    rows = {r["modelId"]: r for r in m.audit(Session())}
    assert [rows[k]["state"] for k in "abcde"] == ["Default", "Default", "Enabled", "Disabled", "NotReadable"]
    assert [rows[k]["flag"] for k in "abcde"] == ["", "review", "", "", ""]


def test_workspace_paging():
    assert [w["id"] for w in m.workspaces(Session(), page=1)] == ["w1", "w2"]


def test_429_is_retried(monkeypatch):
    waits = []
    monkeypatch.setattr(m.time, "sleep", waits.append)
    assert len(m.audit(Session(throttle=2))) == 5 and waits == [1, 1]


def test_names_are_matched_as_words():
    assert m.SUSPECT.search("Sales_DEV") and m.SUSPECT.search("Finance (copy)")
    assert not m.SUSPECT.search("Device latest contest")


def test_apply_is_dry_by_default_and_skips_no_ops():
    rows = m.audit(Session())
    for r, d in zip(rows, ["Enabled", "Disabled", "Enabled", "", ""]):
        r["decision"] = d
    s = Session()
    assert [r["modelId"] for r in m.apply(s, rows)] == ["a", "b"] and s.patches == []
    m.apply(s, rows, write=True)
    assert s.patches[1] == (f"{m.API}/datasets/b", {"copilotSettings": {"allowCopilotForReaders": "Disabled"}})


def test_bad_decision_stops_before_any_write():
    rows = m.audit(Session())
    rows[0]["decision"], rows[1]["decision"] = "Enabled", "Default"
    s = Session()
    with pytest.raises(ValueError):
        m.apply(s, rows, write=True)
    assert s.patches == []


def test_cli_round_trip(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("POWERBI_TOKEN", "t")
    monkeypatch.setattr(m.requests, "Session", Session)
    f = tmp_path / "models.csv"
    assert m.main(["audit", "--out", str(f)]) == 0
    rows = list(csv.DictReader(f.open(encoding="utf-8-sig")))
    rows[1]["decision"] = "Disabled"
    with f.open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, m.FIELDS); w.writeheader(); w.writerows(rows)
    assert m.main(["apply", str(f)]) == 0
    out = capsys.readouterr().out
    print(out)
    assert "BI Prod / Finance copy: Default -> Disabled" in out and "nothing written" in out
