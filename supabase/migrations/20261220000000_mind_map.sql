-- The mind's map (Dec 20): a compact picture of a mind version (apps, calls, case
-- codes, shared shapes, counts) that the cut tool writes and the /mind page reads.
-- Nullable: versions cut before this have none. Readable by anyone through the
-- table's existing select grant; written only by the service role and the owner.
-- The cap counts bytes (octet_length), not letters.

alter table public.mind_versions
  add column map jsonb check (map is null or (jsonb_typeof(map) = 'object' and octet_length(map::text) <= 500000));
