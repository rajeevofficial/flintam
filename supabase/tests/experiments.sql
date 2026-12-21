-- Tests for stored experiments and fixed marks. Run as owner; rolled back.
begin;
create temp table r (n serial, name text, ok boolean);
grant all on r to anon, authenticated; grant usage on sequence r_n_seq to anon, authenticated;
create function pg_temp.rejects(q text) returns boolean language plpgsql as $$
begin execute q; return false; exception when others then return true; end $$;
create function pg_temp.as_user(u text) returns void language sql as $$
  select set_config('request.jwt.claims', json_build_object('role','authenticated','sub',u)::text, true); $$;
create function pg_temp.sqlstate(q text) returns text language plpgsql as $$
begin execute q; return ''; exception when others then return sqlstate || ' ' || sqlerrm; end $$;
grant all on function pg_temp.rejects(text), pg_temp.as_user(text), pg_temp.sqlstate(text) to authenticated;

insert into auth.users (id, email, aud, role, email_confirmed_at)
select ('00000000-0000-0000-0000-0000000000' || lpad(to_hex(i), 2, '0'))::uuid, 'u' || i || '@test.invalid', 'authenticated', 'authenticated', now()
from generate_series(1, 2) i;
insert into public.systems (id, account, name, fingerprint) values
  ('aaaaaaaa-0000-0000-0000-000000000001', '00000000-0000-0000-0000-000000000001', 'shop', repeat('a', 64)),
  ('bbbbbbbb-0000-0000-0000-000000000002', '00000000-0000-0000-0000-000000000002', 'mine', repeat('b', 64));

set local role authenticated;
select pg_temp.as_user('00000000-0000-0000-0000-000000000001');
insert into r (name, ok) values ('an account stores an experiment on its own system',
  not pg_temp.rejects($q$insert into public.experiments (system, question, short, answer, origin)
    values ('aaaaaaaa-0000-0000-0000-000000000001', 'What if a refund is repeated?', 'double refund', '{"status":409}', '{"from":"ask"}')$q$));
insert into r (name, ok) values ('an account stores a fixed mark on its own system',
  not pg_temp.rejects($q$insert into public.marks (system, finding)
    values ('aaaaaaaa-0000-0000-0000-000000000001', 'cancel crashes')$q$));
insert into r (name, ok) values ('it cannot store an experiment on another account''s system',
  pg_temp.rejects($q$insert into public.experiments (system, question, short, answer)
    values ('bbbbbbbb-0000-0000-0000-000000000002', 'q', 's', '{}')$q$));

select pg_temp.as_user('00000000-0000-0000-0000-000000000002');
insert into r (name, ok) values ('another account sees neither the experiment nor the mark',
  (select count(*) from public.experiments) = 0 and (select count(*) from public.marks) = 0);
insert into r (name, ok) values ('another account cannot store an experiment on a system that is not theirs',
  pg_temp.rejects($q$insert into public.experiments (system, question, short, answer)
    values ('aaaaaaaa-0000-0000-0000-000000000001', 'q', 's', '{}')$q$));
insert into r (name, ok) values ('another account cannot mark on a system that is not theirs',
  pg_temp.rejects($q$insert into public.marks (system, finding)
    values ('aaaaaaaa-0000-0000-0000-000000000001', 'x')$q$));
delete from public.experiments; delete from public.marks;
reset role;
insert into r (name, ok) values ('another account cannot delete them',
  (select count(*) from public.experiments) = 1 and (select count(*) from public.marks) = 1);

set local role authenticated;
select pg_temp.as_user('00000000-0000-0000-0000-000000000001');
insert into r (name, ok) values ('an oversize answer is refused by the size check',
  pg_temp.sqlstate($q$insert into public.experiments (system, question, short, answer)
    values ('aaaaaaaa-0000-0000-0000-000000000001', 'q', 's',
      jsonb_build_object('x', (select string_agg(md5(i::text), '') from generate_series(1, 700) i)))$q$) like '23514%');
insert into r (name, ok) values ('an answer just under the limit is accepted',
  not pg_temp.rejects($q$insert into public.experiments (system, question, short, answer)
    values ('aaaaaaaa-0000-0000-0000-000000000001', 'q', 'big',
      jsonb_build_object('x', (select string_agg(md5(i::text), '') from generate_series(1, 590) i)))$q$));
delete from public.experiments where short = 'big';
do $$ declare i int; begin
  for i in 2..200 loop
    insert into public.experiments (system, question, short, answer)
    values ('aaaaaaaa-0000-0000-0000-000000000001', 'q' || i, 's' || i, '{}');
  end loop;
  insert into r (name, ok) values ('the 201st experiment is refused',
    pg_temp.sqlstate($q$insert into public.experiments (system, question, short, answer)
      values ('aaaaaaaa-0000-0000-0000-000000000001', 'q', 's', '{}')$q$) like '%limited to 200 experiments%');
end $$;
do $$ declare i int; begin
  for i in 2..1000 loop
    insert into public.marks (system, finding) values ('aaaaaaaa-0000-0000-0000-000000000001', 'f' || i);
  end loop;
  insert into r (name, ok) values ('the 1001st mark is refused',
    pg_temp.sqlstate($q$insert into public.marks (system, finding)
      values ('aaaaaaaa-0000-0000-0000-000000000001', 'one too many')$q$) like '%limited to 1000 marks%');
end $$;
insert into r (name, ok) values ('an experiment cannot be updated',
  pg_temp.sqlstate($q$update public.experiments set short = 'x'$q$) like '42501%');
reset role;
delete from public.systems where id = 'aaaaaaaa-0000-0000-0000-000000000001';
insert into r (name, ok) values ('deleting a system removes its experiments and marks',
  not exists (select 1 from public.experiments where system = 'aaaaaaaa-0000-0000-0000-000000000001')
  and not exists (select 1 from public.marks where system = 'aaaaaaaa-0000-0000-0000-000000000001'));
select string_agg(n || case when ok then ' ok ' else ' not ok ' end || name, chr(10) order by n) as out from r;
rollback;
