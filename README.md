# power-bi-mcp-governance

Snapshot the Microsoft Fabric tenant settings that decide what AI assistants can do with Power BI semantic models over MCP (Model Context Protocol), before the tenant setting **Users can use the Power BI Model Context Protocol server endpoint** turns on by default (rollout early to mid January 2027, act by 15 January 2027, Message Center MC1579698).

Companion code for the article [Power BI MCP Is Here: What It Brings to the Business, and What Admins Must Decide by 15 January](https://amgueye.dev/posts/power-bi-mcp-business-value-admin-guide/) on amgueye.dev.

## What it checks

| Key | Tenant setting (matched on the admin portal title) | Why it matters |
|---|---|---|
| `mcp_endpoint` | Users can use the Power BI Model Context Protocol server endpoint | Governs the hosted Power BI MCP endpoints (authoring and consumption) |
| `sp_public_apis` | Service principals can call Fabric public APIs | Lets service principals reach the MCP endpoint. RLS isn't enforced for service principal queries |
| `xmla` | Allow XMLA endpoints and Analyze in Excel with on-premises semantic models | The local Power BI Authoring MCP server connects through XMLA, whatever the MCP setting says |
| `copilot_aoai` | Users can use Copilot and other features powered by Azure OpenAI | Context for Copilot-based tools |
| `execute_queries_api` | Semantic Model Execute Queries REST API | Context for DAX-over-REST access |

Settings are matched on their title, because Microsoft doesn't document every internal `settingName`, and the "(preview)" suffix comes and goes.

The script always adds one reminder: **Fabric IQ MCP** (read-only, GA) is not controlled by the MCP tenant setting. It is governed by Microsoft Entra user consent for `Item.Read.All` / `Item.Execute.All` and by the per-model setting "Copilot and Microsoft's MCP tools".

## Usage

Requires Python 3.10+ and a Fabric administrator account (or a service principal allowed to call read-only admin APIs, scope `Tenant.Read.All`).

```bash
pip install -r requirements.txt
export FABRIC_TOKEN=$(az account get-access-token \
  --resource https://api.fabric.microsoft.com --query accessToken -o tsv)
python pbi_mcp_audit.py --out mcp-settings-$(date +%F).json
```

The script calls [List Tenant Settings](https://learn.microsoft.com/rest/api/fabric/admin/tenants/list-tenant-settings), follows continuation pages, and honours `Retry-After` on HTTP 429 (the API allows 25 requests per minute). Keep the JSON snapshot with your change record.

## Tests

```bash
pytest -q
```

The tests use mocked API responses. The script has **not** been run against a real tenant by the author of this repo yet; please open an issue if a title doesn't match in your tenant.

## Limits

- The List Tenant Settings API returns the current state. It doesn't tell you whether a setting was explicitly configured or is still on its default.
- Tenant settings are only one control plane. See the article for the per-model, Entra and capacity controls.

## License

MIT
