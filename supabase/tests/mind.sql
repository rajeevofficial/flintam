-- Tests for the Dec 19 mind: versions and public systems readable by anyone,
-- writable by nobody but the owner and the service role; cut_mind numbers a version.
-- Run as the database owner; rolled back.
begin;
create temp table r (n serial, name text, ok boolean);
grant all on r to anon, authenticated, service_role; grant usage on sequence r_n_seq to anon, authenticated, service_role;

set local role service_role;
select public.cut_mind('0.1.0', '0.1', 'First version.', '{"games": 0.8}') as vid \gset
insert into public.mind_systems (version, name, source, schema_text, rules, cases)
  values (:'vid', 'listmonk', 'listmonk v6.2.0', 'world listmonk', 'call x() as user u', 33);
reset role;
insert into r (name, ok) values ('cut_mind numbers a version',
  (select number = '0.1' and notes = 'First version.' and scores->>'games' = '0.8' from public.mind_versions where id = :'vid'));

set local role anon;
insert into r (name, ok) values ('anon reads versions', (select count(*) >= 1 from public.mind_versions where number = '0.1'));
insert into r (name, ok) values ('anon reads public systems', (select count(*) = 1 from public.mind_systems where name = 'listmonk'));
reset role;

-- nobody but the service role writes
create function pg_temp.refused(q text, who text) returns boolean language plpgsql as $$
begin
  execute format('set local role %I', who);
  begin execute q; exception when others then reset role; return true; end;
  reset role; return false;
end; $$;
insert into r (name, ok) values ('anon can''t add a system',
  pg_temp.refused(format('insert into public.mind_systems (version, name, schema_text, rules) values (%L, ''x'', ''s'', ''r'')', :'vid'), 'anon'));
insert into r (name, ok) values ('a signed-in account can''t add a system',
  pg_temp.refused(format('insert into public.mind_systems (version, name, schema_text, rules) values (%L, ''y'', ''s'', ''r'')', :'vid'), 'authenticated'));
insert into r (name, ok) values ('a signed-in account can''t change a version',
  pg_temp.refused(format('update public.mind_versions set notes = ''x'' where id = %L', :'vid'), 'authenticated')
  or (select notes = 'First version.' from public.mind_versions where id = :'vid'));
insert into r (name, ok) values ('a signed-in account can''t cut a version',
  pg_temp.refused('select public.cut_mind(''x'', ''9.9'', '''', ''{}'')', 'authenticated'));
insert into r (name, ok) values ('anon can''t cut a version',
  pg_temp.refused('select public.cut_mind(''x'', ''9.8'', '''', ''{}'')', 'anon'));
insert into r (name, ok) values ('a version number must look like 0.1',
  pg_temp.refused(format('update public.mind_versions set number = ''v1'' where id = %L', :'vid'), 'postgres'));

-- the map (Dec 20): one object, up to 500 000 bytes, readable by anyone, written by the service role
set local role service_role;
update public.mind_versions set map = '{"apps":[]}' where id = :'vid';
reset role;
insert into r (name, ok) values ('the service role writes a map',
  (select map = '{"apps":[]}'::jsonb from public.mind_versions where id = :'vid'));
set local role anon;
insert into r (name, ok) values ('anon reads the map',
  (select map->'apps' = '[]'::jsonb from public.mind_versions where id = :'vid'));
reset role;
insert into r (name, ok) values ('a map that is an array is refused',
  pg_temp.refused(format('update public.mind_versions set map = ''[1]'' where id = %L', :'vid'), 'service_role'));
insert into r (name, ok) values ('a 600 KB map is refused',
  pg_temp.refused(format('update public.mind_versions set map = jsonb_build_object(''pad'', repeat(''x'', 600000)) where id = %L', :'vid'), 'service_role'));
insert into r (name, ok) values ('a map of 300 000 two-byte letters (600 KB) is refused: the cap counts bytes',
  pg_temp.refused(format('update public.mind_versions set map = jsonb_build_object(''pad'', repeat(''é'', 300000)) where id = %L', :'vid'), 'service_role'));
insert into r (name, ok) values ('a map of 200 000 two-byte letters (400 KB) is kept',
  not pg_temp.refused(format('update public.mind_versions set map = jsonb_build_object(''pad'', repeat(''é'', 200000)) where id = %L', :'vid'), 'service_role'));
update public.mind_versions set map = '{"apps":[]}' where id = :'vid';
insert into r (name, ok) values ('anon can''t change the map',
  pg_temp.refused(format('update public.mind_versions set map = ''{}'' where id = %L', :'vid'), 'anon')
  or (select map = '{"apps":[]}'::jsonb from public.mind_versions where id = :'vid'));
insert into r (name, ok) values ('a signed-in account can''t change the map',
  pg_temp.refused(format('update public.mind_versions set map = ''{}'' where id = %L', :'vid'), 'authenticated')
  or (select map = '{"apps":[]}'::jsonb from public.mind_versions where id = :'vid'));

select string_agg(n || case when ok then ' ok ' else ' FAIL ' end || name, chr(10) order by n) as out from r;
rollback;
