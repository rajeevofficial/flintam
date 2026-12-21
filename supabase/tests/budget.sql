-- Tests for the one storage budget (Dec 18). Run as the database owner; rolled back.
begin;
create temp table r (n serial, name text, ok boolean);
grant all on r to anon, authenticated; grant usage on sequence r_n_seq to anon, authenticated;
insert into auth.users (id, email, aud, role) values
  ('00000000-0000-0000-0000-0000000000b1', 'b@test.invalid', 'authenticated', 'authenticated'),
  ('00000000-0000-0000-0000-0000000000b2', 'c@test.invalid', 'authenticated', 'authenticated');
insert into public.accounts (id) values ('00000000-0000-0000-0000-0000000000b1'), ('00000000-0000-0000-0000-0000000000b2') on conflict do nothing;
insert into public.systems (id, account, name, fingerprint) values
  ('00000000-0000-0000-0000-00000000bb01', '00000000-0000-0000-0000-0000000000b1', 'shop', repeat('b', 64)),
  ('00000000-0000-0000-0000-00000000bb02', '00000000-0000-0000-0000-0000000000b2', 'other', repeat('c', 64));
create function pg_temp.rejects(q text) returns boolean language plpgsql as $$
begin execute q; return false; exception when others then return true; end $$;
create function pg_temp.fails_with(q text, msg text) returns boolean language plpgsql as $$
begin execute q; return false; exception when others then return sqlerrm like msg; end $$;

set local role authenticated;
select set_config('request.jwt.claims', '{"role":"authenticated","sub":"00000000-0000-0000-0000-0000000000b1"}', true);
do $$
declare i int;
begin
  -- 52 inventions of ~199 KB and one 130 KB memory leave about 7 KB of the 10 MB
  for i in 1..52 loop
    insert into public.inventions (name, game, report) values ('g' || i, repeat('x', 199000), '{}');
  end loop;
  insert into public.memories (system, version, rules, episodes) values ('00000000-0000-0000-0000-00000000bb01', 1, repeat('r', 130000), '[]');
  insert into r (name, ok) values ('inventions now count toward the 10 MB',
    pg_temp.fails_with($q$insert into public.inventions (name, game, report) values ('big', repeat('x', 199000), '{}')$q$, '%limited to 10 MB%'));
  insert into r (name, ok) values ('a memory is refused once inventions use the budget',
    pg_temp.fails_with($q$insert into public.memories (system, version, rules, episodes) values ('00000000-0000-0000-0000-00000000bb01', 2, repeat('r', 500000), '[]')$q$, '%limited to 10 MB%'));
  insert into r (name, ok) values ('a large schema is refused once the budget is used',
    pg_temp.fails_with($q$update public.systems set schema_text = repeat('s', 199000) where id = '00000000-0000-0000-0000-00000000bb01'$q$, '%limited to 10 MB%'));
  insert into r (name, ok) values ('an experiment is refused once the budget is used',
    pg_temp.fails_with($q$insert into public.experiments (system, question, short, answer) values ('00000000-0000-0000-0000-00000000bb01', 'q', 's', jsonb_build_object('t', repeat('a', 19000)))$q$, '%limited to 10 MB%'));
  insert into r (name, ok) values ('a small memory still fits',
    not pg_temp.rejects($q$insert into public.memories (system, version, rules, episodes) values ('00000000-0000-0000-0000-00000000bb01', 2, 'r', '[]')$q$));
  insert into r (name, ok) values ('shrinking a system''s files is always allowed',
    not pg_temp.rejects($q$update public.systems set name = 's' where id = '00000000-0000-0000-0000-00000000bb01'$q$));
  insert into r (name, ok) values ('Account''s memory bar counts everything kept',
    public.memory_size() > 52 * 199000 + 130000);
  for i in 1..20 loop
    insert into public.tokens (system, hash) values ('00000000-0000-0000-0000-00000000bb01', lpad(to_hex(i), 64, '0'));
  end loop;
  insert into r (name, ok) values ('the 21st live token is refused',
    pg_temp.fails_with($q$insert into public.tokens (system, hash) values ('00000000-0000-0000-0000-00000000bb01', repeat('e', 64))$q$, '%20 tokens%'));
  update public.tokens set revoked = now() where id = (select id from public.tokens where revoked is null limit 1);
  insert into r (name, ok) values ('revoking one frees a place',
    not pg_temp.rejects($q$insert into public.tokens (system, hash) values ('00000000-0000-0000-0000-00000000bb01', repeat('e', 64))$q$));
end $$;
-- another account is not touched by the first one's budget
select set_config('request.jwt.claims', '{"role":"authenticated","sub":"00000000-0000-0000-0000-0000000000b2"}', true);
do $$ begin
  insert into r (name, ok) values ('another account keeps its own budget',
    not pg_temp.rejects($q$insert into public.inventions (name, game, report) values ('g', repeat('x', 199000), '{}')$q$));
  insert into r (name, ok) values ('memory_size shows only the caller''s own',
    public.memory_size() between 199000 and 210000);
end $$;
reset role;
insert into r (name, ok) values ('the budget helpers cannot be called by users',
  not has_function_privilege('authenticated', 'public.account_bytes(uuid)', 'execute')
  and not has_function_privilege('authenticated', 'public.check_budget(uuid, bigint)', 'execute'));
select string_agg(n || case when ok then ' ok ' else ' FAIL ' end || name, chr(10) order by n) as out from r;
rollback;
