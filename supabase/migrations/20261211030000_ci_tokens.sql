-- CI reaches one system's memory with a per-system token instead of a session.
-- The database keeps only the token's sha256; the token is shown once.

create function public.token_system(token text) returns uuid
language sql stable security definer set search_path = '' as $$
  select system from public.tokens
  where hash = encode(extensions.digest(token, 'sha256'), 'hex') and revoked is null;
$$;
revoke all on function public.token_system(text) from public, anon, authenticated;

create function public.ci_memory(token text)
returns table (version integer, rules text, episodes jsonb)
language plpgsql stable security definer set search_path = '' as $$
declare sid uuid := public.token_system(token);
begin
  if sid is null then raise exception 'unknown or revoked token'; end if;
  return query select m.version, m.rules, m.episodes from public.memories m
    where m.system = sid order by m.version desc limit 1;
end; $$;

create function public.ci_remember(token text, rules text, episodes jsonb) returns integer
language plpgsql security definer set search_path = '' as $$
declare sid uuid := public.token_system(token); v integer;
begin
  if sid is null then raise exception 'unknown or revoked token'; end if;
  if (select count(*) from public.memories where system = sid
      and created > now() - interval '1 hour') >= 30 then
    raise exception 'too many memories this hour';
  end if;
  select coalesce(max(version), 0) + 1 into v from public.memories where system = sid;
  insert into public.memories (system, version, rules, episodes) values (sid, v, rules, episodes);
  return v;
end; $$;

revoke all on function public.ci_memory(text) from public;
revoke all on function public.ci_remember(text, text, jsonb) from public;
grant execute on function public.ci_memory(text) to anon, authenticated;
grant execute on function public.ci_remember(text, text, jsonb) to anon, authenticated;
