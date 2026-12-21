-- Tests for contact messages. Run as the database owner; rolled back.
begin;
create temp table r (n serial, name text, ok boolean);
grant all on r to anon, authenticated, service_role; grant usage on sequence r_n_seq to anon, authenticated, service_role;
create function pg_temp.rejects(q text) returns boolean language plpgsql as $$
begin execute q; return false; exception when others then return true; end $$;
grant execute on function pg_temp.rejects(text) to anon, authenticated, service_role;

set local role anon;
insert into r (name, ok) values ('a visitor can''t read messages', pg_temp.rejects('select * from public.contact_messages'));
insert into r (name, ok) values ('a visitor can''t write a message', pg_temp.rejects($q$insert into public.contact_messages (name, email, message, ip_hash) values ('a','a@b.c','m','h')$q$));
insert into r (name, ok) values ('a visitor can''t call contact_submit', pg_temp.rejects($q$select public.contact_submit('a','a@b.c','','','m','h')$q$));
reset role;
set local role authenticated;
insert into r (name, ok) values ('a signed-in user can''t read messages', pg_temp.rejects('select * from public.contact_messages'));
insert into r (name, ok) values ('a signed-in user can''t call contact_submit', pg_temp.rejects($q$select public.contact_submit('a','a@b.c','','','m','h')$q$));
reset role;

set local role service_role;
insert into r (name, ok) values ('the function keeps a message', public.contact_submit('Ada','ada@example.com','','Press','Hello','ip1') > 0);
do $$ begin for i in 2..5 loop perform public.contact_submit('Ada','ada@example.com','','','Hello','ip1'); end loop; end $$;
insert into r (name, ok) values ('a sixth message in an hour is refused', pg_temp.rejects($q$select public.contact_submit('Ada','ada@example.com','','','Hello','ip1')$q$));
insert into r (name, ok) values ('another visitor can still write', public.contact_submit('Bo','bo@example.com','','','Hi','ip2') > 0);
insert into r (name, ok) values ('an empty message is refused', pg_temp.rejects($q$select public.contact_submit('Bo','bo@example.com','','','','ip3')$q$));
insert into r (name, ok) values ('a long name is refused', pg_temp.rejects($q$select public.contact_submit(repeat('x',101),'bo@example.com','','','Hi','ip3')$q$));
reset role;
update public.contact_messages set created = now() - interval '2 hours' where ip_hash = 'ip1';
set local role service_role;
insert into r (name, ok) values ('after an hour the visitor can write again', public.contact_submit('Ada','ada@example.com','','','Again','ip1') > 0);
reset role;
insert into public.contact_messages (name, email, message, ip_hash, created)
  select 'n', 'n@example.com', 'm', 'bulk' || g, now() - interval '1 minute' from generate_series(1, 200) g;
set local role service_role;
insert into r (name, ok) values ('past 200 a day, the site takes no more', pg_temp.rejects($q$select public.contact_submit('Cy','cy@example.com','','','Hi','ip9')$q$));
select public.contact_emailed((select min(id) from public.contact_messages));
reset role;
insert into r (name, ok) values ('emailed is marked', (select emailed is not null from public.contact_messages order by id limit 1));
insert into r (name, ok) values ('an empty company and topic are kept as null', (select company is null and topic is null from public.contact_messages where name = 'Bo'));

select name, ok from r order by n;
rollback;
