#!/bin/sh
# Put Directus back to the seed made by setup.sh, then wait until it answers.
docker stop -t 1 directus >/dev/null
docker run --rm -v dirdata:/d busybox sh -c 'rm -f /d/data.db*; cp -p /d/seed/* /d/' || exit 1
docker start directus >/dev/null
for i in $(seq 1 600); do curl -sf http://localhost:8055/server/ping >/dev/null && exit 0; sleep 0.2; done  # up to 2 minutes
exit 1
