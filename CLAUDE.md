# CLAUDE.md — Loan Matching RAG

## 1. Purpose

Match a customer's financial profile against Australian lender loan criteria. Return the best-fitting products, with reasons, near-misses, and required documents.

- **Matching is deterministic.** Structured rules decide eligibility and ranking.
- **RAG is for retrieval and explanation only.** It pulls lender policy text to justify decisions and list documents. It never decides eligibility.
- **Customer data is sensitive** (Privacy Act 1988, Cth). Test stage uses non-customer data only. See §12 for the go-live gate.

## 2. Current status

| Area | Status |
|---|---|
| Ingestion code (extract, chunk, embed, store) | Written, untested on real PDFs |
| Schema (`schema.sql`) | Written, not applied anywhere |
| API (`/search`) | Written, not run |
| Lambda handlers, Dockerfiles | Not started |
| Terraform | Not started |
| OCR (Textract) | Not started |
| Rules table and matching engine | Not started |
| Frontend | Not started |
| Evaluation set | Not started |

## 3. Decisions (locked unless noted)

| Area | Choice |
|---|---|
| Region | ap-southeast-2 (Sydney) for all AWS resources |
| API | AWS Lambda (container image) + API Gateway HTTP API, FastAPI via Mangum |
| Ingestion | Lambda (container image) triggered by S3 `ObjectCreated` events for `.pdf` |
| Database | Aurora PostgreSQL Serverless v2, 0 ACU minimum (auto-pause), pgvector |
| DB auth | IAM database authentication, TLS required. No passwords |
| Embeddings | Amazon Bedrock Titan Text Embeddings V2, 1024 dims, normalised |
| LLM (explanations) | OpenAI API, model TBD. Key stored in Lambda environment variable |
| Frontend | React + TypeScript + Vite, hosted on Vercel Hobby (root dir `web/`) |
| Python | 3.12 |
| IaC | Terraform, one flat state, one environment |
| Config and secrets | Lambda environment variables (encrypted at rest). No Secrets Manager, no SSM |
| API auth (test) | `x-api-key` header checked in FastAPI |
| Logs | CloudWatch Logs (Lambda default), 7-day retention |
| Networking (test) | Lambda outside VPC. Aurora public endpoint, IAM auth, security group limited to port 5432 |

**Deviation from the earlier design:** the earlier design put Aurora in private subnets with NAT and VPC endpoints. This plan drops that for the test stage to keep cost near $10–20/month. §12 is the go-live gate that restores private networking.

## 4. Repository layout

```
loan-rag/
├── CLAUDE.md
├── pyproject.toml
├── Dockerfile.api              # Lambda image: FastAPI + Mangum
├── Dockerfile.ingest           # Lambda image: pdfplumber + ingest code
├── schema.sql                  # DDL source of truth until migrations are added
├── ingest/
│   ├── extract.py              # PDF → blocks (text and tables); text_ratio()
│   ├── chunk.py                # blocks → chunks with section paths; contextualise()
│   ├── embed.py                # Bedrock embed() with retry
│   ├── store.py                # idempotent write (sha256, delete then insert)
│   ├── db.py                   # connection factory: IAM token (AWS) or DATABASE_URL (local)
│   ├── textract.py             # async OCR path (TODO)
│   ├── run.py                  # CLI entry point and lambda_handler for S3 events
├── api/
│   ├── main.py                 # FastAPI app, routes, Mangum handler
│   ├── auth.py                 # x-api-key dependency
│   ├── search.py               # hybrid SQL and RRF
│   ├── match.py                # matching engine (TODO)
│   └── schemas.py              # Pydantic request and response models
├── ops/
│   └── migrate.py              # applies schema.sql via lambda invoke or CLI
├── rules/                      # structured lender rules (TODO)
│   ├── schema.py
│   └── data/                   # versioned rule files, one per lender and product
├── web/                        # React app (Vercel root)
├── infra/                      # Terraform, flat (one state)
├── tests/
│   ├── fixtures/               # small PDFs for extractor and chunker tests
│   ├── unit/
│   ├── integration/            # local Postgres with pgvector
│   └── eval/                   # retrieval evaluation set (TODO)
└── data/
    └── pdfs/                   # local copies only; git-ignored
```

## 5. Commands

