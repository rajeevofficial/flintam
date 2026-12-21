#!/bin/sh
# Put Gitea back to the seed made by setup.sh, then wait until it answers.
docker stop -t 2 gitea >/dev/null
docker run --rm -v gitdata:/data busybox sh -c 'find /data -mindepth 1 -maxdepth 1 ! -name seed.tar -exec rm -rf {} + && tar -xf /data/seed.tar -C /data' || exit 1
docker start gitea >/dev/null
for i in $(seq 1 300); do curl -sf http://localhost:3000/api/v1/version >/dev/null && exit 0; sleep 0.1; done
exit 1
