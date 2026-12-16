import pbi_mcp_audit as m


class FakeResp:
    def __init__(self, status, body=None, headers=None):
        self.status_code, self._body, self.headers = status, body or {}, headers or {}

    def json(self):
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


class FakeSession:
    def __init__(self, responses):
        self.responses, self.calls = list(responses), []

    def get(self, url, headers=None, timeout=None):
        self.calls.append(url)
        return self.responses.pop(0)


MCP = {"settingName": "X", "title": "Users can use the Power BI Model Context Protocol server endpoint (preview)", "enabled": True}
SP = {"title": "Service principals can call Fabric public APIs", "enabled": True,
      "enabledSecurityGroups": [{"graphId": "g1", "name": "SP-Automation"}]}
XMLA = {"title": "Allow XMLA endpoints and Analyze in Excel with on-premises semantic models", "enabled": True}


def test_pagination_and_429(monkeypatch):
    monkeypatch.setattr(m.time, "sleep", lambda s: None)
    sess = FakeSession([
        FakeResp(429, headers={"Retry-After": "1"}),
        FakeResp(200, {"value": [MCP], "continuationUri": "https://next"}),
        FakeResp(200, {"value": [SP, XMLA]}),
    ])
    out = m.fetch_settings("t", sess)
    assert len(out) == 3 and sess.calls == [m.API, m.API, "https://next"]


def test_scope_states():
    assert m.scope_of({"enabled": False}) == "Disabled for the entire organization"
    assert m.scope_of({"enabled": True}) == "Enabled for the entire organization"
    assert m.scope_of(SP) == "Enabled for SP-Automation"
    assert "except Interns" in m.scope_of({"enabled": True, "excludedSecurityGroups": [{"name": "Interns"}]})


def test_findings_tenant_wide():
    r = m.audit([MCP, SP, XMLA])
    text = " ".join(r["findings"])
    assert "whole tenant" in text and "RLS is not enforced" in text and "XMLA" in text and "Fabric IQ" in text
    assert r["settings"]["copilot_aoai"] is None


def test_findings_scoped_and_missing():
    scoped = dict(MCP, enabledSecurityGroups=[{"name": "BI-Builders"}])
    assert not any("whole tenant" in f for f in m.audit([scoped])["findings"])
    assert any("not returned" in f for f in m.audit([])["findings"])


def test_cli_without_token(monkeypatch, capsys):
    monkeypatch.delenv("FABRIC_TOKEN", raising=False)
    assert m.main([]) == 2
