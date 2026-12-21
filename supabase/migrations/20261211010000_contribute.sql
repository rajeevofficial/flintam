-- Contributing rule shapes to the shared library.
-- A database function, not an edge function: it takes the caller from the
-- sign-in token (auth.uid()), so no service-role key is needed anywhere.
-- A shape is exactly the name-free form Flint makes: [tests, code, effects].

create function public.valid_role(role jsonb) returns boolean
language sql immutable set search_path = '' as $$
  select jsonb_typeof(role) = 'array' and jsonb_array_length(role) = 3
    and role->0 in ('"caller"', '"arg"')
    and jsonb_typeof(role->1) = 'number' and role->1 in ('1', '2', '3', '4')
    and role->2 in ('"int"', '"bool"', '"word"', '"ref"');
$$;

create function public.valid_shape(s jsonb) returns boolean
language plpgsql immutable set search_path = '' as $$
declare
  t jsonb; r jsonb; e jsonb;
begin
  if jsonb_typeof(s) <> 'array' or jsonb_array_length(s) <> 3 then return false; end if;
  if jsonb_typeof(s->0) <> 'array' or jsonb_array_length(s->0) not between 1 and 6 then return false; end if;
  if jsonb_typeof(s->1) <> 'number' or (s->>1)::numeric not between 100 and 599
     or (s->>1)::numeric <> trunc((s->>1)::numeric) then return false; end if;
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
          if r->1 not in ('0', '1') then return false; end if;
        elsif jsonb_array_length(r) <> 1 then return false; end if;
      else return false;
    end case;
  end loop;
  return true;
end; $$;

create function public.contribute(target uuid, shapes jsonb) returns integer
language plpgsql security definer set search_path = '' as $$
declare
  me uuid := auth.uid();
  s jsonb; k text; added integer := 0;
begin
  if me is null then raise exception 'sign in first'; end if;
  if not exists (select 1 from public.systems where id = target and account = me) then
    raise exception 'not your system';
  end if;
  if jsonb_typeof(shapes) <> 'array' or jsonb_array_length(shapes) not between 1 and 500 then
    raise exception 'send 1 to 500 shapes';
  end if;
  -- each call stamps its rows with the same transaction time, so distinct times count calls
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

revoke all on function public.valid_shape(jsonb) from public, anon, authenticated;
revoke all on function public.valid_role(jsonb) from public, anon, authenticated;
revoke all on function public.contribute(uuid, jsonb) from public, anon;
grant execute on function public.contribute(uuid, jsonb) to authenticated;
