# API contract

The browser uses /api/v1 through the Next.js proxy. FastAPI declares domain contracts in ../../apps/api/agentflow/contracts.py. Regenerate ../../packages/contracts/openapi.json using scripts/export-openapi.py with PYTHONPATH=apps/api and regenerate frontend declarations with npm run generate:api in apps/web.
