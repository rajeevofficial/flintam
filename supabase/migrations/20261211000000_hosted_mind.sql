-- The hosted Flint mind (alpha): accounts by invite, each account's systems
-- and memories, and the shared library of name-free rule shapes.
-- Row-level security is on for every table. A table with no policy for a
-- role is closed to that role.

create table public.accounts (
  id uuid primary key references auth.users (id) on delete cascade,
  created timestamptz not null default now()
);

create table public.invites (
  code text primary key check (length(code) between 8 and 64),
  used_by uuid references auth.users (id) on delete set null,
  used_at timestamptz
);

create table public.invite_requests (
  id bigint generated always as identity primary key,
  email text not null check (length(email) between 3 and 254 and email like '%_@_%'),
  note text check (length(note) <= 1000),
  created timestamptz not null default now()
);

create table public.systems (
  id uuid primary key default gen_random_uuid(),
  account uuid not null default auth.uid() references public.accounts (id) on delete cascade,
  name text not null check (length(name) between 1 and 200),
  fingerprint text not null check (fingerprint ~ '^[0-9a-f]{64}$'),
  created timestamptz not null default now(),
  unique (account, fingerprint)
);
create index on public.systems (account);

create table public.memories (
  id bigint generated always as identity primary key,
  system uuid not null references public.systems (id) on delete cascade,
  version integer not null check (version >= 1),
  rules text not null check (length(rules) <= 1000000),
  episodes jsonb not null check (jsonb_typeof(episodes) = 'array'),
  created timestamptz not null default now(),
  unique (system, version)
);

create table public.shapes (
  key text primary key,
  shape jsonb not null,
  systems integer not null default 0,
  accounts integer not null default 0,
  first_seen timestamptz not null default now(),
  last_seen timestamptz not null default now()
);

create table public.contributions (
  shape text not null references public.shapes (key) on delete cascade,
  system uuid not null references public.systems (id) on delete cascade,
  account uuid not null references public.accounts (id) on delete cascade,
  created timestamptz not null default now(),
  primary key (shape, system)
);
create index on public.contributions (account, created);

create table public.mind_versions (
  id text primary key,
  created timestamptz not null default now(),
  engine text not null,
  library jsonb not null
);

create table public.tokens (
  id uuid primary key default gen_random_uuid(),
  account uuid not null default auth.uid() references public.accounts (id) on delete cascade,
  system uuid not null references public.systems (id) on delete cascade,
  hash text not null unique check (hash ~ '^[0-9a-f]{64}$'),
  created timestamptz not null default now(),
  revoked timestamptz
);
create index on public.tokens (account);
create index on public.tokens (system);

alter table public.accounts enable row level security;
alter table public.invites enable row level security;
alter table public.invite_requests enable row level security;
alter table public.systems enable row level security;
alter table public.memories enable row level security;
alter table public.shapes enable row level security;
alter table public.contributions enable row level security;
alter table public.mind_versions enable row level security;
alter table public.tokens enable row level security;

-- Start from nothing; grant only what each role needs.
revoke all on all tables in schema public from anon, authenticated;

grant insert (email, note) on public.invite_requests to anon, authenticated;
create policy "anyone can ask for an invite" on public.invite_requests
  for insert to anon, authenticated with check (true);

grant select on public.accounts to authenticated;
create policy "own account" on public.accounts
  for select to authenticated using (id = (select auth.uid()));

grant select, insert (name, fingerprint), update (name), delete on public.systems to authenticated;
create policy "own systems: read" on public.systems
  for select to authenticated using (account = (select auth.uid()));
create policy "own systems: add" on public.systems
  for insert to authenticated with check (
    account = (select auth.uid())
    and exists (select 1 from public.accounts a where a.id = (select auth.uid())));
create policy "own systems: rename" on public.systems
  for update to authenticated using (account = (select auth.uid()))
  with check (account = (select auth.uid()));
create policy "own systems: forget" on public.systems
  for delete to authenticated using (account = (select auth.uid()));

grant select, insert (system, version, rules, episodes), delete on public.memories to authenticated;
create policy "own memories: read" on public.memories
  for select to authenticated using (exists (
    select 1 from public.systems s where s.id = system and s.account = (select auth.uid())));
create policy "own memories: add" on public.memories
  for insert to authenticated with check (exists (
    select 1 from public.systems s where s.id = system and s.account = (select auth.uid())));
create policy "own memories: forget" on public.memories
  for delete to authenticated using (exists (
    select 1 from public.systems s where s.id = system and s.account = (select auth.uid())));

grant select (key, shape, systems, accounts) on public.shapes to authenticated;
create policy "shared shapes" on public.shapes
  for select to authenticated using (systems >= 3 and accounts >= 2);

grant select on public.mind_versions to authenticated;
create policy "mind versions" on public.mind_versions
  for select to authenticated using (true);

grant select (id, system, created, revoked), insert (system, hash), update (revoked) on public.tokens to authenticated;
create policy "own tokens: read" on public.tokens
  for select to authenticated using (account = (select auth.uid()));
create policy "own tokens: make" on public.tokens
  for insert to authenticated with check (
    account = (select auth.uid())
    and exists (select 1 from public.systems s where s.id = system and s.account = (select auth.uid())));
create policy "own tokens: revoke" on public.tokens
  for update to authenticated using (account = (select auth.uid()))
  with check (account = (select auth.uid()));

-- An account exists only by redeeming an unused invite.
create function public.redeem_invite(invite text)
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
declare
  me uuid := auth.uid();
begin
  if me is null then
    raise exception 'sign in first';
  end if;
  if exists (select 1 from public.accounts where id = me) then
    return true;
  end if;
  update public.invites set used_by = me, used_at = now()
    where code = invite and used_by is null and used_at is null;
  if not found then
    raise exception 'unknown or used invite';
  end if;
  insert into public.accounts (id) values (me);
  return true;
end;
$$;
revoke all on function public.redeem_invite(text) from public, anon;
grant execute on function public.redeem_invite(text) to authenticated;
