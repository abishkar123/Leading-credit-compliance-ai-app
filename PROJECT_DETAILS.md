# Project Details — Loan Matching RAG

Full design, decisions, status and go-live gate. `CLAUDE.md` holds the short working rules and imports this file.

Target cloud: **Microsoft Azure** (Australia East). LLM orchestration: **LangChain**. Tracing and evaluation: **LangSmith**. An earlier draft targeted AWS; nothing was deployed there.

## 1. Purpose

Match a customer's financial profile against Australian lender loan criteria. Return the best-fitting products, with reasons, near-misses, and required documents.

- **Matching is deterministic.** Structured rules decide eligibility and ranking.
- **RAG and LangChain are for retrieval and explanation only.** They pull lender policy text to justify decisions and list documents. They never decide eligibility.
- **Customer data is sensitive** (Privacy Act 1988, Cth). Test stage uses non-customer data only. See §12 for the go-live gate.

## 2. Current status

| Area | Status |
|---|---|
| Ingestion code (extract, chunk, embed, store) | Not in this repo |
| Schema (`schema.sql`) | Not in this repo, not applied anywhere |
| API (`/search`) | Not in this repo |
| LangChain retriever and explanation chain | Not started |
| LangSmith tracing and evaluation | Not started |
| Container images, Container Apps | Not started |
| Terraform (azurerm) | Not started |
| OCR (Azure AI Document Intelligence) | Not started |
| Rules table and matching engine | Not started |
| Frontend | Not started |
| Evaluation set | Not started |

## 3. Decisions (locked unless noted)

| Area | Choice |
|---|---|
| Region | Australia East (Sydney) for all Azure resources. Confirm Azure OpenAI model availability (§13) |
| API | Azure Container Apps (container image), FastAPI on uvicorn, scale to zero |
| Ingestion | Azure Container Apps Job. Blob `Created` event → Event Grid → Storage Queue → KEDA queue scaler starts the job |
| Database | Azure Database for PostgreSQL Flexible Server, Burstable SKU for test, pgvector |
| DB auth | Microsoft Entra authentication with a managed identity, TLS required. No passwords |
| Embeddings | Azure OpenAI `text-embedding-3-large`, `dimensions=1024`, via LangChain `AzureOpenAIEmbeddings` |
| LLM (explanations) | Azure OpenAI chat deployment, model TBD, via LangChain `AzureChatOpenAI`. Managed identity, no API key |
| LLM orchestration | LangChain (`langchain-core`, `langchain-openai`). No LangGraph unless a multi-step agent is needed |
| Tracing and evaluation | LangSmith. Test data only until the go-live gate (§12) |
| Document storage | Azure Blob Storage, container `raw`, private |
| Container registry | Azure Container Registry (Basic) |
| OCR (later) | Azure AI Document Intelligence (Layout model) |
| Frontend | React + TypeScript + Vite, hosted on Vercel Hobby (root dir `web/`) |
| Python | 3.12 |
| IaC | Terraform (`azurerm`), one flat state in an Azure Storage backend with encryption, one environment |
| Config and secrets | Managed identity for Azure services. `API_KEY` and `LANGSMITH_API_KEY` as Container Apps secrets. No Key Vault for test |
| API auth (test) | `x-api-key` header checked in FastAPI |
| Logs | Log Analytics workspace (Container Apps default), 30-day retention, plus Application Insights |
| Networking (test) | Container Apps default environment, no custom VNet. PostgreSQL public endpoint restricted by firewall to the environment's outbound IP, Entra auth, TLS required |

**Differences from the AWS draft.**
- Aurora's 0 ACU auto-pause has no Azure equivalent. Flexible Server can be stopped manually (it restarts itself after 7 days), so there is a standing monthly cost. Re-estimate with the Azure pricing calculator before relying on the old $10–20 figure.
- Titan V2 (1024 dims) is replaced by `text-embedding-3-large` shortened to 1024 dims, so the vector column stays `vector(1024)`. Nothing is ingested yet, so no re-embedding is needed.
- OpenAI direct is replaced by Azure OpenAI. Prompts and chunks stay inside the Azure tenant and region (see the data residency note in §13).
- §12 is still the go-live gate that restores private networking.

## 4. Repository layout

