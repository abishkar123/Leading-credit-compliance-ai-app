CREATE EXTENSION IF NOT EXISTS vector;
CREATE TABLE IF NOT EXISTS lender_doc(
 doc_id bigserial PRIMARY KEY, lender text NOT NULL, product text NOT NULL, doc_type text NOT NULL,
 source_file text NOT NULL, source_url text NOT NULL, effective_date date NOT NULL,
 file_sha256 text UNIQUE NOT NULL, blob_path text, ingested_at timestamptz DEFAULT now(),
 UNIQUE(lender,source_file));
CREATE TABLE IF NOT EXISTS lender_chunk(
 chunk_id bigserial PRIMARY KEY, doc_id bigint REFERENCES lender_doc ON DELETE CASCADE,
 lender text NOT NULL, product text NOT NULL, doc_type text NOT NULL, section_path text NOT NULL,
 page_start int NOT NULL, page_end int NOT NULL, content_type text NOT NULL, content text NOT NULL,
 embed_model text NOT NULL, embedding vector(1024) NOT NULL,
 tsv tsvector GENERATED ALWAYS AS (to_tsvector('english',content)) STORED);
CREATE INDEX IF NOT EXISTS chunk_text ON lender_chunk USING gin(tsv);
CREATE INDEX IF NOT EXISTS chunk_vector ON lender_chunk USING hnsw(embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS chunk_filters ON lender_chunk(lender,product,doc_type);
CREATE INDEX IF NOT EXISTS chunk_doc ON lender_chunk(doc_id);
