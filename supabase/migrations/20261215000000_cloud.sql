-- FlintAM Cloud: open sign-up, stored schemas and settings, sample systems,
-- inventions, and a stricter shared library.

-- Every signed-in person gets an account; no invite is needed.
create function public.create_account() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  insert into public.accounts (id) values (new.id) on conflict (id) do nothing;
  return new;
end; $$;
revoke all on function public.create_account() from public, anon, authenticated;
create trigger on_auth_user_created after insert on auth.users
  for each row execute function public.create_account();
insert into public.accounts (id) select id from auth.users on conflict (id) do nothing;

-- What the person said they'll use FlintAM for, counted by us only.
alter table public.accounts add column interest text[] not null default '{}'
  check (interest <@ array['app', 'invent']::text[]);
grant update (interest) on public.accounts to authenticated;
create policy "own account: interest" on public.accounts
  for update to authenticated using (id = auth.uid()) with check (id = auth.uid());

-- Schema and settings travel with memory; samples are marked.
alter table public.systems
  add column schema_text text check (length(schema_text) <= 200000),
  add column config_text text check (length(config_text) <= 50000),
  add column sample boolean not null default false;
grant insert (schema_text, config_text, sample), update (schema_text, config_text) on public.systems to authenticated;
create policy "own systems: texts" on public.systems
  for update to authenticated using (account = auth.uid()) with check (account = auth.uid());

create or replace function public.systems_limit() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  if not new.sample and (select count(*) from public.systems
      where account = new.account and not sample) >= 20 then
    raise exception 'an account is limited to 20 systems; flint forget frees one';
  end if;
  -- Samples skip the cap above, so they get their own: one per sample app.
  if new.sample and (select count(*) from public.systems
      where account = new.account and sample) >= 3 then
    raise exception 'an account keeps at most 3 sample systems';
  end if;
  return new;
end; $$;

-- Invented games.
create table public.inventions (
  id uuid primary key default gen_random_uuid(),
  account uuid not null default auth.uid() references public.accounts (id) on delete cascade,
  name text not null check (length(name) between 1 and 120),
  game text not null check (length(game) <= 200000),
  report jsonb not null default '{}' check (length(report::text) <= 200000),
  created timestamptz not null default now()
);
create index on public.inventions (account);
alter table public.inventions enable row level security;
grant select, insert (name, game, report), delete on public.inventions to authenticated;
create policy "own inventions: read" on public.inventions
  for select to authenticated using (account = auth.uid());
create policy "own inventions: add" on public.inventions
  for insert to authenticated with check (account = auth.uid());
create policy "own inventions: delete" on public.inventions
  for delete to authenticated using (account = auth.uid());
create function public.inventions_limit() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  if (select count(*) from public.inventions where account = new.account) >= 100 then
    raise exception 'an account is limited to 100 inventions';
  end if;
  return new;
end; $$;
revoke all on function public.inventions_limit() from public, anon, authenticated;
create trigger inventions_limit before insert on public.inventions
  for each row execute function public.inventions_limit();

-- A shape joins the library after 5 systems from 3 accounts, counting only
-- accounts older than a day, judged now rather than when it was shared.
create function public.shape_joined(k text) returns boolean
language sql stable security definer set search_path = '' as $$
  select count(distinct c.system) >= 5 and count(distinct c.account) filter (
           where a.created < now() - interval '24 hours') >= 3
  from public.contributions c join public.accounts a on a.id = c.account
  where c.shape = k;
$$;
revoke all on function public.shape_joined(text) from public, anon;
grant execute on function public.shape_joined(text) to authenticated;
drop policy "shared shapes" on public.shapes;
create policy "shared shapes" on public.shapes
  for select to authenticated using (public.shape_joined(key));

create or replace function public.snapshot_mind(engine text) returns text
language plpgsql security definer set search_path = '' as $$
declare
  vid text := 'm' || to_char(now() at time zone 'utc', 'YYYYMMDD"-"HH24MISS');
begin
  insert into public.mind_versions (id, engine, library)
  select vid, engine, coalesce(jsonb_agg(jsonb_build_object('shape', shape, 'systems', systems)
                                         order by key), '[]'::jsonb)
  from public.shapes where public.shape_joined(key);
  return vid;
end; $$;
revoke all on function public.snapshot_mind(text) from public, anon, authenticated;

-- Sample systems never feed the library.
create or replace function public.contribute(target uuid, shapes jsonb) returns integer
language plpgsql security definer set search_path = '' as $$
declare
  me uuid := auth.uid();
  s jsonb; k text; added integer := 0;
begin
  if me is null then raise exception 'sign in first'; end if;
  if not exists (select 1 from public.systems where id = target and account = me) then
    raise exception 'not your system';
  end if;
  if (select sample from public.systems where id = target) then
    raise exception 'sample systems can''t share shapes';
  end if;
  if jsonb_typeof(shapes) <> 'array' or jsonb_array_length(shapes) not between 1 and 500 then
    raise exception 'send 1 to 500 shapes';
  end if;
  if (select count(distinct created) from public.contributions
      where account = me and created > now() - interval '1 hour') >= 20 then
    raise exception 'too many contributions this hour';
  end if;
  for s in select * from jsonb_array_elements(shapes) loop
    if not public.valid_shape(s) then raise exception 'not a rule shape'; end if;
  end loop;
  for s in select distinct value from jsonb_array_elements(shapes) loop
    k := encode(extensions.digest(s::text, 'sha256'), 'hex');
    insert into public.shapes (key, shape) values (k, s) on conflict (key) do nothing;
    insert into public.contributions (shape, system, account) values (k, target, me)
      on conflict do nothing;
    if found then
      added := added + 1;
      update public.shapes set
        systems = (select count(distinct system) from public.contributions where shape = k),
        accounts = (select count(distinct account) from public.contributions where shape = k),
        last_seen = now()
      where key = k;
    end if;
  end loop;
  return added;
end; $$;
revoke all on function public.contribute(uuid, jsonb) from public, anon;
grant execute on function public.contribute(uuid, jsonb) to authenticated;

-- A person can delete their whole account and everything stored with it.
create function public.delete_account() returns void
language plpgsql security definer set search_path = '' as $$
begin
  if auth.uid() is null then raise exception 'sign in first'; end if;
  delete from auth.users where id = auth.uid();
end; $$;
revoke all on function public.delete_account() from public, anon;
grant execute on function public.delete_account() to authenticated;
