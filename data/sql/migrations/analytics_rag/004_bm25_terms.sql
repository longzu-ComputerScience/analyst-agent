-- Persistent inverted term index for UC-02 BM25 sparse retrieval.
CREATE TABLE IF NOT EXISTS chunk_terms (
  chunk_id UUID NOT NULL REFERENCES chunks(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
  term TEXT NOT NULL,
  tf INTEGER NOT NULL CHECK (tf > 0),
  PRIMARY KEY (chunk_id, term)
);
CREATE INDEX IF NOT EXISTS ix_chunk_terms_term ON chunk_terms(term, chunk_id);

INSERT INTO chunk_terms(chunk_id,term,tf)
SELECT c.id, token, count(*)::integer
FROM chunks c
CROSS JOIN LATERAL regexp_split_to_table(lower(c.content || ' ' || coalesce(c.metadata->>'title','') || ' ' || coalesce(c.metadata->>'citation_ref','') || ' ' || coalesce((SELECT string_agg(a.value, ' ') FROM jsonb_array_elements_text(coalesce(c.metadata->'aliases','[]'::jsonb)) a(value)),'')), '[^[:alnum:]_]+') AS token
WHERE length(token)>1
GROUP BY c.id,token
ON CONFLICT(chunk_id,term) DO UPDATE SET tf=EXCLUDED.tf;
