-- Access tests for the hosted mind. Run as the database owner; everything is
-- rolled back. Each row of the result is one check, and every "ok" must be true.
begin;
create temp table r (n serial, name text, ok boolean);
grant all on r to anon, authenticated; grant usage on sequence r_n_seq to anon, authenticated;

insert into auth.users (id, email, aud, role) values
  ('00000000-0000-0000-0000-0000000000a1', 'a@test.invalid', 'authenticated', 'authenticated'),
  ('00000000-0000-0000-0000-0000000000b2', 'b@test.invalid', 'authenticated', 'authenticated'),
  ('00000000-0000-0000-0000-0000000000c3', 'c@test.invalid', 'authenticated', 'authenticated');
insert into public.shapes (key, shape, systems, accounts) values
  ('hidden', '{}', 2, 1), ('shared', '{}', 3, 2);

create function pg_temp.as_user(u text) returns void language sql as $$
  select set_config('request.jwt.claims', json_build_object('sub', u, 'role', 'authenticated')::text, true);
$$;

-- user a
set local role authenticated;
select pg_temp.as_user('00000000-0000-0000-0000-0000000000a1');
do $$ declare sid uuid; begin
  insert into r (name, ok) values ('a has an account from signing in', (select count(*) = 1 from public.accounts));
  insert into public.systems (name, fingerprint) values ('shop', repeat('a', 64)) returning id into sid;
  perform set_config('test.sid', sid::text, true);
  insert into public.memories (system, version, rules, episodes) values (sid, 1, 'rules', '[]');
  insert into public.tokens (system, hash) values (sid, repeat('f', 64));
  insert into r (name, ok) values ('a sees no shape that has not joined the library',
    (select count(*) = 0 from public.shapes));
  begin insert into public.shapes (key, shape) values ('fake', '{}');
    insert into r (name, ok) values ('a cannot write shapes', false);
  exception when others then insert into r (name, ok) values ('a cannot write shapes', true); end;
  begin update public.shapes set systems = 99;
    insert into r (name, ok) values ('a cannot change shape counts', false);
  exception when others then insert into r (name, ok) values ('a cannot change shape counts', true); end;
  begin perform hash from public.tokens;
    insert into r (name, ok) values ('a cannot read token hashes', false);
  exception when others then insert into r (name, ok) values ('a cannot read token hashes', true); end;
  begin perform 1 from public.invites;
    insert into r (name, ok) values ('a cannot read invites', false);
  exception when others then insert into r (name, ok) values ('a cannot read invites', true); end;
end $$;

-- user b
select pg_temp.as_user('00000000-0000-0000-0000-0000000000b2');
do $$ begin
  insert into r (name, ok) values ('b sees no system of a', (select count(*) = 0 from public.systems));
  insert into r (name, ok) values ('b sees no memory of a', (select count(*) = 0 from public.memories));
  insert into r (name, ok) values ('b sees no token of a', (select count(*) = 0 from public.tokens));
  begin insert into public.memories (system, version, rules, episodes) values
    (current_setting('test.sid')::uuid, 2, 'evil', '[]');
    insert into r (name, ok) values ('b cannot add to a''s memory', false);
  exception when others then insert into r (name, ok) values ('b cannot add to a''s memory', true); end;
  begin insert into public.tokens (system, hash) values (current_setting('test.sid')::uuid, repeat('e', 64));
    insert into r (name, ok) values ('b cannot make a token for a''s system', false);
  exception when others then insert into r (name, ok) values ('b cannot make a token for a''s system', true); end;
  begin insert into public.systems (account, name, fingerprint) values
    ('00000000-0000-0000-0000-0000000000a1', 'x', repeat('b', 64));
    insert into r (name, ok) values ('b cannot add a system to a''s account', false);
  exception when others then insert into r (name, ok) values ('b cannot add a system to a''s account', true); end;
  delete from public.memories; delete from public.systems;
end $$;

-- anonymous visitor
reset role;
set local role anon;
select set_config('request.jwt.claims', '{"role":"anon"}', true);
do $$ begin
  begin insert into public.invite_requests (email, note) values ('someone@example.org', 'hello');
    insert into r (name, ok) values ('anyone cannot write invite requests', false);
  exception when others then insert into r (name, ok) values ('anyone cannot write invite requests', true); end;
  begin perform 1 from public.invite_requests;
    insert into r (name, ok) values ('anyone cannot read invite requests', false);
  exception when others then insert into r (name, ok) values ('anyone cannot read invite requests', true); end;
  begin perform 1 from public.shapes;
    insert into r (name, ok) values ('anyone cannot read shapes', false);
  exception when others then insert into r (name, ok) values ('anyone cannot read shapes', true); end;
end $$;

reset role;
-- a's data survived b's delete attempt
insert into r (name, ok) values ('b''s deletes left a''s rows',
  (select count(*) = 1 from public.memories where system = current_setting('test.sid')::uuid));
select n, name, ok from r order by n;
rollback;
