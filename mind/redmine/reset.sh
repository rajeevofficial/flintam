#!/bin/sh
# Put Redmine back to its seed through its API (a restart takes up to two minutes):
# no issues, only version v1, open. Uses the admin key in RM_ADMIN.
K="X-Redmine-API-Key: $RM_ADMIN"; B=http://localhost:3001
ids=$(curl -sf -H "$K" "$B/issues.json?status_id=*&limit=100&sort=id" | python3 -c "import sys,json;print(' '.join(str(i['id']) for i in json.load(sys.stdin)['issues']))") || exit 1
for i in $ids; do curl -s -o /dev/null -X DELETE -H "$K" "$B/issues/$i.json"; done
vs=$(curl -sf -H "$K" "$B/projects/1/versions.json" | python3 -c "import sys,json;print(' '.join(str(v['id']) for v in json.load(sys.stdin)['versions'] if v['id']!=1))") || exit 1
for v in $vs; do curl -s -o /dev/null -X DELETE -H "$K" "$B/versions/$v.json"; done
curl -sf -o /dev/null -X PUT -H "$K" -H 'Content-Type: application/json' "$B/versions/1.json" -d '{"version":{"status":"open"}}'
