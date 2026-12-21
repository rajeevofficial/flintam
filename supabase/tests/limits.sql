-- Tests for the limits from the security review. Run as the database owner; rolled back.
begin;
create temp table r (n serial, name text, ok boolean);
grant all on r to anon, authenticated; grant usage on sequence r_n_seq to anon, authenticated;
insert into auth.users (id, email, aud, role) values
  ('00000000-0000-0000-0000-0000000000a1', 'a@test.invalid', 'authenticated', 'authenticated');
insert into public.accounts (id) values ('00000000-0000-0000-0000-0000000000a1') on conflict do nothing;
insert into public.systems (id, account, name, fingerprint) values
  ('00000000-0000-0000-0000-00000000aa01', '00000000-0000-0000-0000-0000000000a1', 'shop', repeat('a', 64));
create function pg_temp.rejects(q text) returns boolean language plpgsql as $$
begin execute q; return false; exception when others then return true; end $$;

-- the shape grammar takes whole numbers only, as Flint's client does
insert into r (name, ok) values ('a shape with code 201 is valid',
  public.valid_shape('[[[["arg", 2, "int"], ">=", ["path", "arg", 1, "int"]]], 201, ["new"]]'));
insert into r (name, ok) values ('a code written 201.0 is refused',
  not public.valid_shape('[[[["arg", 2, "int"], ">=", ["path", "arg", 1, "int"]]], 201.0, ["new"]]'));
insert into r (name, ok) values ('a role index written 1.0 is refused',
  not public.valid_shape('[[[["arg", 1.0, "int"], "=", ["int"]]], 200, []]'));
insert into r (name, ok) values ('a value written 1.0 is refused',
  not public.valid_shape('[[[["arg", 1, "int"], "=", ["int", 1.0]]], 200, []]'));

set local role authenticated;
select set_config('request.jwt.claims', '{"role":"authenticated","sub":"00000000-0000-0000-0000-0000000000a1"}', true);
do $$
declare i int;
begin
  insert into r (name, ok) values ('the first memory is version 1',
    not pg_temp.rejects($q$insert into public.memories (system, version, rules, episodes) values ('00000000-0000-0000-0000-00000000aa01', 1, 'r', '[]')$q$));
  insert into r (name, ok) values ('a skipped version is refused',
    pg_temp.rejects($q$insert into public.memories (system, version, rules, episodes) values ('00000000-0000-0000-0000-00000000aa01', 3, 'r', '[]')$q$));
  insert into r (name, ok) values ('the largest version is refused',
    pg_temp.rejects($q$insert into public.memories (system, version, rules, episodes) values ('00000000-0000-0000-0000-00000000aa01', 2147483647, 'r', '[]')$q$));
  insert into r (name, ok) values ('episodes over 5 MB are refused',
    pg_temp.rejects($q$insert into public.memories (system, version, rules, episodes) values ('00000000-0000-0000-0000-00000000aa01', 2, 'r', jsonb_build_array(repeat('x', 6000000)))$q$));
  for i in 2..30 loop
    insert into public.memories (system, version, rules, episodes) values ('00000000-0000-0000-0000-00000000aa01', i, 'r', '[]');
  end loop;
  insert into r (name, ok) values ('the 31st memory in an hour is refused',
    pg_temp.rejects($q$insert into public.memories (system, version, rules, episodes) values ('00000000-0000-0000-0000-00000000aa01', 31, 'r', '[]')$q$));
  for i in 2..20 loop
    insert into public.systems (name, fingerprint) values ('s' || i, repeat(to_hex(i % 16), 64 - 2) || lpad(to_hex(i), 2, '0'));
  end loop;
  insert into r (name, ok) values ('the 21st system of an account is refused',
    pg_temp.rejects($q$insert into public.systems (name, fingerprint) values ('s21', repeat('f', 64))$q$));
end $$;
reset role;
select string_agg(n || case when ok then ' ok ' else ' FAIL ' end || name, chr(10) order by n) as out from r;
rollback;