```bash
# Python
uv sync                                    # or: pip install -e ".[dev]"

# Local Postgres with pgvector (dev, no cloud cost)
docker run -d --name loanrag-pg -p 5432:5432 \
  -e POSTGRES_PASSWORD=dev pgvector/pgvector:pg16
export DATABASE_URL="postgresql://postgres:dev@localhost:5432/postgres"
export AWS_REGION="ap-southeast-2"
export EMBED_MODEL_ID="amazon.titan-embed-text-v2:0"
psql "$DATABASE_URL" -f schema.sql

# Ingest a local folder (dev)
python -m ingest.run ./data/pdfs/<lender> --lender <Lender> --product <product> \
  --doc-type credit_policy --effective YYYY-MM-DD --source-url "<url>"

# API (dev)
uvicorn api.main:app --reload --port 8000

# Tests
pytest -q                                  # unit
pytest -q -m integration                   # needs DATABASE_URL

# Quality gates
ruff check . && ruff format --check .
mypy ingest api rules

# Images
docker build -f Dockerfile.api -t loanrag-api .
docker build -f Dockerfile.ingest -t loanrag-ingest .

# Deploy (after Terraform apply; run from infra/)
terraform plan -out tfplan && terraform apply tfplan

# Frontend (dev)
cd web && npm install && npm run dev
```

## 6. Database

- **Engine:** Aurora PostgreSQL Serverless v2, minimum 0 ACU, maximum 2 ACU for test.
- **Access:** IAM database authentication. Lambda role has `rds-db:connect` on the cluster. Create the app user once:
  ```sql
  CREATE USER loanrag_app WITH LOGIN;
  GRANT rds_iam TO loanrag_app;
  ```
- **TLS:** `sslmode=require` on every connection. Reject unencrypted connections.
- **Connection handling:** one connection per Lambda instance, reused across warm invocations. Reconnect on `OperationalError`. Keep reserved concurrency low.
- **Auto-pause:** the first request after idle waits for Aurora to resume. Retry once on connection failure.
- **Extension:** `CREATE EXTENSION IF NOT EXISTS vector;` run during migration by the DB owner, not the app user.
- **Migrations:** `schema.sql` through `ops/migrate.py`, run as a one-off Lambda invocation. Edits to tables in any shared environment go through a migration.

### Schema (summary)

- `lender_doc`: one row per source PDF. `file_sha256` UNIQUE drives idempotency. Holds `lender`, `product`, `doc_type`, `source_file`, `s3_key`, `source_url`, `effective_date`, `ingested_at`.
- `lender_chunk`: one row per chunk. Holds `doc_id` (FK, cascade delete), `lender`, `product`, `doc_type`, `section_path`, `page_start`, `page_end`, `content_type` (`text` or `table`), `content`, `embed_model`, `embedding vector(1024)`, generated `tsv`.
- `doc_type` values: `credit_policy`, `checklist`, `tmd`, `product_guide`, `regulatory`, `circular`.

| Index | Type | Purpose |
|---|---|---|
| `lender_chunk_embedding_idx` | HNSW, cosine | Vector search |
| `lender_chunk_tsv_idx` | GIN on `tsv` | Keyword search |
| `lender_chunk_filter_idx` | btree on `(lender, product, doc_type)` | Metadata filters |

**Constraints:**
- Embedding dimension is fixed at 1024. Changing it requires a new column, re-embedding every chunk, and rebuilding the HNSW index.
- Store `embed_model` on every chunk.
- Stay under pgvector's 2000-dimension HNSW limit.

**Planned (not built):** `lender_product`, `lender_rule`, `rule_source` for structured rules. Unpublished thresholds use `value = NULL` and status `not_published`. Never guess a value.

## 7. Backend (API)

### Endpoints

| Method | Path | Status | Purpose |
|---|---|---|---|
| GET | `/health` | TODO | Liveness and DB ping (no auth) |
| GET | `/search` | Written | Hybrid search. Params: `q`, `lender`, `doc_type`, `limit` (max 50) |
| POST | `/match` | TODO | Customer profile in, ranked products, reasons, near-misses, documents out |
| GET | `/lenders` | TODO | Lenders and products for UI filters |
| GET | `/documents/{doc_id}` | TODO | Source metadata and a short-lived presigned S3 URL |

