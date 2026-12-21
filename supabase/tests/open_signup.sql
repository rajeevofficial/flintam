-- Tests for the open sign-up limits. Run as the database owner; rolled back.
begin;
create temp table r (n serial, name text, ok boolean);
grant all on r to anon, authenticated; grant usage on sequence r_n_seq to anon, authenticated;
create function pg_temp.rejects(q text) returns boolean language plpgsql as $$
begin execute q; return false; exception when others then return true; end $$;

-- six accounts: five confirmed and a week old, one confirmed but new
insert into auth.users (id, email, aud, role, email_confirmed_at)
select ('00000000-0000-0000-0000-0000000000b' || i)::uuid, 'b' || i || '@test.invalid', 'authenticated', 'authenticated', now()
from generate_series(1, 6) i;
insert into public.accounts (id, created)
select ('00000000-0000-0000-0000-0000000000b' || i)::uuid, case when i <= 5 then now() - interval '8 days' else now() end
from generate_series(1, 6) i on conflict (id) do update set created = excluded.created;
insert into public.systems (id, account, name, fingerprint)
select ('00000000-0000-0000-0000-00000000b' || a || '0' || s)::uuid, ('00000000-0000-0000-0000-0000000000b' || a)::uuid, 's', repeat(a::text, 62) || '0' || s
from generate_series(1, 6) a, generate_series(1, 2) s;
insert into public.shapes (key, shape) values ('k1', '[]'), ('k2', '[]'), ('k3', '[]');
-- k1: 10 systems from the 5 old accounts
insert into public.contributions (shape, system, account)
select 'k1', ('00000000-0000-0000-0000-00000000b' || a || '0' || s)::uuid, ('00000000-0000-0000-0000-0000000000b' || a)::uuid
from generate_series(1, 5) a, generate_series(1, 2) s;
-- k2: 10 systems, but from 4 old accounts and the new one
insert into public.contributions (shape, system, account)
select 'k2', ('00000000-0000-0000-0000-00000000b' || a || '0' || s)::uuid, ('00000000-0000-0000-0000-0000000000b' || a)::uuid
from generate_series(2, 6) a, generate_series(1, 2) s;
-- k3: the old rule's bar, 5 systems from 3 accounts
insert into public.contributions (shape, system, account)
select 'k3', ('00000000-0000-0000-0000-00000000b' || a || '0' || s)::uuid, ('00000000-0000-0000-0000-0000000000b' || a)::uuid
from generate_series(1, 3) a, generate_series(1, 2) s where not (a = 3 and s = 2);
insert into r (name, ok) values ('10 systems from 5 week-old accounts join', public.shape_joined('k1'));
insert into r (name, ok) values ('an account under a week old does not count', not public.shape_joined('k2'));
insert into r (name, ok) values ('5 systems from 3 accounts no longer join', not public.shape_joined('k3'));
update auth.users set email_confirmed_at = null where id = '00000000-0000-0000-0000-0000000000b1';
insert into r (name, ok) values ('an unconfirmed account does not count', not public.shape_joined('k1'));

-- storage: 10 MB per account
set local role authenticated;
select set_config('request.jwt.claims', '{"role":"authenticated","sub":"00000000-0000-0000-0000-0000000000b2"}', true);
do $$ begin
  insert into r (name, ok) values ('a 4 MB memory is kept',
    not pg_temp.rejects($q$insert into public.memories (system, version, rules, episodes) values ('00000000-0000-0000-0000-00000000b201', 1, 'r', jsonb_build_array(repeat('x', 4000000)))$q$));
  insert into r (name, ok) values ('another 4 MB memory is kept',
    not pg_temp.rejects($q$insert into public.memories (system, version, rules, episodes) values ('00000000-0000-0000-0000-00000000b201', 2, 'r', jsonb_build_array(repeat('x', 4000000)))$q$));
  insert into r (name, ok) values ('a third, past 10 MB for the account, is refused',
    pg_temp.rejects($q$insert into public.memories (system, version, rules, episodes) values ('00000000-0000-0000-0000-00000000b202', 1, 'r', jsonb_build_array(repeat('x', 4000000)))$q$));
end $$;
reset role;

-- a full database refuses new memories
create or replace function public.storage_full() returns boolean language sql as $$ select true $$;
set local role authenticated;
select set_config('request.jwt.claims', '{"role":"authenticated","sub":"00000000-0000-0000-0000-0000000000b3"}', true);
do $$ begin
  insert into r (name, ok) values ('a full database refuses new memories',
    pg_temp.rejects($q$insert into public.memories (system, version, rules, episodes) values ('00000000-0000-0000-0000-00000000b301', 1, 'r', '[]')$q$));
end $$;

-- the invite leftovers are closed
set local role anon;
do $$ begin
  insert into r (name, ok) values ('nobody can write invite requests',
    pg_temp.rejects($q$insert into public.invite_requests (email) values ('x@test.invalid')$q$));
end $$;
reset role;
insert into r (name, ok) values ('redeem_invite is gone', to_regprocedure('public.redeem_invite(text)') is null);
select string_agg(n || case when ok then ' ok ' else ' FAIL ' end || name, chr(10) order by n) as out from r;
rollback;
