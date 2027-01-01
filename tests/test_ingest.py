from fastapi.testclient import TestClient
from PIL import Image

from api.main import app
from api.search import fuse
from ingest.chunk import chunk_blocks
from ingest.extract import ExtractedBlock, extract_pdf


def test_threshold(tmp_path):
    pages = [Image.new("RGB", (20, 20), "white") for _ in range(10)]
    path = tmp_path / "scan.pdf"
    pages[0].save(path, save_all=True, append_images=pages[1:])
    assert extract_pdf(path).status == "needs_ocr"


def test_split():
    chunks = chunk_blocks(
        [
            ExtractedBlock("text", "# Income", 1, 1, 0),
            ExtractedBlock("text", "x" * 3001, 2, 2, 0),
            ExtractedBlock("table", "y" * 4000, 3, 3, 0),
        ]
    )
    assert chunks[-1].content == "y" * 4000
    assert chunks[-1].section_path == "Income"
    assert all(len(c.content) <= 3000 for c in chunks[:-1])
    assert sum(c.content.count("x") for c in chunks) == 3001


def test_search(monkeypatch):
    monkeypatch.setenv("API_KEY", "test")
    monkeypatch.delenv("SEARCH_MIN_COSINE", raising=False)
    client = TestClient(app)
    assert client.get("/search?q=test").status_code == 401
    client.headers["x-api-key"] = "test"
    assert client.get("/search?q=test&limit=51").status_code == 422
    assert client.get("/search?q=test").status_code == 503
    assert fuse([1, 2], [2, 3])[0] == 2


def test_local_index(monkeypatch):
    import os
    from pathlib import Path

    import psycopg
    import pytest

    from api.search import search
    from ingest import store

    class Fake:
        def embed_query(self, text):
            return [1.0] * 1024

        def embed_documents(self, texts):
            return [self.embed_query(t) for t in texts]

    if not os.getenv("TEST_DATABASE_URL"):
        pytest.skip("Requires isolated pgvector database")
    monkeypatch.setenv("DATABASE_URL", os.environ["TEST_DATABASE_URL"])
    monkeypatch.setenv("SEARCH_MIN_COSINE", "0.99")
    monkeypatch.setenv("AZURE_OPENAI_EMBED_DEPLOYMENT", "fake")
    monkeypatch.setattr(store, "embeddings", lambda: Fake())
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute(Path("schema.sql").read_text())
    data = dict(
        metadata=dict(
            lender="Demo",
            product="Test",
            doc_type="guide",
            source_file="a.pdf",
            source_url="local",
            effective_date="2025-01-01",
            sha256="abc",
            version=2,
        ),
        chunks=[
            dict(
                content="policy",
                embedding_input="policy",
                content_type="text",
                page_start=1,
                page_end=1,
                section_path="Intro",
            )
        ],
    )
    assert store.store(data) == "stored"
    assert store.store(data) == "skipped_unchanged"
    assert search("policy", "Demo", "guide", 10).matches[0].source_file == "a.pdf"
    assert search("policy", "Other", None, 10).no_confident_match
    data["metadata"]["source_file"] = "b.pdf"
    with pytest.raises(ValueError, match="already assigned"):
        store.store(data)
    data["metadata"]["source_file"] = "a.pdf"
    data["metadata"]["product"] = "Updated"
    assert store.store(data) == "stored"
    assert search("policy", None, None, 10).matches[0].product == "Updated"