```
CreditComplianceAI/
├── CLAUDE.md                   # short guidance for Claude Code
├── PROJECT_DETAILS.md          # this file: full design
├── pyproject.toml
├── Dockerfile.api              # Container Apps image: FastAPI on uvicorn
├── Dockerfile.ingest           # Container Apps Job image: pdfplumber + ingest code
├── schema.sql                  # DDL source of truth until migrations are added
├── ingest/
│   ├── extract.py              # PDF → blocks (text and tables); text_ratio()
│   ├── chunk.py                # blocks → chunks with section paths; contextualise()
│   ├── embed.py                # LangChain AzureOpenAIEmbeddings, retry
│   ├── store.py                # idempotent write (sha256, delete then insert)
│   ├── db.py                   # connection factory: Entra token (Azure) or DATABASE_URL (local)
│   ├── docintel.py             # Document Intelligence OCR path (TODO)
│   ├── run.py                  # CLI entry point and queue-message handler for the job
├── api/
│   ├── main.py                 # FastAPI app and routes
│   ├── auth.py                 # x-api-key dependency
│   ├── search.py               # hybrid SQL and RRF
│   ├── retriever.py            # LangChain BaseRetriever wrapping search.py
│   ├── explain.py              # LangChain explanation chain, citation validation
│   ├── llm.py                  # AzureChatOpenAI and embeddings clients, token provider
│   ├── match.py                # matching engine (TODO)
│   └── schemas.py              # Pydantic request and response models
├── ops/
│   └── migrate.py              # applies schema.sql (Container Apps Job one-off, or CLI)
├── rules/                      # structured lender rules (TODO)
│   ├── schema.py
│   └── data/                   # versioned rule files, one per lender and product
├── web/                        # React app (Vercel root)
├── infra/                      # Terraform (azurerm), flat (one state)
├── tests/
│   ├── fixtures/               # small PDFs for extractor and chunker tests
│   ├── unit/
│   ├── integration/            # local Postgres with pgvector
│   └── eval/                   # retrieval and citation evaluation set (TODO)
└── data/
    └── pdfs/                   # local copies only; git-ignored (currently also ./pdfs/)
```

## 5. Commands

```bash
# Python
uv sync                                    # or: pip install -e ".[dev]"

# Local Postgres with pgvector (dev, no cloud cost)
docker run -d --name loanrag-pg -p 5432:5432 \
  -e POSTGRES_PASSWORD=dev pgvector/pgvector:pg16
export DATABASE_URL="postgresql://postgres:dev@localhost:5432/postgres"
export AZURE_OPENAI_ENDPOINT="https://<resource>.openai.azure.com"
export AZURE_OPENAI_API_VERSION="<version>"
export AZURE_OPENAI_EMBED_DEPLOYMENT="<embedding deployment name>"
export AZURE_OPENAI_CHAT_DEPLOYMENT="<chat deployment name>"
psql "$DATABASE_URL" -f schema.sql

# Azure sign-in for local runs that call Azure OpenAI (DefaultAzureCredential picks this up)
az login
az account show                            # confirm the subscription before anything else (§14)

# Optional LangSmith tracing (test data only)
export LANGSMITH_TRACING=true
export LANGSMITH_API_KEY="<key>"
export LANGSMITH_PROJECT="loan-rag-dev"

# Ingest a local folder (dev)
python -m ingest.run ./pdfs/<lender> --lender <Lender> --product <product> \
  --doc-type credit_policy --effective YYYY-MM-DD --source-url "<url>"

# API (dev)
uvicorn api.main:app --reload --port 8000

# Tests
pytest -q                                  # unit
pytest -q -m integration                   # needs DATABASE_URL

# Quality gates
ruff check . && ruff format --check .
mypy ingest api rules

# Images (build in ACR, no local push needed)
az acr build --registry <acr> -f Dockerfile.api    -t loanrag-api:<tag> .
az acr build --registry <acr> -f Dockerfile.ingest -t loanrag-ingest:<tag> .

# Deploy (run from infra/)
terraform plan -out tfplan && terraform apply tfplan

# Frontend (dev)
cd web && npm install && npm run dev
```

## 6. Database

