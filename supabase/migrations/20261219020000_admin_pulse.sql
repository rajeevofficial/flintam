-- The admin page's numbers (Dec 18): one read-only function, for the accounts in
-- public.admins only. It returns totals and, for the largest accounts, their email,
-- and changes nothing. Admins are added by hand (insert into public.admins), never
-- by the app: the table has no grants, so no account can read or write it.

create table public.admins (user_id uuid primary key references auth.users on delete cascade);
alter table public.admins enable row level security;
revoke all on public.admins from public, anon, authenticated;

create or replace function public.admin_pulse() returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare today timestamptz := date_trunc('day', now() at time zone 'utc') at time zone 'utc';
        week timestamptz := now() - interval '7 days';
        out jsonb;
begin
  if not exists (select 1 from public.admins where user_id = (select auth.uid())) then
    raise exception 'not an admin' using errcode = '42501';
  end if;
  select jsonb_build_object(
    'at', now(),
    'signups', jsonb_build_object(
      'today', (select count(*) from auth.users where created_at >= today),
      'google', (select count(*) from auth.users where created_at >= today and raw_app_meta_data->>'provider' = 'google'),
      'yesterday', (select count(*) from auth.users where created_at >= today - interval '1 day' and created_at < today),
      'all', (select count(*) from auth.users),
      'first_run', (select count(*) from auth.users u where created_at >= today
                    and exists (select 1 from public.systems s where s.account = u.id))),
    -- Each address keeps only its latest send of each kind, so this can undercount a little.
    'emails', (select count(*) filter (where confirmation_sent_at >= today)
                    + count(*) filter (where recovery_sent_at >= today)
                    + count(*) filter (where email_change_sent_at >= today) from auth.users),
    'storage', pg_database_size(current_database()),
    'funnel', (select jsonb_build_object(
        'signed_up', count(*),
        'first_run', count(*) filter (where exists (select 1 from public.systems s where s.account = u.id)),
        'what_if', count(*) filter (where exists (select 1 from public.experiments e where e.account = u.id)),
        'own_api', count(*) filter (where exists (select 1 from public.systems s where s.account = u.id and not s.sample)),
        'invented', count(*) filter (where exists (select 1 from public.inventions i where i.account = u.id)))
      from auth.users u where u.created_at >= week),
    'largest', coalesce((select jsonb_agg(x order by x.bytes desc) from (
        select u.email, public.account_bytes(u.id) as bytes,
               (select count(*) from public.systems s where s.account = u.id) as systems
        from auth.users u order by public.account_bytes(u.id) desc limit 5) x), '[]'::jsonb),
    'shapes', coalesce((select jsonb_agg(x order by x.first_seen desc) from (
        select shape, systems, accounts, first_seen from public.shapes
        where systems >= 10 and accounts >= 5 order by first_seen desc limit 5) x), '[]'::jsonb)
  ) into out;
  return out;
end; $$;
revoke all on function public.admin_pulse() from public, anon;
grant execute on function public.admin_pulse() to authenticated;
