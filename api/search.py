"""Filtered hybrid policy retrieval."""

import json
import os
from collections import Counter
from datetime import date

from pydantic import BaseModel


class Passage(BaseModel):
    chunk_id: int
    lender: str
    product: str
    doc_type: str
    source_file: str
    source_url: str
    section_path: str
    page_start: int
    page_end: int
    effective_date: date
    content: str


class Results(BaseModel):
    matches: list[Passage]
    no_confident_match: bool


def fuse(keyword, semantic):
    scores = Counter()
    for ranking in (keyword, semantic):
        for rank, key in enumerate(ranking, 1):
            scores[key] += 1 / (60 + rank)
    return sorted(scores, key=lambda k: (-scores[k], k))


def search(q, lender, doc_type, limit):
    import psycopg
    from psycopg.rows import dict_row

    from ingest.store import embeddings, model_id

    cutoff = float(os.environ["SEARCH_MIN_COSINE"])
    if not -1 <= cutoff <= 1:
        raise ValueError("Invalid cutoff")
    vector = json.dumps(embeddings().embed_query(q), allow_nan=False)
    filters = ["starts_with(embed_model,%s)"]
    params = [model_id() + ":"]
    for field, value in (("lender", lender), ("doc_type", doc_type)):
        if value:
            filters.append("c." + field + "=%s")
            params.append(value)
    sql = (
        """
    WITH candidates AS MATERIALIZED (
      SELECT chunk_id,embedding <=> %s::vector AS distance,
      ts_rank_cd(tsv,plainto_tsquery('english',%s)) AS score
      FROM lender_chunk c WHERE """
        + " AND ".join(filters)
        + """
    ), hits AS (
      (SELECT chunk_id,'semantic' AS kind,distance AS position FROM candidates
       ORDER BY distance,chunk_id LIMIT 100)
      UNION ALL
      (SELECT chunk_id,'keyword',-score FROM candidates WHERE score>0
       ORDER BY score DESC,chunk_id LIMIT 100)
    )
    SELECT h.kind,h.position,c.chunk_id,c.lender,c.product,c.doc_type,d.source_file,
    d.source_url,c.section_path,c.page_start,c.page_end,d.effective_date,c.content
    FROM hits h JOIN candidates a USING(chunk_id) JOIN lender_chunk c USING(chunk_id)
    JOIN lender_doc d USING(doc_id) WHERE a.distance<=%s ORDER BY h.position,c.chunk_id
    """
    )
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as db:
        rows = db.execute(sql, (vector, q, *params, 1 - cutoff)).fetchall()
    passages = {r["chunk_id"]: Passage.model_validate(r) for r in rows}
    ranks = fuse(
        *[[r["chunk_id"] for r in rows if r["kind"] == kind] for kind in ("keyword", "semantic")]
    )
    return Results(matches=[passages[k] for k in ranks[:limit]], no_confident_match=not ranks)
