-- Limits for open sign-up (Dec 21): anyone can make an account, so one person
-- can make many. Keep storage small per account, stop saving before the
-- database fills, make the shared library harder to game, and close the
-- invite leftovers.

-- Stop new memories at 400 MB, so a full database never locks out people
-- whose memories are already saved.
create or replace function public.storage_full() returns boolean
language sql stable security definer set search_path = '' as $$
  select pg_database_size(current_database()) > 400 * 1024 * 1024
$$;
revoke all on function public.storage_full() from public, anon, authenticated;

create or replace function public.memories_limits()
returns trigger language plpgsql security definer set search_path = '' as $$
declare acct uuid; last integer; size bigint;
begin
  if public.storage_full() then
    raise exception 'FlintAM Cloud is full for now; your saved memories are safe. Please try again later.';
  end if;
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
  select coalesce(sum(octet_length(m.episodes::text) + octet_length(m.rules)), 0) into size
    from public.memories m join public.systems s on s.id = m.system where s.account = acct;
  if size + octet_length(new.episodes::text) + octet_length(new.rules) > 10 * 1024 * 1024 then
    raise exception 'this account''s memories are limited to 10 MB; flint forget frees space';
  end if;
  return new;
end; $$;

-- A shape joins the library once 10 systems from 5 accounts have it,
-- counting only accounts at least a week old with a confirmed email.
create or replace function public.shape_joined(k text)
returns boolean language sql stable security definer set search_path = '' as $$
  select count(distinct c.system) >= 10 and count(distinct c.account) filter (
           where a.created < now() - interval '7 days' and u.email_confirmed_at is not null) >= 5
  from public.contributions c
  join public.accounts a on a.id = c.account
  join auth.users u on u.id = c.account
  where c.shape = k;
$$;

-- Invites are gone: nobody writes invite requests, and redeem_invite goes.
drop policy if exists "anyone can ask for an invite" on public.invite_requests;
revoke insert on public.invite_requests from anon, authenticated;
drop function if exists public.redeem_invite(text);
