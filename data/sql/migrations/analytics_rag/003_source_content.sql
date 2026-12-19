-- Apply to analytics_rag as rag_migrator. Retain original source text for editing;
-- chunks remain the retrieval units.
ALTER TABLE documents ADD COLUMN IF NOT EXISTS source_content TEXT;

UPDATE documents d
SET source_content = COALESCE((
  SELECT string_agg(c.content, E'\n\n' ORDER BY c.ordinal)
  FROM chunks c WHERE c.document_id=d.id AND c.version=d.version
), '')
WHERE source_content IS NULL;

UPDATE documents d
SET metadata = metadata || jsonb_build_object(
  'citation_ref', (SELECT c.metadata->>'citation_ref' FROM chunks c
                   WHERE c.document_id=d.id ORDER BY c.ordinal LIMIT 1),
  'aliases', COALESCE((SELECT c.metadata->'aliases' FROM chunks c
                       WHERE c.document_id=d.id ORDER BY c.ordinal LIMIT 1), '[]'::jsonb),
  'status', COALESCE(metadata->>'status', 'active')
)
WHERE metadata->>'citation_ref' IS NULL
  AND EXISTS (SELECT 1 FROM chunks c WHERE c.document_id=d.id);
