# AISX FinanceIQ v1.0
Enterprise AI Finance Transformation & Decision Intelligence Platform.

Production-oriented reference implementation for finance transformation. Single-organization, USD-only, synthetic-data demo. No real payments, general-ledger postings, or vendor API calls. Not a certified accounting system. See [deployment](docs/DEPLOYMENT.md), [architecture](docs/ARCHITECTURE.md), and [test results](docs/TEST_RESULTS.txt).

## Quick start (Windows PowerShell)
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
$env:FINANCEIQ_BOOTSTRAP_TOKEN = (python -c "import secrets; print(secrets.token_urlsafe(40))")
$env:FINANCEIQ_DEMO = 'true'
$env:FINANCEIQ_BOOTSTRAP_TOKEN
python -m pytest -q
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```
Open http://127.0.0.1:8000, paste the token, and click Load synthetic demo once. Use Refresh dashboard thereafter. Swagger UI: http://127.0.0.1:8000/docs. Authorize using the Authorization header on endpoints (Bearer followed by token). Do not publish token or DB. Bootstrap only applies to a fresh database. Demo is explicitly opt-in and requires empty records.

## Modules
| Module | Implementation |
|---|---|
| Planning | Percentage scenarios against aggregate actual revenue and expenses |
| Forecasting | Trailing mean of up to three observed periods; operating surplus proxy only, no timing-based cash forecast |
| Variance | Budget vs actual, favorable sign by account type |
| Close | Checklist records and independent approval |
| AP | Manual structured invoice intake, duplicate checks, approval and aging |
| AR | Outstanding balance and due-date aging |
| Reconciliation | Exact reference and integer amount matching; exceptions |
| Reporting | Grouped source-linked budget and actual summaries |
| Controls | Four roles, separate approver, hashed tokens, revocation, chained audit |
| Data quality | Input schema, duplicate prevention, variance threshold flags |
| Pigment | Normalized JSON export import with provider/source reference; no live API |
| Omni | Same import contract for authorized analytics exports; no live API |
| Executive intelligence | Deterministic briefings with evidence IDs, optional local LLM draft |
| Adoption/ROI | Weighted workflow observation adoption, net ROI from operator-entered verified benefits |

Financial amounts are integer USD cents. Revenue and expenses are positive magnitudes, transactions signed. Budget variance = actual minus budget; favorable = variance for revenue, negative variance for expenses. No double-entry accounting, currency conversion, GL balance validation, accruals or cash payment scheduling. The adoption measure is not unique-person adoption. Benefits are supplied by users, not independently verified by software. The dashboard aggregates all recorded periods, not a fiscal-year filter. Forecast uses last observed periods, not necessarily consecutive, and has no accuracy guarantee.

## AI mode (optional, local only)
The default works without an LLM. To use a separately installed OpenAI-compatible local inference server on the same host, set FINANCEIQ_ENABLE_AI=true, FINANCEIQ_AI_URL=http://127.0.0.1:11434/v1/chat/completions and FINANCEIQ_AI_MODEL to your locally available model. Restart and POST /api/briefing/ai with analyst/admin token. Only loopback HTTP endpoints accepted; redirects and proxies disabled. Drafts are unverified and must be reviewed against returned evidence. No automated actions or tool calls. Real model execution not tested. Container loopback refers to the container, so local inference configuration is intended for host execution. No LangGraph or MCP dependency in this release.

## Integration with AISX TransformIQ
Keep FinanceIQ separate; map approved workflow outcomes to TransformIQ's initiative identifiers and import metrics through a future adapter. FinanceIQ exposes `/api/dashboard` and `/api/records/adoption` with source IDs; no automatic cross-system synchronization. Use a dedicated read-only viewer token for an authorized integration. No shared identity or shared database implemented.
