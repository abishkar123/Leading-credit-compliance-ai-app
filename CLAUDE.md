# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Full design, locked decisions, schema, API, ingestion, deployment phases and the go-live gate are in @PROJECT_DETAILS.md. Read the relevant section before changing code.

Stack: Azure (Container Apps, PostgreSQL Flexible Server with pgvector, Blob Storage, Azure OpenAI), LangChain for retrieval and explanation, LangSmith for tracing and evaluation.

## Invariants

- **Matching is deterministic.** Structured rules decide eligibility and ranking. RAG and LangChain retrieve policy text and explain; they never decide eligibility.
- **Never guess a lender figure.** An unpublished threshold is `NULL` with status `not_published`. Cite source file and page for every rule.
- **Customer data is sensitive** (Privacy Act 1988, Cth). Test stage uses non-customer data only. Never send customer data to LangSmith or any trace store. Lender PDFs live in `pdfs/` (git-ignored) and are never committed.
- **Money and ratios are `Decimal`, never `float`.**

## Status

Only docs and config are committed. Ingestion, schema, API, LangChain layer, containers, Terraform, OCR, rules engine, frontend and evaluation set are not in the repo yet. The commands in `PROJECT_DETAILS.md` §5 apply once those exist.

## Working rules

- Read `schema.sql` and `ingest/` before changing ingestion.
- Ask before changing the embedding model, dimensions, chunk size, schema, networking, or auth. Each forces re-ingest, a migration, or a security review.
- Never run commands against the Azure subscription or the cloud database without confirmation. A project hook asks before `az`, `azd`, `aws`, `terraform apply` and migrations.
- Show targeted diffs. Full files only when asked.
- Flag security risks, bottlenecks, and edge cases in every change.
- Verify figures from fetched summaries against the PDF before reporting them.

## Repo tooling

- `.claude/settings.json` turns off Claude commit and PR attribution and registers hooks in `.claude/hooks/`: block staging PDFs and secrets, block writes to `.env` and key files, ask before Azure, AWS or Terraform changes, and at the end of a turn with code changes, require a code review plus build and tests.
- Commit messages and PR descriptions carry no Claude attribution lines.
