# Leading Credit Compliance AI

Matches a customer's financial profile against Australian lender loan criteria and returns the best-fitting products, with reasons, near-misses and required documents.

- Matching is deterministic: structured rules decide eligibility and ranking.
- RAG is for retrieval and explanation only: it pulls lender policy text to justify decisions. It never decides eligibility.

See [CLAUDE.md](CLAUDE.md) for the full design, decisions, and go-live requirements.

## Status

Early stage. Ingestion, schema, API and infrastructure are not yet built or deployed.

## Data

Lender policy PDFs live in `pdfs/` (or `data/pdfs/`) locally and are git-ignored. Customer data must not be committed.
