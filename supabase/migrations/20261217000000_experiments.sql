-- Saved what-if experiments and "mark as fixed" marks, per account.
-- Owners may read, add and delete their own rows; nothing can be updated.

create table public.experiments (
  id uuid primary key default gen_random_uuid(),
  account uuid not null default auth.uid() references auth.users on delete cascade,
  system uuid not null references public.systems (id) on delete cascade,
  question text not null check (length(question) between 1 and 500),
  short text not null check (length(short) between 1 and 60),
  answer jsonb not null check (octet_length(answer::text) <= 20000),
  origin jsonb check (origin is null or octet_length(origin::text) <= 4000),
  created timestamptz not null default now()
);
create index on public.experiments (account);
create index on public.experiments (system);
alter table public.experiments enable row level security;
revoke all on public.experiments from anon, authenticated;
grant select, insert (system, question, short, answer, origin), delete on public.experiments to authenticated;
create policy "own experiments: read" on public.experiments
  for select to authenticated using (account = auth.uid());
create policy "own experiments: add" on public.experiments
  for insert to authenticated with check (
    account = auth.uid()
    and exists (select 1 from public.systems s where s.id = experiments.system and s.account = auth.uid()));
create policy "own experiments: delete" on public.experiments
  for delete to authenticated using (account = auth.uid());

create function public.experiments_limit() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  perform pg_advisory_xact_lock(hashtext(new.account::text));
  if (select count(*) from public.experiments where account = new.account) >= 200 then
    raise exception 'an account is limited to 200 experiments';
  end if;
  return new;
end; $$;
revoke all on function public.experiments_limit() from public, anon, authenticated;
create trigger experiments_limit before insert on public.experiments
  for each row execute function public.experiments_limit();

create table public.marks (
  account uuid not null default auth.uid() references auth.users on delete cascade,
  system uuid not null references public.systems (id) on delete cascade,
  finding text not null check (length(finding) between 1 and 200),
  created timestamptz not null default now(),
  primary key (account, system, finding)
);
create index on public.marks (system);
alter table public.marks enable row level security;
revoke all on public.marks from anon, authenticated;
grant select, insert (system, finding), delete on public.marks to authenticated;
create policy "own marks: read" on public.marks
  for select to authenticated using (account = auth.uid());
create policy "own marks: add" on public.marks
  for insert to authenticated with check (
    account = auth.uid()
    and exists (select 1 from public.systems s where s.id = marks.system and s.account = auth.uid()));
create policy "own marks: delete" on public.marks
  for delete to authenticated using (account = auth.uid());

create function public.marks_limit() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  perform pg_advisory_xact_lock(hashtext(new.account::text));
  if (select count(*) from public.marks where account = new.account) >= 1000 then
    raise exception 'an account is limited to 1000 marks';
  end if;
  return new;
end; $$;
revoke all on function public.marks_limit() from public, anon, authenticated;
create trigger marks_limit before insert on public.marks
  for each row execute function public.marks_limit();
