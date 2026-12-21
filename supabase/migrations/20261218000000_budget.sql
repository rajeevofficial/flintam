-- One storage budget for everything an account keeps (Dec 18). Until now only
-- memories counted toward the 10 MB per account and the 400 MB stop, so scripted
-- accounts could fill the database through inventions, experiments and a
-- system's files, and then every user's Keep would fail. Tokens had no count
-- limit at all.
--
-- 1. account_bytes: what an account keeps, across memories, systems' files,
--    inventions and experiments.
-- 2. check_budget: the 400 MB stop and the 10 MB account budget, used by every
--    table that holds an account's text.
-- 3. memory_size (Account's memory bar) now counts the same total.
-- 4. tokens: at most 20 live tokens and 200 in all per account.

create or replace function public.account_bytes(acct uuid) returns bigint
language sql stable security definer set search_path = '' as $$
  select (
    coalesce((select sum(octet_length(m.episodes::text) + octet_length(m.rules))
              from public.memories m join public.systems s on s.id = m.system
              where s.account = acct), 0)
  + coalesce((select sum(octet_length(name) + coalesce(octet_length(schema_text), 0)
                         + coalesce(octet_length(config_text), 0))
              from public.systems where account = acct), 0)
  + coalesce((select sum(octet_length(name) + octet_length(game) + octet_length(report::text))
              from public.inventions where account = acct), 0)
  + coalesce((select sum(octet_length(question) + octet_length(short) + octet_length(answer::text)
                         + coalesce(octet_length(origin::text), 0))
              from public.experiments where account = acct), 0)
  )::bigint
$$;
revoke all on function public.account_bytes(uuid) from public, anon, authenticated;

create or replace function public.check_budget(acct uuid, adding bigint) returns void
language plpgsql security definer set search_path = '' as $$
begin
  if adding <= 0 then return; end if;
  if public.storage_full() then
    raise exception 'FlintAM Cloud is full for now; your saved memories are safe. Please try again later.';
  end if;
  perform pg_advisory_xact_lock(hashtext('budget:' || acct::text));
  if public.account_bytes(acct) + adding > 10 * 1024 * 1024 then
    raise exception 'this account is limited to 10 MB; forgetting a system frees space';
  end if;
end; $$;
revoke all on function public.check_budget(uuid, bigint) from public, anon, authenticated;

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
  if (select count(*) from public.memories where system = new.system
      and created > now() - interval '1 hour') >= 30 then
    raise exception 'too many memories this hour';
  end if;
  perform public.check_budget(acct, octet_length(new.episodes::text) + octet_length(new.rules));
  return new;
end; $$;

create or replace function public.systems_budget() returns trigger
language plpgsql security definer set search_path = '' as $$
declare grow bigint;
begin
  grow := octet_length(new.name) + coalesce(octet_length(new.schema_text), 0) + coalesce(octet_length(new.config_text), 0);
  if tg_op = 'UPDATE' then
    grow := grow - (octet_length(old.name) + coalesce(octet_length(old.schema_text), 0) + coalesce(octet_length(old.config_text), 0));
  end if;
  perform public.check_budget(new.account, grow);
  return new;
end; $$;
revoke all on function public.systems_budget() from public, anon, authenticated;
create trigger systems_budget before insert or update of name, schema_text, config_text on public.systems
  for each row execute function public.systems_budget();

create or replace function public.inventions_budget() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  perform public.check_budget(new.account, octet_length(new.name) + octet_length(new.game) + octet_length(new.report::text));
  return new;
end; $$;
revoke all on function public.inventions_budget() from public, anon, authenticated;
create trigger inventions_budget before insert on public.inventions
  for each row execute function public.inventions_budget();

create or replace function public.experiments_budget() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  perform public.check_budget(new.account, octet_length(new.question) + octet_length(new.short)
    + octet_length(new.answer::text) + coalesce(octet_length(new.origin::text), 0));
  return new;
end; $$;
revoke all on function public.experiments_budget() from public, anon, authenticated;
create trigger experiments_budget before insert on public.experiments
  for each row execute function public.experiments_budget();

create or replace function public.memory_size() returns bigint
language sql stable security definer set search_path = '' as $$
  select public.account_bytes((select auth.uid()))
$$;
revoke all on function public.memory_size() from public, anon;
grant execute on function public.memory_size() to authenticated;

create or replace function public.tokens_limit() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  perform pg_advisory_xact_lock(hashtext('tokens:' || new.account::text));
  if (select count(*) from public.tokens where account = new.account and revoked is null) >= 20 then
    raise exception 'an account is limited to 20 tokens; revoke one first';
  end if;
  if (select count(*) from public.tokens where account = new.account) >= 200 then
    raise exception 'an account is limited to 200 tokens in all';
  end if;
  return new;
end; $$;
revoke all on function public.tokens_limit() from public, anon, authenticated;
create trigger tokens_limit before insert on public.tokens
  for each row execute function public.tokens_limit();
