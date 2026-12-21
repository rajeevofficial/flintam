-- The hourly limit on memory saves counts again (found Dec 19). It counted the
-- memories saved in the last hour, but keep_five deletes all but a system's newest
-- five, so the count never reached 30 and the limit never held (the 10 MB budget
-- still did). Saves are now logged in memory_saves, which keeps only the last hour
-- and which no client role can read or write.

create table public.memory_saves (
  system uuid not null references public.systems (id) on delete cascade,
  created timestamptz not null default now()
);
create index on public.memory_saves (system, created);
alter table public.memory_saves enable row level security;
revoke all on public.memory_saves from public, anon, authenticated;

create or replace function public.memories_limits()
returns trigger language plpgsql security definer set search_path = '' as $$
declare acct uuid; last integer;
begin
  select account into acct from public.systems where id = new.system;
  select coalesce(max(version), 0) into last from public.memories where system = new.system;
  if new.version <> last + 1 then
    raise exception 'memory version % is not the next one (%)', new.version, last + 1;
  end if;
  if octet_length(new.episodes::text) + octet_length(new.rules) > 5 * 1024 * 1024 then
    raise exception 'a memory is limited to 5 MB';
  end if;
  delete from public.memory_saves where system = new.system and created <= now() - interval '1 hour';
  if (select count(*) from public.memory_saves where system = new.system) >= 30 then
    raise exception 'too many memories this hour';
  end if;
  insert into public.memory_saves (system) values (new.system);
  delete from public.memories where system = new.system and version <= last - 4;
  perform public.check_budget(acct, octet_length(new.episodes::text) + octet_length(new.rules));
  return new;
end; $$;
