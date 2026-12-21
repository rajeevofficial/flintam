-- Tests for CI tokens and mind snapshots. Run as the database owner; rolled back.
begin;
create temp table r (n serial, name text, ok boolean);
grant all on r to anon, authenticated; grant usage on sequence r_n_seq to anon, authenticated;
insert into auth.users (id, email, aud, role) values
  ('00000000-0000-0000-0000-0000000000a1', 'a@test.invalid', 'authenticated', 'authenticated');
insert into public.accounts (id) values ('00000000-0000-0000-0000-0000000000a1') on conflict do nothing;
insert into public.systems (id, account, name, fingerprint) values
  ('00000000-0000-0000-0000-00000000aa01', '00000000-0000-0000-0000-0000000000a1', 'shop', repeat('a', 64)),
  ('00000000-0000-0000-0000-00000000aa02', '00000000-0000-0000-0000-0000000000a1', 'booking', repeat('b', 64));
insert into public.tokens (account, system, hash) values
  ('00000000-0000-0000-0000-0000000000a1', '00000000-0000-0000-0000-00000000aa01', encode(extensions.digest('good-token', 'sha256'), 'hex'));
insert into public.tokens (account, system, hash, revoked) values
  ('00000000-0000-0000-0000-0000000000a1', '00000000-0000-0000-0000-00000000aa02', encode(extensions.digest('old-token', 'sha256'), 'hex'), now());
insert into public.shapes (key, shape, systems, accounts) values
  ('s1', '[1]', 3, 2), ('s2', '[2]', 2, 2), ('s3', '[3]', 5, 1);
create function pg_temp.rejects(q text) returns boolean language plpgsql as $$
begin execute q; return false; exception when others then return true; end $$;

set local role anon;
select set_config('request.jwt.claims', '{"role":"anon"}', true);
do $$ begin
  insert into r (name, ok) values ('a token remembers for its system',
    public.ci_remember('good-token', repeat('a', 64), 'rules v1', '[]') = 1 and public.ci_remember('good-token', repeat('a', 64), 'rules v2', '[]') = 2);
  insert into r (name, ok) values ('a token reads its system''s latest memory',
    (select rules = 'rules v2' from public.ci_memory('good-token', repeat('a', 64))));
  insert into r (name, ok) values ('a wrong token is refused', pg_temp.rejects($q$select public.ci_memory('bad-token', repeat('a', 64))$q$));
  insert into r (name, ok) values ('a revoked token is refused', pg_temp.rejects($q$select public.ci_remember('old-token', repeat('b', 64), 'x', '[]')$q$));
  insert into r (name, ok) values ('a token is refused for another system''s schema',
    pg_temp.rejects($q$select public.ci_memory('good-token', repeat('b', 64))$q$) and pg_temp.rejects($q$select public.ci_remember('good-token', repeat('b', 64), 'x', '[]')$q$));
  insert into r (name, ok) values ('nobody can look up a token''s system', pg_temp.rejects($q$select public.token_system('good-token')$q$));
  insert into r (name, ok) values ('nobody can make a mind version', pg_temp.rejects($q$select public.snapshot_mind('x')$q$));
end $$;
reset role;
insert into r (name, ok) values ('the token wrote nothing to the other system',
  (select count(*) = 0 from public.memories where system = '00000000-0000-0000-0000-00000000aa02'));
create temp table v as select public.snapshot_mind('0.1') as id;
insert into r (name, ok) values ('a snapshot holds no shape that has not joined the library',
  (select jsonb_array_length(library) = 0 from public.mind_versions where id = (select id from v)));
set local role authenticated;
select set_config('request.jwt.claims', '{"role":"authenticated","sub":"00000000-0000-0000-0000-0000000000a1"}', true);
select set_config('request.jwt.claim.sub', '00000000-0000-0000-0000-0000000000a1', true);
do $$ begin
  insert into r (name, ok) values ('an account can revoke its token',
    not pg_temp.rejects($q$update public.tokens set revoked = now() where system = '00000000-0000-0000-0000-00000000aa01'$q$));
  insert into r (name, ok) values ('a revoked token stays revoked',
    pg_temp.rejects($q$update public.tokens set revoked = null where system = '00000000-0000-0000-0000-00000000aa02'$q$));
end $$;
reset role;
insert into r (name, ok) values ('the revoked token is still revoked',
  (select revoked is not null from public.tokens where system = '00000000-0000-0000-0000-00000000aa02'));
select n, name, ok from r order by n;
rollback;
