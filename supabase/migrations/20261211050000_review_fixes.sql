-- Fixes from the whole-branch review.
-- A revoked CI token stays revoked: an account may set `revoked`, never clear or move it.
create function public.tokens_revoke_once() returns trigger
language plpgsql set search_path = '' as $$
begin
  if old.revoked is not null and new.revoked is distinct from old.revoked then
    raise exception 'a revoked token stays revoked';
  end if;
  return new;
end; $$;
create trigger tokens_revoke_once before update on public.tokens
  for each row execute function public.tokens_revoke_once();

-- A CI token serves only the system whose schema fingerprint the client sends,
-- so one token can't carry one service's memory into another's folder.
drop function public.ci_memory(text);
drop function public.ci_remember(text, text, jsonb);

create function public.token_system_for(token text, fp text) returns uuid
language sql stable security definer set search_path = '' as $$
  select t.system from public.tokens t join public.systems s on s.id = t.system
  where t.hash = encode(extensions.digest(token, 'sha256'), 'hex') and t.revoked is null
    and s.fingerprint = fp;
$$;
revoke all on function public.token_system_for(text, text) from public, anon, authenticated;

create function public.ci_memory(token text, fp text)
returns table (version integer, rules text, episodes jsonb)
language plpgsql stable security definer set search_path = '' as $$
declare sid uuid := public.token_system_for(token, fp);
begin
  if sid is null then raise exception 'unknown or revoked token, or a token for another schema'; end if;
  return query select m.version, m.rules, m.episodes from public.memories m
    where m.system = sid order by m.version desc limit 1;
end; $$;

create function public.ci_remember(token text, fp text, rules text, episodes jsonb) returns integer
language plpgsql security definer set search_path = '' as $$
declare sid uuid := public.token_system_for(token, fp); v integer;
begin
  if sid is null then raise exception 'unknown or revoked token, or a token for another schema'; end if;
  if (select count(*) from public.memories where system = sid
      and created > now() - interval '1 hour') >= 30 then
    raise exception 'too many memories this hour';
  end if;
  select coalesce(max(version), 0) + 1 into v from public.memories where system = sid;
  insert into public.memories (system, version, rules, episodes) values (sid, v, rules, episodes);
  return v;
end; $$;

revoke all on function public.ci_memory(text, text) from public;
revoke all on function public.ci_remember(text, text, text, jsonb) from public;
grant execute on function public.ci_memory(text, text) to anon, authenticated;
grant execute on function public.ci_remember(text, text, text, jsonb) to anon, authenticated;
