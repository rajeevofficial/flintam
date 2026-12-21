#!/bin/sh
# Start Redmine 6 from nothing in Docker (SQLite on the volume rmdata) and seed it
# with seed.rb: REST on, admin (user 1), dev (user 5) as Developer in the private
# project Demo, then version v1. Prints the API keys as NAME=value lines.
set -e
B=http://localhost:3001
docker rm -f redmine >/dev/null 2>&1 || true
docker volume rm rmdata >/dev/null 2>&1 || true
docker run -d --name redmine -p 3001:3000 -v rmdata:/usr/src/redmine/sqlite \
  -e REDMINE_SECRET_KEY_BASE=flint-mind-local-only-secret-base-0123456789 redmine:6 >/dev/null
for i in $(seq 1 180); do curl -s -o /dev/null -w "%{http_code}" $B/ | grep -q 200 && break; sleep 2; done
x() { docker exec -e SECRET_KEY_BASE=flint-mind-local-only-secret-base-0123456789 -e RAILS_ENV=production -e REDMINE_LANG=en redmine "$@"; }
x bundle exec rake redmine:load_default_data >/dev/null 2>&1
docker cp seed.rb redmine:/tmp/seed.rb
OUT=$(x bundle exec rails runner /tmp/seed.rb 2>/dev/null)
A=$(echo "$OUT" | awk '/^ADMIN/{print $3}'); D=$(echo "$OUT" | awk '/^DEV/{print $3}')
curl -sf -o /dev/null -X POST -H "X-Redmine-API-Key: $A" -H 'Content-Type: application/json' \
  $B/projects/1/versions.json -d '{"version":{"name":"v1"}}'
V=$(docker exec redmine sh -c 'cat /usr/src/redmine/lib/redmine/version.rb' | awk -F'= ' '/MAJOR|MINOR|TINY/ && !/ARRAY/{printf "%s.", $2}' | sed 's/\.$//')
echo "RM_ADMIN=$A"
echo "RM_DEV=$D"
echo "FLINT_SOURCE=Redmine $V"
