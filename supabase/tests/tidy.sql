-- Tests for the Dec 17 tidy: invite tables gone, policies read auth.uid() once,
-- one UPDATE policy on systems that still lets the owner change name and texts
-- and nobody else. Run as the database owner; rolled back.
begin;
create temp table r (n serial, name text, ok boolean);
grant all on r to anon, authenticated; grant usage on sequence r_n_seq to anon, authenticated;

insert into r (name, ok) values ('invites is gone', to_regclass('public.invites') is null);
insert into r (name, ok) values ('invite_requests is gone', to_regclass('public.invite_requests') is null);
insert into r (name, ok) values ('invite_requests_limit is gone', to_regprocedure('public.invite_requests_limit()') is null);
insert into r (name, ok) values ('no policy calls auth.uid() per row',
  not exists (select 1 from pg_policies where schemaname = 'public'
    and (regexp_replace(coalesce(qual, '') || ' ' || coalesce(with_check, ''), '\(\s*SELECT auth\.uid\(\) AS uid\)', '', 'g') ~ 'auth\.uid\(\)')));
insert into r (name, ok) values ('systems has one UPDATE policy',
  (select count(*) from pg_policies where schemaname = 'public' and tablename = 'systems' and cmd = 'UPDATE') = 1);

-- two accounts, one system each
insert into auth.users (id, email, aud, role) values
  ('00000000-0000-0000-0000-0000000000d1', 'd1@test.invalid', 'authenticated', 'authenticated'),
  ('00000000-0000-0000-0000-0000000000d2', 'd2@test.invalid', 'authenticated', 'authenticated');
insert into public.accounts (id) values ('00000000-0000-0000-0000-0000000000d1'), ('00000000-0000-0000-0000-0000000000d2') on conflict do nothing;
insert into public.systems (id, account, name, fingerprint) values
  ('00000000-0000-0000-0000-00000000d101', '00000000-0000-0000-0000-0000000000d1', 'mine', repeat('d', 64)),
  ('00000000-0000-0000-0000-00000000d201', '00000000-0000-0000-0000-0000000000d2', 'theirs', repeat('e', 64));

set local role authenticated;
set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-0000000000d1","role":"authenticated"}';
update public.systems set name = 'renamed', schema_text = 's', config_text = 'c' where id = '00000000-0000-0000-0000-00000000d101';
update public.systems set name = 'taken' where id = '00000000-0000-0000-0000-00000000d201';
reset role;
insert into r (name, ok) values ('the owner can still rename and change texts',
  (select name = 'renamed' and schema_text = 's' and config_text = 'c' from public.systems where id = '00000000-0000-0000-0000-00000000d101'));
insert into r (name, ok) values ('nobody else can change a system',
  (select name = 'theirs' from public.systems where id = '00000000-0000-0000-0000-00000000d201'));

select string_agg(n || case when ok then ' ok ' else ' FAIL ' end || name, chr(10) order by n) as out from r;
rollback;
