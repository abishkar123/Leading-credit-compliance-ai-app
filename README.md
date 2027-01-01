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

## Local policy index

Run `uv sync --extra dev` and `docker compose up -d db`. New volumes load schema.sql.
For an existing local volume run `docker compose exec -T db psql -U postgres -v ON_ERROR_STOP=1 < schema.sql`.
Set DATABASE_URL to postgresql://postgres:dev@127.0.0.1:5432/postgres.
Configure AZURE_OPENAI_ENDPOINT, AZURE_OPENAI_API_VERSION and AZURE_OPENAI_EMBED_DEPLOYMENT
with an Entra identity for text-embedding-3-large. Adding --store to the ingestion
command sends policy chunks to Azure. Use one lender and filename per document.
Failed replacements and OCR requests retain the previous searchable version.

Set SEARCH_MIN_COSINE to a locally calibrated similarity threshold before using
GET /search?q=policy with x-api-key. Optional filters are lender, doc_type and limit (1–50).
Missing configuration returns 503. Run the integration test only with TEST_DATABASE_URL
pointing to a fresh disposable pgvector database as it creates tables and sample rows.

Keep 50–100 labelled queries in evaluation/questions.json as an array.
Each entry needs q, source_file, page, passage (exact substring), and split
(calibration or holdout). Use null source_file for unsupported queries.
Include both classes in each split. Reserve 20% for holdout.
Tune SEARCH_MIN_COSINE using calibration queries only, then run
`uv run python -m api.evaluate evaluation/questions.json` for final metrics.
