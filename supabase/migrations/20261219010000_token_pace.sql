-- Tokens: a pace instead of a lifetime cap (release review, deferred minor, Dec 18).
-- An account was limited to 200 tokens in all, revoked ones included, so a team
-- that rotates its CI token often would one day be locked out for good. Now it
-- may hold at most 20 live tokens and make at most 30 a day.

create or replace function public.tokens_limit() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  perform pg_advisory_xact_lock(hashtext('tokens:' || new.account::text));
  if (select count(*) from public.tokens where account = new.account and revoked is null) >= 20 then
    raise exception 'an account is limited to 20 tokens; revoke one first';
  end if;
  if (select count(*) from public.tokens where account = new.account
      and created > now() - interval '1 day') >= 30 then
    raise exception 'an account can make 30 tokens a day; try again tomorrow';
  end if;
  return new;
end; $$;
