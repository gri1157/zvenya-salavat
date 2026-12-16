#!/bin/bash
# Прогон проверок CI локально: bash runchecks.sh <каталог отчёта вне репозитория>
# В <каталог>/summary.txt — код выхода каждой проверки. index.html не должен меняться тестом add_game.
set -u
cd "$(git rev-parse --show-toplevel)"
out=${1:?каталог отчёта}; mkdir -p "$out"; : > "$out/summary.txt"
cp index.html "$out/before.html"
python3 .github/server/test_owner.py > "$out/owner.txt" 2>&1; echo "owner exit=$?" >> "$out/summary.txt"
python3 .github/server/test_owner_stats.py > "$out/owner-stats.txt" 2>&1; echo "owner-stats exit=$?" >> "$out/summary.txt"
node .claude/skills/zvenya-app/scripts/test-owner.cjs "$out/owner-ui" > "$out/owner-ui.txt" 2>&1; echo "owner-ui exit=$?" >> "$out/summary.txt"
python3 .github/server/test_live.py > "$out/bot.txt" 2>&1; echo "bot exit=$?" >> "$out/summary.txt"
python3 .github/server/test_teams.py > "$out/teams.txt" 2>&1; echo "teams exit=$?" >> "$out/summary.txt"
python3 .github/server/test_chat.py > "$out/chat.txt" 2>&1; echo "chat exit=$?" >> "$out/summary.txt"
python3 .github/server/test_delivery.py > "$out/delivery.txt" 2>&1; echo "delivery exit=$?" >> "$out/summary.txt"
for suite in goal_analysis goal_media goal_notify; do
  python3 ".github/server/test_$suite.py" > "$out/$suite.txt" 2>&1; echo "$suite exit=$?" >> "$out/summary.txt"
done
node .github/qa/chat.js > "$out/chat-ui.txt" 2>&1; echo "chat-ui exit=$?" >> "$out/summary.txt"
node .claude/skills/zvenya-app/scripts/test-tactics.cjs index.html "$out/tactics" > "$out/tactics.txt" 2>&1; echo "tactics exit=$?" >> "$out/summary.txt"
node .github/qa/check-engine.cjs index.html > "$out/dynamics-engine.txt" 2>&1; echo "dynamics-engine exit=$?" >> "$out/summary.txt"
node .claude/skills/zvenya-app/scripts/test-dynamics.cjs index.html "$out/dynamics" > "$out/dynamics-ui.txt" 2>&1; echo "dynamics-ui exit=$?" >> "$out/summary.txt"
node .github/khl/test_todo.js > "$out/khl.txt" 2>&1; echo "khl exit=$?" >> "$out/summary.txt"
python3 .github/data/test_add_game.py index.html > "$out/addgame.txt" 2>&1; echo "addgame exit=$?" >> "$out/summary.txt"
cmp -s index.html "$out/before.html" || echo "WARN index.html changed by test_add_game" >> "$out/summary.txt"
node .github/data/test_season.js > "$out/season.txt" 2>&1; echo "season exit=$?" >> "$out/summary.txt"
node .github/qa/check.js index.html "$out/shots" > "$out/check.txt" 2>&1; echo "check exit=$?" >> "$out/summary.txt"
cat "$out/summary.txt"
