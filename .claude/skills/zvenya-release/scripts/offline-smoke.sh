#!/bin/bash
# Быстрая проверка рабочей копии. В том числе после распаковки архива без Git.
set -eu
cd "$(dirname "$0")/../../../.."
source .claude/skills/zvenya-release/scripts/offline-env.sh
echo 'Проверяю обновление бота, резервный сбор, прогноз после полуночи и интерфейс без сети…'
python3 -B .github/server/test_bot_release.py
node .github/data/test_postgame_recovery.cjs
node .claude/skills/zvenya-app/scripts/test-midnight.cjs index.html
node .github/qa/check.js index.html
