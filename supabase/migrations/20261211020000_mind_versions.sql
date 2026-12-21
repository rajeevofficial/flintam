-- A mind version is a frozen snapshot of the shared library. Only the project
-- owner makes one (no client role can run this function).
create function public.snapshot_mind(engine text) returns text
language plpgsql security definer set search_path = '' as $$
declare
  vid text := 'm' || to_char(now() at time zone 'utc', 'YYYYMMDD"-"HH24MISS');
begin
  insert into public.mind_versions (id, engine, library)
  select vid, engine, coalesce(jsonb_agg(jsonb_build_object('shape', shape, 'systems', systems)
                                         order by key), '[]'::jsonb)
  from public.shapes where systems >= 3 and accounts >= 2;
  return vid;
end; $$;
revoke all on function public.snapshot_mind(text) from public, anon, authenticated;
