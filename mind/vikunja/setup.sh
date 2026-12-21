#!/bin/sh
# Start Vikunja from nothing in Docker and seed it: alice (user 1) and bob (user 2),
# each with an API token for every route group, the default saved filters deleted.
# The database is copied to /data/seed, which reset.sh restores. Prints the tokens.
set -e
B=http://localhost:3456/api/v1
docker rm -f vik >/dev/null 2>&1 || true
docker volume rm vikdata >/dev/null 2>&1 || true
docker run --rm -v vikdata:/data busybox chown 1000:0 /data  # Vikunja runs as uid 1000
docker run -d --name vik -p 3456:3456 -v vikdata:/data \
  -e VIKUNJA_DATABASE_PATH=/data/vikunja.db -e VIKUNJA_FILES_BASEPATH=/data/files \
  -e VIKUNJA_SERVICE_SECRET=flint-mind-local-only -e VIKUNJA_SERVICE_ENABLEREGISTRATION=true \
  -e VIKUNJA_SERVICE_PUBLICURL=http://localhost:3456/ vikunja/vikunja:latest >/dev/null
wait() { for i in $(seq 1 600); do curl -sf $B/info >/dev/null && return 0; sleep 0.2; done; return 1; }
wait
J='Content-Type: application/json'
for u in alice bob; do
  curl -sf -o /dev/null -X POST $B/register -H "$J" \
    -d "{\"username\":\"$u\",\"email\":\"$u@example.com\",\"password\":\"flint-$u-local\"}"
done
PERMS=$(curl -sf $B/routes -H "Authorization: Bearer $(curl -sf -X POST $B/login -H "$J" \
  -d '{"username":"alice","password":"flint-alice-local"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["token"])')" \
  | python3 -c 'import sys,json;print(json.dumps({g:list(r) for g,r in json.load(sys.stdin).items()}))')
for u in alice bob; do
  L=$(curl -sf -X POST $B/login -H "$J" -d "{\"username\":\"$u\",\"password\":\"flint-$u-local\"}" \
    | python3 -c 'import sys,json;print(json.load(sys.stdin)["token"])')
  for f in 1 2; do curl -s -o /dev/null -X DELETE $B/filters/$f -H "Authorization: Bearer $L"; done
  T=$(curl -sf -X PUT $B/tokens -H "$J" -H "Authorization: Bearer $L" \
    -d "{\"title\":\"flint\",\"expires_at\":\"2030-01-01T00:00:00Z\",\"permissions\":$PERMS}" \
    | python3 -c 'import sys,json;print(json.load(sys.stdin)["token"])')
  eval "TOK_$u=\$T"
done
V=$(curl -sf $B/info | python3 -c 'import sys,json;print(json.load(sys.stdin)["version"])')
docker stop -t 2 vik >/dev/null
docker run --rm -v vikdata:/data busybox sh -c 'mkdir -p /data/seed && cp -p /data/vikunja.db* /data/seed/'
docker start vik >/dev/null
wait
echo "VIK_ALICE=$TOK_alice"
echo "VIK_BOB=$TOK_bob"
echo "FLINT_SOURCE=Vikunja $V"
