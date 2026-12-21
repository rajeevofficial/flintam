#!/bin/sh
# Start listmonk from nothing in Docker (Postgres, listmonk and mailpit on the network
# lmnet) and seed it: a role "viewer" and two API users, flintadmin (Super Admin, user 1)
# and flintview (viewer, user 2); SMTP goes to mailpit so opt-in mails answer at once.
# The database is copied to listmonk_seed, which reset.sh restores. Prints the tokens.
set -e
B=http://localhost:9000
docker rm -f lm lmdb mailpit >/dev/null 2>&1 || true
docker network create lmnet >/dev/null 2>&1 || true
docker run -d --name lmdb --network lmnet -e POSTGRES_USER=listmonk -e POSTGRES_PASSWORD=listmonk-local \
  -e POSTGRES_DB=listmonk postgres:17-alpine >/dev/null
docker run -d --name mailpit --network lmnet axllent/mailpit >/dev/null
for i in $(seq 1 60); do docker exec lmdb pg_isready -U listmonk -d listmonk >/dev/null 2>&1 && break; sleep 1; done
sleep 2
DB="-e LISTMONK_db__host=lmdb -e LISTMONK_db__user=listmonk -e LISTMONK_db__password=listmonk-local -e LISTMONK_db__database=listmonk"
docker run --rm --network lmnet $DB -e LISTMONK_ADMIN_USER=admin -e LISTMONK_ADMIN_PASSWORD=flint-admin-local \
  listmonk/listmonk:latest ./listmonk --install --idempotent --yes >/dev/null 2>&1
docker exec lmdb psql -U listmonk -d listmonk -qc "update settings set value = jsonb_set(jsonb_set(jsonb_set(jsonb_set(jsonb_set(value, '{0,host}', '\"mailpit\"'), '{0,port}', '1025'), '{0,tls_type}', '\"none\"'), '{0,auth_protocol}', '\"none\"'), '{1,enabled}', 'false') where key='smtp';"
docker run -d --name lm --network lmnet -p 9000:9000 -e LISTMONK_app__address=0.0.0.0:9000 $DB listmonk/listmonk:latest >/dev/null
for i in $(seq 1 100); do curl -sf -o /dev/null $B/api/health && break; sleep 0.3; done
CJ=$(mktemp); trap 'rm -f $CJ' EXIT
N=$(curl -s -c $CJ -b $CJ $B/admin/login | grep -o 'name="nonce" value="[^"]*"' | cut -d'"' -f4)
curl -sf -c $CJ -b $CJ -o /dev/null -X POST $B/admin/login --data-urlencode "nonce=$N" --data-urlencode next=/admin \
  --data-urlencode username=admin --data-urlencode password=flint-admin-local
J='Content-Type: application/json'
RID=$(curl -sf -b $CJ -X POST $B/api/roles/users -H "$J" \
  -d '{"name":"viewer","permissions":["lists:get_all","subscribers:get_all","campaigns:get_all","templates:get"]}' \
  | python3 -c 'import sys,json;print(json.load(sys.stdin)["data"]["id"])')
mk() { curl -sf -b $CJ -X POST $B/api/users -H "$J" \
  -d "{\"username\":\"$1\",\"name\":\"$1\",\"type\":\"api\",\"status\":\"enabled\",\"user_role_id\":$2}" \
  | python3 -c 'import sys,json;d=json.load(sys.stdin)["data"];print(d["username"]+":"+d["password"])'; }
TA=$(mk flintadmin 1); TV=$(mk flintview $RID)
V=$(curl -sf -b $CJ $B/api/config | python3 -c 'import sys,json;print(json.load(sys.stdin)["data"].get("version",""))' || true)
docker exec lmdb psql -U listmonk -d postgres -qc "CREATE DATABASE listmonk_seed TEMPLATE listmonk;" 2>/dev/null || {
  docker stop -t 1 lm >/dev/null; docker exec lmdb psql -U listmonk -d postgres -qc "CREATE DATABASE listmonk_seed TEMPLATE listmonk;"; docker start lm >/dev/null; }
for i in $(seq 1 100); do curl -sf -o /dev/null $B/api/health && break; sleep 0.3; done
echo "LM_ADMIN=$TA"
echo "LM_VIEW=$TV"
echo "FLINT_SOURCE=listmonk $V"
