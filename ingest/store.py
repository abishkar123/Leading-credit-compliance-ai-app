"""Transactional local policy index."""

import hashlib
import json
import os
from functools import cache

import psycopg


@cache
def embeddings():
    from azure.identity import DefaultAzureCredential, get_bearer_token_provider
    from langchain_openai import AzureOpenAIEmbeddings

    return AzureOpenAIEmbeddings(
        model="text-embedding-3-large",
        azure_deployment=os.environ["AZURE_OPENAI_EMBED_DEPLOYMENT"],
        azure_endpoint=os.environ["AZURE_OPENAI_ENDPOINT"],
        openai_api_version=os.environ["AZURE_OPENAI_API_VERSION"],
        dimensions=1024,
        max_retries=6,
        azure_ad_token_provider=get_bearer_token_provider(
            DefaultAzureCredential(), "https://cognitiveservices.azure.com/.default"
        ),
    )


def model_id():
    return "text-embedding-3-large@1024:" + os.environ["AZURE_OPENAI_EMBED_DEPLOYMENT"]


def store(data):
    m = data["metadata"]
    chunks = data["chunks"]
    identity = (m["lender"], m["source_file"])
    fingerprint = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    model = f"{model_id()}:v{m['version']}:{fingerprint}"

    def state(db):
        return db.execute(
            """SELECT d.doc_id,count(c.chunk_id),bool_and(c.embed_model=%s)
        FROM lender_doc d LEFT JOIN lender_chunk c USING(doc_id)
        WHERE d.lender=%s AND d.source_file=%s GROUP BY d.doc_id""",
            (model, *identity),
        ).fetchone()

    url = os.environ["DATABASE_URL"]
    with psycopg.connect(url) as db:
        old = state(db)
        if old and old[1:] == (len(chunks), True):
            return "skipped_unchanged"
    vectors = embeddings().embed_documents([c["embedding_input"] for c in chunks])
    with psycopg.connect(url) as db:
        db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (json.dumps(identity),))
        current = state(db)
        if current and current[1:] == (len(chunks), True):
            return "skipped_unchanged"
        if old != current:
            raise ValueError("Concurrent document change, retry")
        if current:
            db.execute("DELETE FROM lender_doc WHERE doc_id=%s", (current[0],))
        try:
            doc = db.execute(
                """INSERT INTO lender_doc
            (lender,source_file,product,doc_type,effective_date,source_url,file_sha256)
            VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING doc_id""",
                (
                    *identity,
                    m["product"],
                    m["doc_type"],
                    m["effective_date"],
                    m["source_url"],
                    m["sha256"],
                ),
            ).fetchone()[0]
        except psycopg.errors.UniqueViolation as exc:
            raise ValueError("PDF already assigned to another document") from exc
        for c, v in zip(chunks, vectors, strict=True):
            db.execute(
                """INSERT INTO lender_chunk
            (doc_id,lender,product,doc_type,section_path,page_start,page_end,
            content_type,content,embed_model,embedding)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::vector)""",
                (
                    doc,
                    m["lender"],
                    m["product"],
                    m["doc_type"],
                    c["section_path"],
                    c["page_start"],
                    c["page_end"],
                    c["content_type"],
                    c["content"],
                    model,
                    json.dumps(v, allow_nan=False),
                ),
            )
    return "stored"
