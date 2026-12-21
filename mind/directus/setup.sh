#!/bin/sh
# Start Directus from nothing in Docker (SQLite on the volume dirdata) and seed it:
# collections categories and articles, a policy and role "editor" (read, create and
# update articles, read categories), static tokens for the admin (user 1) and the
# editor (user 2). The database is copied to seed/, which reset.sh restores.
# Directus is source-available (BSL). Prints the tokens as NAME=value lines.
set -e
B=http://localhost:8055
docker rm -f directus >/dev/null 2>&1 || true
docker volume rm dirdata >/dev/null 2>&1 || true
docker run --rm -v dirdata:/d busybox chown 1000 /d
docker run -d --name directus -p 8055:8055 -v dirdata:/directus/database -e KEY=flint-mind-local-key \
  -e SECRET=flint-mind-local-only-0123456789abcdef -e DB_CLIENT=sqlite3 -e DB_FILENAME=/directus/database/data.db \
  -e ADMIN_EMAIL=admin@example.com -e ADMIN_PASSWORD=flint-admin-local-1 -e TELEMETRY=false \
  -e RATE_LIMITER_ENABLED=false -e PRESSURE_LIMITER_ENABLED=false directus/directus:latest >/dev/null
for i in $(seq 1 180); do curl -sf -o /dev/null $B/server/ping && break; sleep 1; done
J='Content-Type: application/json'
AT=$(curl -sf -X POST $B/auth/login -H "$J" -d '{"email":"admin@example.com","password":"flint-admin-local-1"}' \
  | python3 -c "import sys,json;print(json.load(sys.stdin)['data']['access_token'])")
TA=$(python3 -c "import secrets;print('adm'+secrets.token_hex(16))"); TE=$(python3 -c "import secrets;print('ed'+secrets.token_hex(16))")
curl -sf -o /dev/null -X PATCH $B/users/me -H "Authorization: Bearer $AT" -H "$J" -d "{\"token\":\"$TA\"}"
A="Authorization: Bearer $TA"
curl -sf -o /dev/null -X POST $B/collections -H "$A" -H "$J" -d '{"collection":"categories","schema":{},"meta":{},"fields":[{"field":"id","type":"integer","meta":{"hidden":true},"schema":{"is_primary_key":true,"has_auto_increment":true}},{"field":"name","type":"string","schema":{}},{"field":"archived","type":"boolean","schema":{"default_value":false}}]}'
curl -sf -o /dev/null -X POST $B/collections -H "$A" -H "$J" -d '{"collection":"articles","schema":{},"meta":{},"fields":[{"field":"id","type":"integer","meta":{"hidden":true},"schema":{"is_primary_key":true,"has_auto_increment":true}},{"field":"title","type":"string","schema":{}},{"field":"status","type":"string","schema":{"default_value":"draft"},"meta":{"validation":{"_and":[{"status":{"_in":["draft","published","archived"]}}]}}},{"field":"views","type":"integer","schema":{"default_value":0}},{"field":"featured","type":"boolean","schema":{"default_value":false}},{"field":"category","type":"integer","schema":{"foreign_key_table":"categories","foreign_key_column":"id"},"meta":{"special":null,"interface":"select-dropdown-m2o"}},{"field":"user_created","type":"uuid","meta":{"special":["user-created"]},"schema":{}}]}'
curl -sf -o /dev/null -X POST $B/relations -H "$A" -H "$J" -d '{"collection":"articles","field":"category","related_collection":"categories"}'
P=$(curl -sf -X POST $B/policies -H "$A" -H "$J" -d '{"name":"editor","app_access":false,"admin_access":false}' \
  | python3 -c "import sys,json;print(json.load(sys.stdin)['data']['id'])")
for c in articles:read articles:create articles:update categories:read; do
  curl -sf -o /dev/null -X POST $B/permissions -H "$A" -H "$J" \
    -d "{\"policy\":\"$P\",\"collection\":\"${c%%:*}\",\"action\":\"${c##*:}\",\"fields\":[\"*\"],\"permissions\":{}}"
done
R=$(curl -sf -X POST $B/roles -H "$A" -H "$J" -d "{\"name\":\"editor\",\"policies\":{\"create\":[{\"policy\":\"$P\"}]}}" \
  | python3 -c "import sys,json;print(json.load(sys.stdin)['data']['id'])")
curl -sf -o /dev/null -X POST $B/users -H "$A" -H "$J" \
  -d "{\"email\":\"editor@example.com\",\"password\":\"flint-editor-local-1\",\"role\":\"$R\",\"token\":\"$TE\",\"status\":\"active\"}"
V=$(curl -sf -H "$A" $B/server/info | python3 -c "import sys,json;print(json.load(sys.stdin)['data'].get('version',''))")
docker stop -t 5 directus >/dev/null
docker run --rm -v dirdata:/d busybox sh -c 'mkdir -p /d/seed && cp -p /d/data.db* /d/seed/'
docker start directus >/dev/null
for i in $(seq 1 300); do curl -sf -o /dev/null $B/server/ping && break; sleep 0.2; done
echo "DIR_ADMIN=$TA"
echo "DIR_EDITOR=$TE"
echo "FLINT_SOURCE=Directus $V"
