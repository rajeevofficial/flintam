-- Messages from flintam.com/contact. The contact function (supabase/functions/contact)
-- checks the visitor's Turnstile token, then calls contact_submit with the service
-- role; no client role can read or write the table. A visitor (by a hash of their IP)
-- may send 5 messages an hour, and the site 200 a day, so a flood can't use up the
-- day's emails that sign-up needs.

create table public.contact_messages (
  id bigint generated always as identity primary key,
  created timestamptz not null default now(),
  name text not null check (length(name) between 1 and 100),
  email text not null check (length(email) between 3 and 140),
  company text check (length(company) <= 140),
  topic text check (length(topic) <= 60),
  message text not null check (length(message) between 1 and 4000),
  ip_hash text not null,
  emailed timestamptz
);
create index on public.contact_messages (ip_hash, created);
create index on public.contact_messages (created);
alter table public.contact_messages enable row level security;
revoke all on public.contact_messages from public, anon, authenticated;

create function public.contact_submit(p_name text, p_email text, p_company text, p_topic text, p_message text, p_ip_hash text)
returns bigint language plpgsql security definer set search_path = '' as $$
declare new_id bigint;
begin
  if (select count(*) from public.contact_messages where ip_hash = p_ip_hash and created > now() - interval '1 hour') >= 5 then
    raise exception 'too many messages this hour';
  end if;
  if (select count(*) from public.contact_messages where created > now() - interval '1 day') >= 200 then
    raise exception 'too many messages today';
  end if;
  insert into public.contact_messages (name, email, company, topic, message, ip_hash)
  values (p_name, p_email, nullif(p_company, ''), nullif(p_topic, ''), p_message, p_ip_hash)
  returning id into new_id;
  return new_id;
end; $$;

create function public.contact_emailed(p_id bigint)
returns void language sql security definer set search_path = '' as $$
  update public.contact_messages set emailed = now() where id = p_id;
$$;

revoke all on function public.contact_submit(text, text, text, text, text, text) from public, anon, authenticated;
revoke all on function public.contact_emailed(bigint) from public, anon, authenticated;
grant execute on function public.contact_submit(text, text, text, text, text, text) to service_role;
grant execute on function public.contact_emailed(bigint) to service_role;
