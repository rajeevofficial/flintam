#!/bin/sh
# Put Vikunja back to the seed made by setup.sh, then wait until it answers.
docker stop -t 1 vik >/dev/null
docker run --rm -v vikdata:/data busybox sh -c 'rm -f /data/vikunja.db*; rm -rf /data/files; cp -p /data/seed/* /data/' || exit 1
docker start vik >/dev/null
for i in $(seq 1 300); do curl -sf http://localhost:3456/api/v1/info >/dev/null && exit 0; sleep 0.1; done
exit 1