### Rules

- Every request and response body is a Pydantic model in `api/schemas.py`.
- Money and ratios are `Decimal`, never `float`.
- Return `422` for invalid input, `404` for unknown IDs, `401` for a bad or missing API key, `503` with a retry hint when the database is resuming.
- Every response that cites policy includes `source_file`, `section_path`, `page_start`, `effective_date`.
- Empty or weak matches return an empty list with `no_confident_match: true`, not a guess.
- Keep the request under API Gateway's 29-second limit. Anything longer becomes an async job (not built).

### Matching engine (planned)

1. Derive metrics: LVR, DTI, serviceability at the lender's assessment rate (the higher of product rate plus buffer and the floor), net surplus.
2. Apply income haircuts by income type, per lender rule.
3. Expenses: the higher of declared and HEM, per lender rule.
4. Hard filters exclude products and record the reason.
5. Soft ranking: total cost first, approval headroom as tiebreaker.
6. Explanation: retrieve policy chunks, then ask the LLM for JSON output that cites chunk IDs. Reject any output citing an ID that wasn't retrieved.

### Configuration (Lambda environment variables)

| Variable | Notes |
|---|---|
| `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER` | `DB_USER=loanrag_app` |
| `DB_AUTH` | `iam` in AWS, unset locally |
| `DATABASE_URL` | Local only |
| `AWS_REGION` | `ap-southeast-2` |
| `EMBED_MODEL_ID` | `amazon.titan-embed-text-v2:0` |
| `S3_BUCKET` | Raw PDF bucket |
| `API_KEY` | Compared against `x-api-key` header |
| `OPENAI_API_KEY` | Explanations only |
| `CORS_ORIGINS` | Vercel domain only |
| `LOG_LEVEL` | `INFO` |

## 8. Ingestion (Lambda)

### Flow

```
Upload PDF to S3 ─► S3 event ─► ingest Lambda
   ├─ download to /tmp
   ├─ text_ratio() ≥ 0.9 ? extract → chunk → embed → store
   │  text_ratio() < 0.9 ? return needs_ocr (Textract, later)
   └─ on error: Lambda on-failure destination (SQS DLQ)
```

### Rules

1. **Preflight:** `text_ratio(path) < 0.9` routes to OCR. Never chunk a scanned file as text.
2. **Extraction:** tables become markdown blocks. Table bounding boxes are removed from body text, so table content appears once.
3. **Chunking:** split by heading, up to 3000 characters. Tables are never split. Every chunk records `section_path`, `page_start`, `page_end`.
4. **Contextual prefix:** embed `Lender | Product | Type | Section | Effective date` plus chunk text. Store the raw text.
5. **Idempotency:** skip if SHA-256 exists. Otherwise, in one transaction, delete rows for `(lender, source_file)`, then insert.
6. **Embed before the transaction.** No DB lock is held during Bedrock calls.
7. **Retries:** Bedrock throttling and 5xx use exponential backoff, up to 6 attempts.
8. **Limits:** 900-second timeout, 2 GB memory, 2 GB ephemeral storage. Reserved concurrency 2.
9. **S3 key convention:** `raw/{lender}/{product}/{doc_type}/{file}.pdf`. Metadata comes from the key and object tags, not from the file contents.

### Known gaps

- Section hierarchy is single-level. Full paths such as `Capacity > Income` need a numbering parser.
- No OCR yet.
- Ingestion code has not been run against real PDFs.

## 9. Frontend (Vercel)

- React 18+, TypeScript (strict), Vite, TanStack Query, React Hook Form with Zod, React Router.
- Component library: TBD (Radix with Tailwind suggested).
- Screens: (1) customer profile form, (2) results with metrics, reasons, near-misses, and documents, (3) internal policy search with lender and doc-type filters, (4) admin (later).
- Send `x-api-key` from the Vercel environment variable `VITE_API_KEY`. This key is visible to browsers, so it only deters casual use. Treat it as test-stage protection.
- Retry once with a "warming up" message on `503`.
- Show "not published" when a figure is absent. Link every figure to its source file and page.
- No customer data in URLs or browser storage beyond the active session.
- Environment variable `VITE_API_BASE_URL` points to the API Gateway URL.
- Accessibility target: WCAG 2.2 AA.

