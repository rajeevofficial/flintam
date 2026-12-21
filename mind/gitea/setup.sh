#!/bin/sh
# Start Gitea from nothing in Docker and seed it: alice (site admin, user 1) and bob
# (user 2), each with an API token and a repo "demo". The seed is kept as a tar in
# the volume, which reset.sh restores. Prints the tokens as NAME=value lines.
set -e
B=http://localhost:3000/api/v1
docker rm -f gitea >/dev/null 2>&1 || true
docker volume rm gitdata >/dev/null 2>&1 || true
docker run -d --name gitea -p 3000:3000 -v gitdata:/data \
  -e GITEA__security__INSTALL_LOCK=true -e GITEA__service__DISABLE_REGISTRATION=true \
  -e GITEA__database__DB_TYPE=sqlite3 -e GITEA__security__SECRET_KEY=flint-mind-local-only \
  gitea/gitea:latest >/dev/null
wait() { for i in $(seq 1 600); do curl -sf $B/version >/dev/null && return 0; sleep 0.2; done; return 1; }
wait
for u in alice bob; do
  admin=""; [ $u = alice ] && admin="--admin"
  docker exec -u git gitea gitea admin user create --username $u --password "flint-$u-local" \
    --email "$u@example.com" --must-change-password=false $admin >/dev/null
done
tok() { docker exec -u git gitea gitea admin user generate-access-token --username $1 --token-name flint --scopes all --raw | tail -1; }
A=$(tok alice); O=$(tok bob)
for t in "$A" "$O"; do
  curl -sf -o /dev/null -X POST $B/user/repos -H "Authorization: token $t" -H 'Content-Type: application/json' \
    -d '{"name":"demo","auto_init":true}'
done
V=$(curl -sf $B/version | sed 's/.*"version":"\([^"]*\)".*/\1/')
docker stop -t 5 gitea >/dev/null
docker run --rm -v gitdata:/data busybox sh -c 'cd /data && tar -cf /tmp/seed.tar . && mv /tmp/seed.tar /data/seed.tar'
docker start gitea >/dev/null
wait
echo "GITEA_ALICE=$A"
echo "GITEA_BOB=$O"
echo "FLINT_SOURCE=Gitea $V"
