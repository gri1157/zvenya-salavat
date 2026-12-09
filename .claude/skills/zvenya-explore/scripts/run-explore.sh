#!/bin/bash
# Разведка на GitHub Actions: bash run-explore.sh <скрипт.py|.js> [--browser]
# Кладёт скрипт в ветку claude/explore-farm, запускает и печатает лог шага. Рабочее дерево должно быть чистым.
set -euo pipefail
src=$(realpath "${1:?скрипт}"); browser=${2:-}
cd "$(git rev-parse --show-toplevel)"
[ -z "$(git status --porcelain)" ] || { echo "сначала закоммить или убери в stash свою работу"; exit 1; }
back=$(git rev-parse --abbrev-ref HEAD)
name=$(basename "$src"); run="python3 .github/explore/$name"; case "$name" in *.js) run="node .github/explore/$name";; esac
git fetch -q origin claude/explore-farm 2>/dev/null || true
git checkout -q claude/explore-farm 2>/dev/null || git checkout -q -b claude/explore-farm origin/claude/explore-farm
git checkout -q "$back" -- .github/server/ 2>/dev/null || true  # серверный код — из твоей ветки
mkdir -p .github/explore && cp "$src" ".github/explore/$name"
{
  echo "name: explore-farm"; echo "on:"; echo "  push:"; echo "    branches: [claude/explore-farm]"
  echo "jobs:"; echo "  x:"; echo "    runs-on: ubuntu-latest"; echo "    timeout-minutes: 20"; echo "    steps:"
  echo "      - uses: actions/checkout@v4"
  [ "$browser" = "--browser" ] && echo "      - run: npm init -y >/dev/null && npm install playwright@1.48.2 && npx playwright install --with-deps chromium"
  echo "      - run: $run"
} > .github/workflows/explore-farm.yml
# --allow-empty: тот же скрипт ещё раз — всё равно новый коммит и новый запуск (иначе коммита нет и печатался лог прошлого запуска)
git add -A && git commit -q --allow-empty -m "разведка: $name $(date -u +%FT%TZ)" && git push -q origin claude/explore-farm
h=$(git rev-parse HEAD); git checkout -q "$back"
sleep 5
until s=$(gh run list -b claude/explore-farm -L1 --json status,conclusion,databaseId,headSha --jq '.[0]|.status+" "+(.conclusion//"")+" "+(.databaseId|tostring)+" "+.headSha') \
  && echo "$s" | grep -q "$h" && echo "$s" | grep -q '^completed'; do sleep 10; done
echo "$s"
gh run view "$(echo "$s" | awk '{print $3}')" --log 2>/dev/null | sed -e 's/^[^\t]*\t[^\t]*\t[0-9T:.Z-]* //' | sed -n "/Run ${run//\//\\/}/,/Post job/p" | cut -c1-800