## 10. Testing

- **Unit:** extractor (table detection, bbox filter), chunker (heading split, table integrity, size limits), contextual prefix, RRF merge, rule evaluation.
- **Fixtures:** small hand-made PDFs with known tables and headings, under `tests/fixtures/`.
- **Integration:** `/search` against local pgvector. Stub Bedrock in unit tests. Use one real smoke test.
- **Evaluation set (priority):** 50–100 questions, each with the expected source chunk and page. Report recall@10 and MRR on every change to chunking, embeddings, or search.

### Acceptance checks

1. **Table integrity:** three Westpac and ANZ tables each appear as one `table` chunk with all rows.
2. **Numeric retrieval:** `q="owner occupied maximum LVR"&lender=Westpac` returns the LVR chunk in the top 3.
3. **Negative retrieval:** `q="CBA minimum credit score"` returns no confident match.
4. **Idempotency:** re-ingesting an unchanged folder reports `skipped_unchanged` for every file.
5. **Traceability:** every chunk has `page_start`, `source_file`, `effective_date`.

Run these locally (Phase 1) and again in the cloud (Phase 6).

## 11. Deployment

### Phases

0. **Prerequisites:** AWS dev account, budget alarms, Bedrock model access, confirm 0 ACU auto-pause support in ap-southeast-2.
1. **Local:** Postgres in Docker, ingest one folder, acceptance checks, run the API locally.
2. **Containers:** `Dockerfile.api` and `Dockerfile.ingest`, Mangum handler, lambda handler, local build test.
3. **Infrastructure:** Terraform for Aurora, S3, ECR, both Lambdas with IAM roles, API Gateway, S3 notification, log groups, budget alarms.
4. **Backend deploy:** push images, run migration, upload test PDFs, confirm ingestion, call `/search` through API Gateway.
5. **Frontend:** connect Vercel, set `VITE_API_BASE_URL`, add the Vercel domain to `CORS_ORIGINS`.
6. **Cloud acceptance:** run the five acceptance checks against the deployed API. Record results below.

### Cost controls

- AWS Budgets alarms at $25 and $50 per month.
- Tags on every resource: `app=loan-rag`, `env=test`.
- Aurora maximum 2 ACU for test.
- Reserved concurrency on ingest: 2.

## 12. Go-live gate (required before customer data)

Do all of these before any real customer data is loaded:

- [ ] **Private networking:** Lambda in a VPC with private subnets and one NAT gateway (about +$35/month). Aurora moves to private subnets and `publicly_accessible = false`. Security group allows 5432 only from the Lambda security group.
- [ ] **Authentication:** replace the shared `x-api-key` with Cognito or equivalent per-user auth.
- [ ] **Frontend key removed:** no secrets in the browser bundle.
- [ ] **Audit trail:** log the rule version, source chunk IDs, and inputs for every match, without storing customer data in logs.
- [ ] **Retention and deletion:** documented and tested.
- [ ] **Backups:** Aurora backup retention set to at least 7 days.
- [ ] **Source verification:** every lender figure checked against the PDF. Figures from summaries marked `unverified`.
- [ ] **Responsible-lending review:** output framed as information for the broker or adviser, not a credit decision.

## 13. Open decisions

- [ ] Confirm 0 ACU auto-pause support for the Aurora version and region.
- [ ] Confirm Bedrock Titan V2 access in ap-southeast-2.
- [ ] LLM model for explanations (OpenAI, which model).
- [ ] Vercel plan: Hobby terms may prohibit commercial use.
- [ ] Component library for the frontend.
- [ ] Bank of Melbourne and ING: `partial` or `not_found` until broker access is confirmed.
- [ ] Textract result delivery (later).
- [ ] Log and backup retention periods beyond test.

## 14. Working rules for Claude

- Read `schema.sql` and `ingest/` before changing ingestion.
- Ask before changing the embedding model, dimensions, chunk size, schema, networking, or auth. Each change forces re-ingest, a migration, or a security review.
- Never run commands against the AWS account or the cloud database without confirmation.
- Show targeted diffs. Full files only when asked.
- Flag security risks, bottlenecks, and edge cases in every change.
- Cite the source file and page for every lender rule. If a rule isn't published, say so.
- Verify figures from fetched summaries against the PDF before reporting them.