- **Engine:** Azure Database for PostgreSQL Flexible Server, PostgreSQL 16, Burstable SKU (for example B1ms) for test.
- **pgvector:** allow the extension on the server (`azure.extensions` includes `VECTOR`), then `CREATE EXTENSION IF NOT EXISTS vector;` run during migration by the admin, not the app identity.
- **Access:** Microsoft Entra authentication. The Container Apps user-assigned managed identity is created as a database principal once:
  ```sql
  SELECT * FROM pgaadauth_create_principal('<managed-identity-name>', false, false);
  GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO "<managed-identity-name>";
  ```
  The app requests a token for `https://ossrdbms-aad.database.windows.net/.default` and uses it as the password. Tokens expire, so refresh them per connection.
- **TLS:** `sslmode=require` on every connection. Keep `require_secure_transport` on.
- **Connection handling:** a small pool per replica, reconnect on `OperationalError`. Cap API replicas low (max 2 for test) so connections stay within the Burstable limit.
- **Stopped server:** if the server is stopped, the first request waits for it to start. Retry once on connection failure and return `503` with a retry hint.
- **Migrations:** `schema.sql` through `ops/migrate.py`, run as a one-off Container Apps Job. Edits to tables in any shared environment go through a migration.

### Schema (summary)

- `lender_doc`: one row per source PDF. `file_sha256` UNIQUE drives idempotency. Holds `lender`, `product`, `doc_type`, `source_file`, `blob_path`, `source_url`, `effective_date`, `ingested_at`. (`blob_path` replaces `s3_key`; the schema has not been applied anywhere, so no migration is needed.)
- `lender_chunk`: one row per chunk. Holds `doc_id` (FK, cascade delete), `lender`, `product`, `doc_type`, `section_path`, `page_start`, `page_end`, `content_type` (`text` or `table`), `content`, `embed_model`, `embedding vector(1024)`, generated `tsv`.
- `doc_type` values: `credit_policy`, `checklist`, `tmd`, `product_guide`, `regulatory`, `circular`.

| Index | Type | Purpose |
|---|---|---|
| `lender_chunk_embedding_idx` | HNSW, cosine | Vector search |
| `lender_chunk_tsv_idx` | GIN on `tsv` | Keyword search |
| `lender_chunk_filter_idx` | btree on `(lender, product, doc_type)` | Metadata filters |

**Constraints:**
- Embedding dimension is fixed at 1024. Changing it requires a new column, re-embedding every chunk, and rebuilding the HNSW index.
- Store `embed_model` on every chunk, for example `text-embedding-3-large@1024`.
- Stay under pgvector's 2000-dimension HNSW limit.
- The custom schema is kept on purpose. `langchain-postgres` `PGVector` uses its own table layout and has no `tsv` hybrid search, so it is not used.

**Planned (not built):** `lender_product`, `lender_rule`, `rule_source` for structured rules. Unpublished thresholds use `value = NULL` and status `not_published`. Never guess a value.

## 7. Backend (API)

### Endpoints

| Method | Path | Status | Purpose |
|---|---|---|---|
| GET | `/health` | TODO | Liveness and DB ping (no auth) |
| GET | `/search` | TODO | Hybrid search. Params: `q`, `lender`, `doc_type`, `limit` (max 50) |
| POST | `/match` | TODO | Customer profile in, ranked products, reasons, near-misses, documents out |
| GET | `/lenders` | TODO | Lenders and products for UI filters |
| GET | `/documents/{doc_id}` | TODO | Source metadata and a short-lived user-delegation SAS URL for the blob |

### Rules

- Every request and response body is a Pydantic model in `api/schemas.py`.
- Money and ratios are `Decimal`, never `float`.
- Return `422` for invalid input, `404` for unknown IDs, `401` for a bad or missing API key, `503` with a retry hint when the database is starting.
- Every response that cites policy includes `source_file`, `section_path`, `page_start`, `effective_date`.
- Empty or weak matches return an empty list with `no_confident_match: true`, not a guess.
- Container Apps ingress times out at 240 seconds, but keep interactive requests well under 30 seconds. Anything longer becomes an async job (not built).

### Matching engine (planned)

1. Derive metrics: LVR, DTI, serviceability at the lender's assessment rate (the higher of product rate plus buffer and the floor), net surplus.
2. Apply income haircuts by income type, per lender rule.
3. Expenses: the higher of declared and HEM, per lender rule.
4. Hard filters exclude products and record the reason.
5. Soft ranking: total cost first, approval headroom as tiebreaker.
6. Explanation: LangChain retrieves policy chunks, then the LLM returns structured output that cites chunk IDs. Reject any output citing an ID that wasn't retrieved.

