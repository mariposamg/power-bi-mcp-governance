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

## Copilot access per semantic model

`copilot_access_audit.py` covers the other control plane: the per-model setting **Copilot and Microsoft's MCP tools** (`allowCopilotForReaders` in the Power BI REST API). It lists the state of every model you can manage, then applies explicit choices from a CSV file.

| State | Meaning |
|---|---|
| `Enabled` | Someone opened the model to Copilot for read-only users |
| `Disabled` | Someone closed it |
| `Default` | Nobody decided. Open today, and it will follow the upcoming tenant-level default |
| `NotReadable` | You don't have Write permission on the model, so the API doesn't return the setting |

```bash
export POWERBI_TOKEN=$(az account get-access-token \
  --resource https://analysis.windows.net/powerbi/api --query accessToken -o tsv)
python copilot_access_audit.py audit --out models.csv
# fill the "decision" column with Enabled or Disabled, then:
python copilot_access_audit.py apply models.csv         # dry run
python copilot_access_audit.py apply models.csv --yes   # writes
```

`audit` only reads. `apply` writes nothing without `--yes`. The API doesn't accept `Default`, so a model can't go back to it this way.

## Tests

```bash
pytest -q
```

The tests use mocked API responses. Neither script has been run against a real tenant by the author of this repo yet; please open an issue if something doesn't match in yours.

## Limits

- The List Tenant Settings API returns the current state. It doesn't tell you whether a setting was explicitly configured or is still on its default.
- Tenant settings are only one control plane. See the article for the per-model, Entra and capacity controls.

## License

MIT
