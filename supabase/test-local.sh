#!/bin/sh
# Rebuild the local database from the migrations and run every database test.
# Needs Docker and `supabase start` once. Run this before applying a migration live.
set -e
cd "$(dirname "$0")/.."
supabase db reset --local >/dev/null
db="postgresql://postgres:postgres@127.0.0.1:54322/postgres"
bad=0
for t in supabase/tests/*.sql; do
  out=$(psql "$db" -q -f "$t" 2>&1)
  pass=$(echo "$out" | grep -cE '\| t *$|^ *[0-9]+ ok ' || true)
  fail=$(echo "$out" | grep -cE '\| f *$|not ok| FAIL |ERROR' || true)
  echo "$t: $pass passed, $fail failed"
  bad=$((bad + fail))
done
[ "$bad" -eq 0 ]