Steps 1 to 5 are plain Python with no LLM. Only step 6 uses LangChain.

### LLM layer (LangChain)

- **Packages:** `langchain-core`, `langchain-openai`, `langsmith`. Pin versions in `pyproject.toml`.
- **Clients:** `AzureOpenAIEmbeddings` (deployment from `AZURE_OPENAI_EMBED_DEPLOYMENT`, `dimensions=1024`, `max_retries=6`) and `AzureChatOpenAI` (deployment from `AZURE_OPENAI_CHAT_DEPLOYMENT`). Authenticate with `azure_ad_token_provider` built from `DefaultAzureCredential` and `get_bearer_token_provider(..., "https://cognitiveservices.azure.com/.default")`. No API keys.
- **Retriever:** `PolicyRetriever(BaseRetriever)` in `api/retriever.py` wraps the existing hybrid SQL and RRF in `api/search.py`. It returns `Document`s whose metadata carries `chunk_id`, `source_file`, `section_path`, `page_start`, `effective_date`.
- **Explanation chain:** `prompt | AzureChatOpenAI.with_structured_output(Explanation)`. `Explanation` is a Pydantic model with `reasons[]`, each holding `text` and `chunk_ids[]`. After the call, drop or reject any reason whose `chunk_ids` are not in the retrieved set.
- **Inputs to the chain:** rule IDs, derived metrics and retrieved chunks only. No names, addresses or free-text customer fields.
- **Not LangChain:** eligibility, ranking, chunking (custom heading-based), and the vector store.
- **Tests:** use `FakeListChatModel` and `DeterministicFakeEmbedding` from `langchain-core` so unit tests make no network calls.

### Observability (LangSmith)

- **Tracing:** enable with `LANGSMITH_TRACING=true`. Trace the retriever and the explanation chain. Tag runs with `rule_version`, `lender` and `env`.
- **Evaluation:** keep recall@10 and MRR in our own script (`tests/eval/`). Use LangSmith datasets and experiments for citation validity and answer faithfulness, and to compare runs when chunking, embeddings, prompts or the chat model change.
- **Privacy:** traces send prompts, retrieved text and outputs to LangSmith. Test stage uses non-customer data only. Before customer data is loaded, tracing must be off, redacted (`LANGSMITH_HIDE_INPUTS` and `LANGSMITH_HIDE_OUTPUTS`), or self-hosted. See §12.
- **Infra monitoring:** Application Insights and Log Analytics for latency, errors and replica health. Azure Cost Management for budget alerts.

### Configuration (Container Apps environment variables and secrets)

| Variable | Notes |
|---|---|
| `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER` | `DB_USER` is the managed identity's database principal name |
| `DB_AUTH` | `entra` in Azure, unset locally |
| `DATABASE_URL` | Local only |
| `AZURE_CLIENT_ID` | Client ID of the user-assigned managed identity |
| `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_VERSION` | Azure OpenAI resource |
| `AZURE_OPENAI_EMBED_DEPLOYMENT`, `AZURE_OPENAI_CHAT_DEPLOYMENT` | Deployment names |
| `AZURE_STORAGE_ACCOUNT`, `AZURE_STORAGE_CONTAINER` | Raw PDF container (`raw`) |
| `AZURE_STORAGE_QUEUE` | Ingest queue name |
| `AZURE_DOCINTEL_ENDPOINT` | Later, OCR |
| `API_KEY` | Secret. Compared against `x-api-key` header |
| `CORS_ORIGINS` | Vercel domain only |
| `LOG_LEVEL` | `INFO` |
| `LANGSMITH_TRACING`, `LANGSMITH_PROJECT` | Project `loan-rag-test` |
| `LANGSMITH_API_KEY` | Secret |
| `LANGSMITH_HIDE_INPUTS`, `LANGSMITH_HIDE_OUTPUTS` | `true` before any customer data (verify names against the current SDK docs) |

## 8. Ingestion (Container Apps Job)

### Flow

