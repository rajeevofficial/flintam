-- The FlintAM mind (Dec 19): one public, versioned mind that grows from its own
-- learner and from everyone's shared shapes. A version keeps its existing id and
-- library snapshot and gains a public number ("0.1"), notes and scores. The public
-- systems it has learned (the hunted apps) sit in mind_systems with their rules.
-- Anyone may read both, signed in or not; only the project owner and the service
-- role (the scheduled learner) write, through cut_mind and plain inserts.

alter table public.mind_versions
  add column number text unique check (number ~ '^[0-9]+(\.[0-9]+){1,2}$'),
  add column notes text not null default '' check (length(notes) <= 20000),
  add column scores jsonb not null default '{}'::jsonb check (jsonb_typeof(scores) = 'object');

grant select on public.mind_versions to anon;
drop policy "mind versions" on public.mind_versions;
create policy "mind versions: anyone reads" on public.mind_versions
  for select to anon, authenticated using (true);

create table public.mind_systems (
  id bigint generated always as identity primary key,
  version text not null references public.mind_versions (id),
  name text not null check (length(name) between 1 and 80),
  source text not null default '' check (length(source) <= 300),       -- e.g. "listmonk v6.2.0"
  spec_hash text check (spec_hash ~ '^[0-9a-f]{64}$'),                  -- matches a user's OpenAPI file
  schema_text text not null check (length(schema_text) <= 200000),
  rules text not null check (length(rules) <= 1000000),
  cases int not null default 0 check (cases >= 0),
  created timestamptz not null default now(),
  unique (version, name)
);
create index on public.mind_systems (spec_hash);
alter table public.mind_systems enable row level security;
revoke all on public.mind_systems from public, anon, authenticated;
grant select on public.mind_systems to anon, authenticated;
create policy "mind systems: anyone reads" on public.mind_systems
  for select to anon, authenticated using (true);

-- Cut a version: snapshot the shared library as snapshot_mind does, with a number,
-- notes and scores. Owner and service role only.
create function public.cut_mind(engine text, number text, notes text, scores jsonb)
returns text language plpgsql security definer set search_path = '' as $$
declare vid text;
begin
  vid := public.snapshot_mind(engine);
  update public.mind_versions m set number = cut_mind.number, notes = cut_mind.notes,
         scores = coalesce(cut_mind.scores, '{}'::jsonb) where m.id = vid;
  return vid;
end; $$;
revoke all on function public.cut_mind(text, text, text, jsonb) from public, anon, authenticated;
grant execute on function public.cut_mind(text, text, text, jsonb) to service_role;
grant execute on function public.snapshot_mind(text) to service_role;
