-- Fixes from the security review.

-- The shape grammar takes whole numbers written as such, as Flint's client does:
-- jsonb compares 1.0 equal to 1, so the checks read the number's text.
create or replace function public.valid_role(role jsonb) returns boolean
language sql immutable set search_path = '' as $$
  select jsonb_typeof(role) = 'array' and jsonb_array_length(role) = 3
    and role->0 in ('"caller"', '"arg"')
    and jsonb_typeof(role->1) = 'number' and (role->>1) ~ '^[1-4]$'
    and role->2 in ('"int"', '"bool"', '"word"', '"ref"');
$$;

create or replace function public.valid_shape(s jsonb) returns boolean
language plpgsql immutable set search_path = '' as $$
declare
  t jsonb; r jsonb; e jsonb;
begin
  if jsonb_typeof(s) <> 'array' or jsonb_array_length(s) <> 3 then return false; end if;
  if jsonb_typeof(s->0) <> 'array' or jsonb_array_length(s->0) not between 1 and 6 then return false; end if;
  if jsonb_typeof(s->1) <> 'number' or (s->>1) !~ '^[1-5][0-9][0-9]$' then return false; end if;
  if jsonb_typeof(s->2) <> 'array' or jsonb_array_length(s->2) > 10 then return false; end if;
  for e in select * from jsonb_array_elements(s->2) loop
    if e not in ('"set"', '"add"', '"sub"', '"new"', '"delete"') then return false; end if;
  end loop;
  for t in select * from jsonb_array_elements(s->0) loop
    if jsonb_typeof(t) <> 'array' or jsonb_array_length(t) <> 3 then return false; end if;
    r := t->2;
    if not public.valid_role(t->0) then return false; end if;
    if t->1 not in ('"="', '"!="', '"<"', '"<="', '">"', '">="', '"in"', '"none"', '"notnone"') then
      return false; end if;
    if jsonb_typeof(r) <> 'array' or jsonb_array_length(r) < 1 then return false; end if;
    case r->>0
      when 'path' then
        if jsonb_array_length(r) <> 4 or not public.valid_role(r - 0) then return false; end if;
      when 'none', 'word', 'words' then
        if jsonb_array_length(r) <> 1 then return false; end if;
      when 'bool' then
        if jsonb_array_length(r) <> 2 or jsonb_typeof(r->1) <> 'boolean' then return false; end if;
      when 'int' then
        if jsonb_array_length(r) = 2 then
          if jsonb_typeof(r->1) <> 'number' or (r->>1) not in ('0', '1') then return false; end if;
        elsif jsonb_array_length(r) <> 1 then return false; end if;
      else return false;
    end case;
  end loop;
  return true;
end; $$;

-- Memories: each save is the next version, at most 5 MB, 30 an hour per
-- system and 50 MB per account, for direct saves and CI alike.
create function public.memories_limits() returns trigger
language plpgsql security definer set search_path = '' as $$
declare acct uuid; last integer; size bigint;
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
  select coalesce(sum(octet_length(m.episodes::text) + octet_length(m.rules)), 0) into size
    from public.memories m join public.systems s on s.id = m.system where s.account = acct;
  if size + octet_length(new.episodes::text) + octet_length(new.rules) > 50 * 1024 * 1024 then
    raise exception 'this account''s memories are limited to 50 MB; flint forget frees space';
  end if;
  return new;
end; $$;
revoke all on function public.memories_limits() from public, anon, authenticated;
create trigger memories_limits before insert on public.memories
  for each row execute function public.memories_limits();

-- At most 20 systems per account.
create function public.systems_limit() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  if (select count(*) from public.systems where account = new.account) >= 20 then
    raise exception 'an account is limited to 20 systems; flint forget frees one';
  end if;
  return new;
end; $$;
revoke all on function public.systems_limit() from public, anon, authenticated;
create trigger systems_limit before insert on public.systems
  for each row execute function public.systems_limit();
