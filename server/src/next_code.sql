WITH candidate AS (
    SELECT c.id FROM cassettes c JOIN deck d ON d.id=c.id
    WHERE c.card @> '{"state":"open","rework_pending":true,"code_job":true}'
      AND (c.review_after IS NULL OR c.review_after <= now())
      AND d.data->>'available'='true'
    ORDER BY c.updated_at,c.id
    LIMIT 1 FOR UPDATE OF c SKIP LOCKED
)
UPDATE cassettes c SET review_after=now()+interval '10 minutes'
FROM candidate WHERE candidate.id=c.id
RETURNING c.card || jsonb_build_object('id',c.id,'project',c.project),
 (SELECT event->'arguments'->>'evidence' FROM events WHERE cassette=c.id
   AND event->>'action'='cassette_submit' AND event->>'actor'='frello-code'
   ORDER BY id DESC LIMIT 1)
