#!/bin/sh
# Put listmonk back to the seed made by setup.sh, then wait until it answers.
docker stop -t 1 lm >/dev/null
docker exec lmdb psql -U listmonk -d postgres -qc "DROP DATABASE IF EXISTS listmonk WITH (FORCE);" -c "CREATE DATABASE listmonk TEMPLATE listmonk_seed;" >/dev/null || exit 1
docker start lm >/dev/null
for i in $(seq 1 100); do curl -s -o /dev/null http://localhost:9000/api/health && exit 0; sleep 0.1; done
exit 1
