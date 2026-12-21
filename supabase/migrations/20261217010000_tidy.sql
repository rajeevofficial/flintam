-- Tidy after the Dec 17 review (items 11 and 12).
--
-- 1. The invite tables go. Sign-up has been open since Dec 15 (open_signup):
--    nothing reads or writes them, and RLS already closed them. The live
--    database also has invite_limits (Dec 12), whose trigger and function go
--    with them.
-- 2. Policies read the signed-in user once per query, not once per row:
--    auth.uid() becomes (select auth.uid()), as the other policies already do.
-- 3. systems had two UPDATE policies with the same test, which Postgres runs
--    both of. One is enough: the column grants decide what can change.

drop table if exists public.invite_requests cascade;
drop table if exists public.invites cascade;
drop function if exists public.invite_requests_limit();

alter policy "own account: interest" on public.accounts
  using (id = (select auth.uid())) with check (id = (select auth.uid()));

alter policy "own experiments: read" on public.experiments
  using (account = (select auth.uid()));
alter policy "own experiments: delete" on public.experiments
  using (account = (select auth.uid()));
alter policy "own experiments: add" on public.experiments
  with check (account = (select auth.uid())
    and exists (select 1 from public.systems s where s.id = experiments.system and s.account = (select auth.uid())));

alter policy "own marks: read" on public.marks
  using (account = (select auth.uid()));
alter policy "own marks: delete" on public.marks
  using (account = (select auth.uid()));
alter policy "own marks: add" on public.marks
  with check (account = (select auth.uid())
    and exists (select 1 from public.systems s where s.id = marks.system and s.account = (select auth.uid())));

alter policy "own inventions: read" on public.inventions
  using (account = (select auth.uid()));
alter policy "own inventions: delete" on public.inventions
  using (account = (select auth.uid()));
alter policy "own inventions: add" on public.inventions
  with check (account = (select auth.uid()));

drop policy "own systems: texts" on public.systems;
alter policy "own systems: rename" on public.systems rename to "own systems: change";