```
Upload PDF to Blob (raw) ─► Event Grid BlobCreated ─► Storage Queue ─► Container Apps Job
   ├─ download to local scratch
   ├─ text_ratio() ≥ 0.9 ? extract → chunk → embed → store
   │  text_ratio() < 0.9 ? return needs_ocr (Document Intelligence, later)
   └─ on error: message reappears; after max dequeue count it moves to the poison queue
```

Event Grid subscription filters: subject begins with `/blobServices/default/containers/raw/`, ends with `.pdf`.

### Rules

1. **Preflight:** `text_ratio(path) < 0.9` routes to OCR. Never chunk a scanned file as text.
2. **Extraction:** tables become markdown blocks. Table bounding boxes are removed from body text, so table content appears once.
3. **Chunking:** split by heading, up to 3000 characters. Tables are never split. Every chunk records `section_path`, `page_start`, `page_end`.
4. **Contextual prefix:** embed `Lender | Product | Type | Section | Effective date` plus chunk text. Store the raw text.
5. **Idempotency:** skip if SHA-256 exists. Otherwise, in one transaction, delete rows for `(lender, source_file)`, then insert.
6. **Embed before the transaction.** No DB lock is held during Azure OpenAI calls.
7. **Retries:** Azure OpenAI throttling (429) and 5xx use exponential backoff, up to 6 attempts (`max_retries=6` on the LangChain client).
8. **Limits:** replica timeout 900 seconds, 2 vCPU and 4 GiB memory, at most 2 parallel executions.
9. **Blob path convention:** `raw/{lender}/{product}/{doc_type}/{file}.pdf`. Metadata comes from the path and blob index tags, not from the file contents.

### Known gaps

- Section hierarchy is single-level. Full paths such as `Capacity > Income` need a numbering parser.
- No OCR yet.
- Ingestion code is not in this repo and has not been run against real PDFs.

## 9. Frontend (Vercel)

- React 18+, TypeScript (strict), Vite, TanStack Query, React Hook Form with Zod, React Router.
- Component library: TBD (Radix with Tailwind suggested).
- Screens: (1) customer profile form, (2) results with metrics, reasons, near-misses, and documents, (3) internal policy search with lender and doc-type filters, (4) admin (later).
- Send `x-api-key` from the Vercel environment variable `VITE_API_KEY`. This key is visible to browsers, so it only deters casual use. Treat it as test-stage protection.
- Retry once with a "warming up" message on `503`.
- Show "not published" when a figure is absent. Link every figure to its source file and page.
- No customer data in URLs or browser storage beyond the active session.
- Environment variable `VITE_API_BASE_URL` points to the Container Apps ingress URL.
- Accessibility target: WCAG 2.2 AA.

## 10. Testing

- **Unit:** extractor (table detection, bbox filter), chunker (heading split, table integrity, size limits), contextual prefix, RRF merge, rule evaluation, citation validation (reject unretrieved chunk IDs).
- **Fixtures:** small hand-made PDFs with known tables and headings, under `tests/fixtures/`.
- **Integration:** `/search` against local pgvector. Use LangChain fakes for embeddings and chat in unit tests. Use one real Azure OpenAI smoke test.
- **Evaluation set (priority):** 50–100 questions, each with the expected source chunk and page. Report recall@10 and MRR on every change to chunking, embeddings, or search. Add citation validity rate for the explanation chain, tracked in LangSmith.

### Acceptance checks

1. **Table integrity:** three Westpac and ANZ tables each appear as one `table` chunk with all rows.
2. **Numeric retrieval:** `q="owner occupied maximum LVR"&lender=Westpac` returns the LVR chunk in the top 3.
3. **Negative retrieval:** `q="CBA minimum credit score"` returns no confident match.
4. **Idempotency:** re-ingesting an unchanged folder reports `skipped_unchanged` for every file.
5. **Traceability:** every chunk has `page_start`, `source_file`, `effective_date`.
6. **Citations:** every reason in an explanation cites at least one retrieved chunk ID, and none cite an unretrieved ID.

Run these locally (Phase 1) and again in the cloud (Phase 6).

## 11. Deployment

### Phases

