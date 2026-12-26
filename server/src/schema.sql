CREATE TABLE IF NOT EXISTS cassettes(
 id text PRIMARY KEY, project text NOT NULL,
 card jsonb NOT NULL, lease_until timestamptz,
 created_at timestamptz NOT NULL DEFAULT now(),
 updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS cassettes_project_id ON cassettes(project,id);
CREATE TABLE IF NOT EXISTS events(
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 cassette text REFERENCES cassettes NOT NULL,
 event jsonb NOT NULL, at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS events_card ON events(cassette,id);
CREATE OR REPLACE VIEW cards AS
SELECT id,project,card || jsonb_build_object('id',id,'project',project,'created_at',created_at,'updated_at',updated_at,'lease_until',lease_until) AS data FROM cassettes;
