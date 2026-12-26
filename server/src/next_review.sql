WITH candidate AS (
    SELECT c.id FROM cassettes c JOIN deck d ON d.id=c.id
    WHERE c.card @> '{"state":"submitted","auto_review":true}'
      AND (c.review_after IS NULL OR c.review_after <= now())
      AND d.data->'blocked_by' = '[]'::jsonb
      AND d.data->>'phase' = 'ready'
      AND NOT coalesce((c.card->>'pending')::boolean,false)
    ORDER BY c.updated_at,c.id
    LIMIT 1 FOR UPDATE OF c SKIP LOCKED
)
UPDATE cassettes c SET review_after=now()+interval '3 minutes'
FROM candidate WHERE candidate.id=c.id
RETURNING c.card || jsonb_build_object('id',c.id,'project',c.project)
