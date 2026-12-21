-- Tests for FlintAM Cloud: open sign-up, samples, inventions, library. Run as owner; rolled back.
begin;
create temp table r (n serial, name text, ok boolean);
grant all on r to anon, authenticated; grant usage on sequence r_n_seq to anon, authenticated;
create function pg_temp.rejects(q text) returns boolean language plpgsql as $$
begin execute q; return false; exception when others then return true; end $$;
create function pg_temp.err(q text) returns text language plpgsql as $$
begin execute q; return ''; exception when others then return sqlerrm; end $$;
create function pg_temp.as_user(u text) returns void language sql as $$
  select set_config('request.jwt.claims', json_build_object('role','authenticated','sub',u)::text, true); $$;

insert into auth.users (id, email, aud, role, email_confirmed_at)
select ('00000000-0000-0000-0000-0000000000' || lpad(to_hex(i), 2, '0'))::uuid, 'u' || i || '@test.invalid', 'authenticated', 'authenticated', now()
from generate_series(1, 6) i;
insert into r (name, ok) values ('signing in creates an account',
  (select count(*) from public.accounts where id::text like '00000000-0000-0000-0000-0000000000%') = 6);
-- accounts 1..5 are over a week old, account 6 is new
update public.accounts set created = now() - interval '8 days'
  where id::text between '00000000-0000-0000-0000-000000000001' and '00000000-0000-0000-0000-000000000005';
grant all on function pg_temp.rejects(text), pg_temp.err(text), pg_temp.as_user(text) to authenticated;

set local role authenticated;
select pg_temp.as_user('00000000-0000-0000-0000-000000000001');
insert into r (name, ok) values ('interest takes app and invent',
  not pg_temp.rejects($q$update public.accounts set interest = '{app,invent}' where id = auth.uid()$q$));
insert into r (name, ok) values ('interest refuses other words',
  pg_temp.rejects($q$update public.accounts set interest = '{x}' where id = auth.uid()$q$));
insert into r (name, ok) values ('a system stores its schema and settings',
  not pg_temp.rejects($q$insert into public.systems (name, fingerprint, schema_text, config_text) values ('shop', repeat('a', 64), 'record order', 'base = "x"')$q$));
insert into r (name, ok) values ('an invention is saved',
  not pg_temp.rejects($q$insert into public.inventions (name, game, report) values ('keys', 'game', '{}')$q$));
do $$ declare i int; begin
  for i in 2..20 loop
    insert into public.systems (name, fingerprint) values ('s' || i, repeat('b', 62) || lpad(to_hex(i), 2, '0'));
  end loop;
  insert into r (name, ok) values ('the 21st own system is refused',
    pg_temp.rejects($q$insert into public.systems (name, fingerprint) values ('s21', repeat('c', 64))$q$));
  insert into r (name, ok) values ('a sample system beyond 20 is accepted',
    not pg_temp.rejects($q$insert into public.systems (name, fingerprint, sample) values ('Sample shop', repeat('d', 64), true)$q$));
  insert into r (name, ok) values ('two more sample systems are accepted',
    not pg_temp.rejects($q$insert into public.systems (name, fingerprint, sample) values ('Sample booking', repeat('e', 64), true)$q$)
    and not pg_temp.rejects($q$insert into public.systems (name, fingerprint, sample) values ('Sample workspace', repeat('f', 64), true)$q$));
  insert into r (name, ok) values ('a fourth sample system is refused',
    pg_temp.rejects($q$insert into public.systems (name, fingerprint, sample) values ('Sample x', repeat('9', 64), true)$q$));
  insert into r (name, ok) values ('a sample system cannot share shapes',
    pg_temp.err(format('select public.contribute(%L, %L)',
      (select id from public.systems where sample limit 1), '[[[["arg", 1, "int"], "=", ["int"]]], 200, []]'))
    like '%sample systems%');
  for i in 1..99 loop insert into public.inventions (name, game) values ('g' || i, 'g'); end loop;
  insert into r (name, ok) values ('the 101st invention is refused',
    pg_temp.rejects($q$insert into public.inventions (name, game) values ('g', 'g')$q$));
end $$;
select pg_temp.as_user('00000000-0000-0000-0000-000000000002');
insert into r (name, ok) values ('another account sees no inventions of others',
  (select count(*) from public.inventions) = 0);
insert into r (name, ok) values ('mind versions are readable when signed in',
  not pg_temp.rejects('select * from public.mind_versions'));

-- library: one shape from 9 systems across accounts 2..4 (old) and 6 (new)
reset role;
create temp table sh as select '[[[["arg", 1, "int"], "=", ["int", 0]]], 409, []]'::jsonb s;
grant select on sh to authenticated;
set local role authenticated;
do $$ declare u text; i int := 0; begin
  foreach u in array array['02','03','04','06','02','03','04','02','03'] loop
    i := i + 1;
    perform pg_temp.as_user('00000000-0000-0000-0000-0000000000' || u);
    insert into public.systems (name, fingerprint) values ('lib' || i, repeat('e', 62) || lpad(to_hex(i), 2, '0'));
    perform public.contribute((select id from public.systems where name = 'lib' || i), jsonb_build_array((select s from sh)));
  end loop;
end $$;
select pg_temp.as_user('00000000-0000-0000-0000-000000000004');
insert into r (name, ok) values ('9 systems from 3 old accounts: not in the library',
  (select count(*) from public.shapes) = 0);
do $$ begin
  perform pg_temp.as_user('00000000-0000-0000-0000-000000000001');
  perform public.contribute((select id from public.systems where name = 'shop'), jsonb_build_array((select s from sh)));
end $$;
select pg_temp.as_user('00000000-0000-0000-0000-000000000004');
insert into r (name, ok) values ('10 systems from 4 old accounts: not in the library',
  (select count(*) from public.shapes) = 0);
do $$ begin
  perform pg_temp.as_user('00000000-0000-0000-0000-000000000005');
  insert into public.systems (name, fingerprint) values ('lib10', repeat('e', 64));
  perform public.contribute((select id from public.systems where name = 'lib10'), jsonb_build_array((select s from sh)));
end $$;
select pg_temp.as_user('00000000-0000-0000-0000-000000000004');
insert into r (name, ok) values ('11 systems from 5 old accounts: in the library',
  (select count(*) from public.shapes) = 1);
reset role;
create temp table v as select public.snapshot_mind('0.2') as id;
insert into r (name, ok) values ('a snapshot holds the shape that joined',
  (select jsonb_array_length(library) = 1 from public.mind_versions where id = (select id from v)));
set local role authenticated;
select pg_temp.as_user('00000000-0000-0000-0000-000000000005');
select public.delete_account();
reset role;
insert into r (name, ok) values ('delete_account removes the person and their account',
  not exists (select 1 from auth.users where id = '00000000-0000-0000-0000-000000000005')
  and not exists (select 1 from public.accounts where id = '00000000-0000-0000-0000-000000000005'));
select string_agg(n || case when ok then ' ok ' else ' FAIL ' end || name, chr(10) order by n) as out from r;
rollback;
