-- Tests for contribute(). Run as the database owner; everything is rolled back.
begin;
create temp table r (n serial, name text, ok boolean);
grant all on r to anon, authenticated; grant usage on sequence r_n_seq to anon, authenticated;
insert into auth.users (id, email, aud, role) values
  ('00000000-0000-0000-0000-0000000000a1', 'a@test.invalid', 'authenticated', 'authenticated'),
  ('00000000-0000-0000-0000-0000000000b2', 'b@test.invalid', 'authenticated', 'authenticated');
insert into public.accounts (id) values
  ('00000000-0000-0000-0000-0000000000a1'), ('00000000-0000-0000-0000-0000000000b2') on conflict do nothing;
insert into public.systems (id, account, name, fingerprint) values
  ('00000000-0000-0000-0000-00000000aa01', '00000000-0000-0000-0000-0000000000a1', 'shop', repeat('a', 64)),
  ('00000000-0000-0000-0000-00000000aa02', '00000000-0000-0000-0000-0000000000a1', 'booking', repeat('b', 64)),
  ('00000000-0000-0000-0000-00000000bb01', '00000000-0000-0000-0000-0000000000b2', 'workspace', repeat('c', 64));
create function pg_temp.as_user(u text) returns void language sql as $$
  select set_config('request.jwt.claims', json_build_object('sub', u, 'role', 'authenticated')::text, true);
$$;
create function pg_temp.good() returns jsonb language sql as $$
  select '[[[["arg", 2, "int"], ">=", ["path", "arg", 1, "int"]]], 201, ["new", "sub"]]'::jsonb $$;
create function pg_temp.rejects(sys text, shapes jsonb) returns boolean language plpgsql as $$
begin perform public.contribute(sys::uuid, shapes); return false;
exception when others then return true; end $$;

set local role authenticated;
select pg_temp.as_user('00000000-0000-0000-0000-0000000000a1');
do $$ begin
  insert into r (name, ok) values ('a shape Flint makes is taken',
    public.contribute('00000000-0000-0000-0000-00000000aa01', jsonb_build_array(pg_temp.good())) = 1);
  insert into r (name, ok) values ('the same system again counts nothing',
    public.contribute('00000000-0000-0000-0000-00000000aa01', jsonb_build_array(pg_temp.good(), pg_temp.good())) = 0);
  insert into r (name, ok) values ('a second system of a counts',
    public.contribute('00000000-0000-0000-0000-00000000aa02', jsonb_build_array(pg_temp.good())) = 1);
  insert into r (name, ok) values ('2 systems from 1 account stay hidden',
    (select count(*) = 0 from public.shapes));
  insert into r (name, ok) values ('a word in a shape is refused', pg_temp.rejects('00000000-0000-0000-0000-00000000aa01',
    '[[[[["arg", 1, "word"], "=", ["word", "paid"]]], 200, []]]'));
  insert into r (name, ok) values ('a number other than 0 or 1 is refused', pg_temp.rejects('00000000-0000-0000-0000-00000000aa01',
    '[[[[["arg", 1, "int"], "<", ["int", 5]]], 409, []]]'));
  insert into r (name, ok) values ('a record name as a path root is refused', pg_temp.rejects('00000000-0000-0000-0000-00000000aa01',
    '[[[[["order", 1, "int"], "<", ["int", 1]]], 409, []]]'));
  insert into r (name, ok) values ('a made-up effect is refused', pg_temp.rejects('00000000-0000-0000-0000-00000000aa01',
    '[[[[["arg", 1, "int"], "<", ["int", 1]]], 409, ["email me"]]]'));
  insert into r (name, ok) values ('one bad shape refuses the whole call', pg_temp.rejects('00000000-0000-0000-0000-00000000aa01',
    jsonb_build_array(pg_temp.good(), '"hello"'::jsonb)));
  insert into r (name, ok) values ('an empty call is refused', pg_temp.rejects('00000000-0000-0000-0000-00000000aa01', '[]'));
  insert into r (name, ok) values ('a cannot contribute for b''s system', pg_temp.rejects('00000000-0000-0000-0000-00000000bb01',
    jsonb_build_array(pg_temp.good())));
end $$;

select pg_temp.as_user('00000000-0000-0000-0000-0000000000b2');
do $$ begin
  perform public.contribute('00000000-0000-0000-0000-00000000bb01', jsonb_build_array(pg_temp.good()));
  insert into r (name, ok) values ('3 systems from 2 accounts stay out of the library',
    (select count(*) = 0 from public.shapes));
end $$;

reset role;
-- 25 earlier calls by b in the last hour, one shape each
insert into public.shapes (key, shape) select 'k' || g, '[]' from generate_series(1, 25) g;
insert into public.contributions (shape, system, account, created)
  select 'k' || g, '00000000-0000-0000-0000-00000000bb01', '00000000-0000-0000-0000-0000000000b2',
         now() - make_interval(mins => g) from generate_series(1, 25) g;
set local role authenticated;
select pg_temp.as_user('00000000-0000-0000-0000-0000000000b2');
do $$ begin
  insert into r (name, ok) values ('20 calls an hour, then refused', pg_temp.rejects('00000000-0000-0000-0000-00000000bb01',
    jsonb_build_array(pg_temp.good())));
end $$;

reset role;
set local role anon;
select set_config('request.jwt.claims', '{"role":"anon"}', true);
do $$ begin
  insert into r (name, ok) values ('anyone cannot contribute', pg_temp.rejects('00000000-0000-0000-0000-00000000aa01',
    jsonb_build_array(pg_temp.good())));
end $$;
reset role;
select n, name, ok from r order by n;
rollback;
