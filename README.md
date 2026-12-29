# Leading Credit Compliance AI

Matches a customer's financial profile against Australian lender loan criteria and returns the best-fitting products, with reasons, near-misses and required documents.

- Matching is deterministic: structured rules decide eligibility and ranking.
- RAG is for retrieval and explanation only: it pulls lender policy text to justify decisions. It never decides eligibility.


## Status

Early stage. Ingestion, schema, API and infrastructure are not yet built or deployed.

## Data

Lender policy PDFs live in `pdfs/` (or `data/pdfs/`) locally and are git-ignored. Customer data must not be committed.

## Backend quickstart

The current backend is a local matching MVP. Its only rule dataset is synthetic test data; it must not be treated as lender policy or used to assess a real application.

```bash
uv sync --extra dev
export API_KEY="local-development-key"
uv run uvicorn api.main:app --reload --port 8000
```

Check `http://127.0.0.1:8000/health`. The matching endpoint is `POST /match` and requires the `x-api-key` header. Send decimal values as strings, for example `"lvr": "0.70"`; JSON floating-point values are rejected.

```bash
curl -X POST http://127.0.0.1:8000/match \
  -H 'content-type: application/json' \
  -H 'x-api-key: local-development-key' \
  -d '{"profile":{"lvr":"0.70","loan_purpose":"owner_occupied"}}'
```

Run the local suite with `uv run pytest`. PDF ingestion, database persistence, policy search and cloud deployment are not implemented yet.
