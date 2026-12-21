-- Keep the newest five versions of a system's memory (release review 23, Dec 18).
-- Every Learn again and Keep saved a whole new version, and all of them counted
-- toward the account's 10 MB, so an account that relearned its systems walked
-- into the cap, and the only way out was forgetting a whole system. Saving a
-- new version now first drops the versions older than the newest four, so a
-- system holds at most five, and the space they held counts again before the
-- budget is checked. If the save is refused, nothing is dropped (it is one
-- transaction).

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
  delete from public.memories where system = new.system and version <= last - 4;
  perform public.check_budget(acct, octet_length(new.episodes::text) + octet_length(new.rules));
  return new;
end; $$;