0. **Prerequisites:** Azure dev subscription, budgets, Azure OpenAI access approved, embedding and chat model deployments with quota in Australia East, LangSmith account and project, confirm pgvector on the chosen PostgreSQL version.
1. **Local:** Postgres in Docker, ingest one folder, acceptance checks, run the API locally against Azure OpenAI with `az login`.
2. **Containers:** `Dockerfile.api` and `Dockerfile.ingest`, job entrypoint reading the queue, local build test.
3. **Infrastructure:** Terraform for resource group, ACR, Container Apps environment, API app, ingest job, PostgreSQL Flexible Server, Storage account (blob container and queue), Event Grid subscription, Azure OpenAI account and deployments, user-assigned managed identity with role assignments (`AcrPull`, `Storage Blob Data Reader`, `Storage Queue Data Message Processor`, `Cognitive Services OpenAI User`), Log Analytics, Application Insights, budgets.
4. **Backend deploy:** build images in ACR, run migration, upload test PDFs, confirm ingestion, call `/search` through the Container Apps URL.
5. **Frontend:** connect Vercel, set `VITE_API_BASE_URL`, add the Vercel domain to `CORS_ORIGINS`.
6. **Cloud acceptance:** run the six acceptance checks against the deployed API. Record results below.

### Cost controls

- Azure Cost Management budgets with alerts at $25 and $50 per month.
- Tags on every resource: `app=loan-rag`, `env=test`.
- PostgreSQL Burstable SKU, smallest storage. Stop the server when idle.
- API max replicas 2. Ingest job max parallel executions 2.
- Azure OpenAI deployment quota capped at a low tokens-per-minute value.
- LangSmith on a plan sized for test volume.

## 12. Go-live gate (required before customer data)

Do all of these before any real customer data is loaded:

- [ ] **Private networking:** Container Apps environment in a VNet. PostgreSQL moves to private access (VNet integration or private endpoint) with public access disabled. Azure OpenAI and Storage reached over private endpoints with public access disabled. Re-estimate cost.
- [ ] **Authentication:** replace the shared `x-api-key` with Microsoft Entra ID (or Entra External ID for external users) per-user auth.
- [ ] **Frontend key removed:** no secrets in the browser bundle.
- [ ] **LangSmith:** tracing off, or inputs and outputs redacted, or LangSmith self-hosted in our tenant. Confirm no customer data reaches a third-party trace store.
- [ ] **Audit trail:** log the rule version, source chunk IDs, and a hash of the inputs for every match, without storing customer data in logs.
- [ ] **Data residency:** confirm Azure OpenAI deployments are regional (Standard) or a data zone that keeps processing in the approved geography, and review the abuse-monitoring data handling terms.
- [ ] **Retention and deletion:** documented and tested.
- [ ] **Backups:** PostgreSQL backup retention set to at least 7 days.
- [ ] **Source verification:** every lender figure checked against the PDF. Figures from summaries marked `unverified`.
- [ ] **Responsible-lending review:** output framed as information for the broker or adviser, not a credit decision.

## 13. Open decisions

- [ ] Confirm `text-embedding-3-large` (with `dimensions`) and the chosen chat model are available, with quota, in Australia East.
- [ ] Chat model for explanations (which Azure OpenAI deployment).
- [ ] Confirm pgvector HNSW support on the Flexible Server PostgreSQL version.
- [ ] Container Apps versus Azure Functions for the API and ingest (Container Apps assumed).
- [ ] LangSmith plan, hosting region and whether to self-host at go-live.
- [ ] Vercel plan: Hobby terms may prohibit commercial use. Azure Static Web Apps is the alternative.
- [ ] Component library for the frontend.
- [ ] Bank of Melbourne and ING: `partial` or `not_found` until broker access is confirmed.
- [ ] Document Intelligence result delivery (later).
- [ ] Log and backup retention periods beyond test.

## 14. Working rules for Claude

- Read `schema.sql` and `ingest/` before changing ingestion.
- Ask before changing the embedding model, dimensions, chunk size, schema, networking, or auth. Each change forces re-ingest, a migration, or a security review.
- Never run commands against the Azure subscription or the cloud database without confirmation.
- Never send customer data to LangSmith or any trace store.
- Show targeted diffs. Full files only when asked.
- Flag security risks, bottlenecks, and edge cases in every change.
- Cite the source file and page for every lender rule. If a rule isn't published, say so.
- Verify figures from fetched summaries against the PDF before reporting them.
