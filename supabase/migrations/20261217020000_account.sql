-- What Account shows about the signed-in mind (Dec 17). Both functions only
-- read, and only the caller's own rows.
--
-- 1. memory_size: the bytes the account's memories take, the same sum the
--    10 MB guard in memories_limits counts. It runs as the caller, so RLS
--    keeps it to their own memories.
-- 2. my_shapes: keys of the library shapes this account helped add, counting
--    only shapes that have joined the library. The app can't read
--    contributions directly (RLS has no select policy on it, on purpose).

create function public.memory_size() returns bigint
language sql stable security invoker set search_path = '' as $$
  select coalesce(sum(octet_length(m.episodes::text) + octet_length(m.rules)), 0)::bigint
  from public.memories m join public.systems s on s.id = m.system
  where s.account = (select auth.uid());
$$;
revoke all on function public.memory_size() from public, anon;
grant execute on function public.memory_size() to authenticated;

create function public.my_shapes() returns jsonb
language sql stable security definer set search_path = '' as $$
  select coalesce(jsonb_agg(d.k), '[]'::jsonb)
  from (select distinct c.shape as k from public.contributions c
        where c.account = (select auth.uid())) d
  where public.shape_joined(d.k);
$$;
revoke all on function public.my_shapes() from public, anon;
grant execute on function public.my_shapes() to authenticated;
