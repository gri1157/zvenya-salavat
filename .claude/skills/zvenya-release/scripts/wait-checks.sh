#!/bin/bash
# Ждёт, пока все check-runs коммита завершатся, и печатает их: bash wait-checks.sh <sha>
sha=${1:?sha}
sleep 10
until r=$(gh api "repos/gri1157/zvenya-salavat/commits/$sha/check-runs" --jq '[.check_runs[]|.status+":"+(.conclusion//"")+":"+.name]|join(" ")') \
  && [ -n "$r" ] && ! echo "$r" | grep -q 'queued\|in_progress'; do sleep 20; done
echo "$r"
