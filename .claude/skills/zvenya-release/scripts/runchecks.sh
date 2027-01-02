#!/bin/bash
# Локальный запуск — bash runchecks.sh [внешний каталог отчёта].
# В <каталог>/summary.txt — код выхода каждой проверки. index.html не должен меняться тестом add_game.
set -u
cd "$(dirname "$0")/../../../.." || exit 1
# Только уже установленные инструменты. Восстановление из ZIP тоже допустимо.
source .claude/skills/zvenya-release/scripts/offline-env.sh || exit 1
out=${1:-$(mktemp -d)}
mkdir -p "$out" && : > "$out/summary.txt" || exit 1
echo "Отчёт: $out/summary.txt"
cp index.html "$out/before.html" || exit 1
python3 .claude/skills/zvenya-release/scripts/check-records.py > "$out/records.txt" 2>&1; echo "records exit=$?" >> "$out/summary.txt"
python3 .github/server/test_owner.py > "$out/owner.txt" 2>&1; echo "owner exit=$?" >> "$out/summary.txt"
python3 .github/server/test_owner_stats.py > "$out/owner-stats.txt" 2>&1; echo "owner-stats exit=$?" >> "$out/summary.txt"
node .claude/skills/zvenya-app/scripts/test-owner.cjs "$out/owner-ui" > "$out/owner-ui.txt" 2>&1; echo "owner-ui exit=$?" >> "$out/summary.txt"
python3 .github/server/test_bot_release.py > "$out/bot-release.txt" 2>&1; echo "bot-release exit=$?" >> "$out/summary.txt"
python3 -B .claude/skills/zvenya-integrations/scripts/test_postflight.py > "$out/postflight.txt" 2>&1; echo "postflight exit=$?" >> "$out/summary.txt"
python3 .github/server/test_live.py > "$out/bot.txt" 2>&1; echo "bot exit=$?" >> "$out/summary.txt"
python3 .github/server/test_teams.py > "$out/teams.txt" 2>&1; echo "teams exit=$?" >> "$out/summary.txt"
python3 .github/server/test_chat.py > "$out/chat.txt" 2>&1; echo "chat exit=$?" >> "$out/summary.txt"
python3 .github/server/test_delivery.py > "$out/delivery.txt" 2>&1; echo "delivery exit=$?" >> "$out/summary.txt"
node .github/qa/test-postgame-audit.cjs > "$out/postgame-audit.txt" 2>&1; echo "postgame-audit exit=$?" >> "$out/summary.txt"
node .github/qa/check-pipelines.cjs > "$out/pipelines.txt" 2>&1; echo "pipelines exit=$?" >> "$out/summary.txt"
node .github/qa/test-score.cjs > "$out/score.txt" 2>&1; echo "score exit=$?" >> "$out/summary.txt"
node .github/data/test_league_build.js > "$out/league-build.txt" 2>&1; echo "league-build exit=$?" >> "$out/summary.txt"
node .github/data/test_league_games.js > "$out/league-games.txt" 2>&1; echo "league-games exit=$?" >> "$out/summary.txt"
python3 .github/data/test_league_leaders.py > "$out/league-leaders.txt" 2>&1; echo "league-leaders exit=$?" >> "$out/summary.txt"
node .github/data/test_postgame_recovery.cjs > "$out/recovery.txt" 2>&1; echo "recovery exit=$?" >> "$out/summary.txt"
python3 .github/data/test_diff_report.py > "$out/diff-report.txt" 2>&1; echo "diff-report exit=$?" >> "$out/summary.txt"
for suite in group_delivery pregame match_live parallel_matches postgame match_cycle khl_live khl_final derby sal_feed goal_frames goal_channels goal_auto goal_analysis goal_media goal_notify khl_replay lineup_match lineup_khl lineup_se lineup_sports lineup_notice matchdays day_details day_mobile day_vhl; do
  python3 ".github/server/test_$suite.py" > "$out/$suite.txt" 2>&1; echo "$suite exit=$?" >> "$out/summary.txt"
done
node .github/qa/chat.js > "$out/chat-ui.txt" 2>&1; echo "chat-ui exit=$?" >> "$out/summary.txt"
node .claude/skills/zvenya-app/scripts/test-tactics.cjs index.html "$out/tactics" > "$out/tactics.txt" 2>&1; echo "tactics exit=$?" >> "$out/summary.txt"
node .github/qa/check-engine.cjs index.html > "$out/dynamics-engine.txt" 2>&1; echo "dynamics-engine exit=$?" >> "$out/summary.txt"
node .claude/skills/zvenya-app/scripts/test-dynamics.cjs index.html "$out/dynamics" > "$out/dynamics-ui.txt" 2>&1; echo "dynamics-ui exit=$?" >> "$out/summary.txt"
node .github/khl/test_shot_map.js > "$out/shot-map.txt" 2>&1; echo "shot-map exit=$?" >> "$out/summary.txt"
node .claude/skills/zvenya-app/scripts/test-heat.cjs index.html "$out/heat-ui" > "$out/heat-ui.txt" 2>&1; echo "heat-ui exit=$?" >> "$out/summary.txt"
node .claude/skills/zvenya-goal-replay/scripts/test-derby.cjs index.html > "$out/derby-ui.txt" 2>&1; echo "derby-ui exit=$?" >> "$out/summary.txt"
node .claude/skills/zvenya-goal-replay/scripts/test-admiral.cjs index.html > "$out/admiral-ui.txt" 2>&1; echo "admiral-ui exit=$?" >> "$out/summary.txt"
node .claude/skills/zvenya-goal-replay/scripts/test-films.cjs index.html > "$out/films-ui.txt" 2>&1; echo "films-ui exit=$?" >> "$out/summary.txt"
# Встроенный Chromium Playwright может не поддерживать H.264. Нужен системный браузер.
if [ -n "${CHROME_PATH:-}" ] && command -v ffmpeg >/dev/null; then
  media=(index.html)
  if [ -n "${ZV_REPLAY_ORIGINAL:-}" ]; then media+=("$ZV_REPLAY_ORIGINAL"); fi
  if [ -n "${ZV_REPLAY_CUT:-}" ]; then media+=("$ZV_REPLAY_CUT"); fi
  node .claude/skills/zvenya-goal-replay/scripts/test-local-mp4.cjs "${media[@]}" > "$out/local-mp4.txt" 2>&1
  echo "local-mp4 exit=$? recordings=$((${#media[@]} - 1))" >> "$out/summary.txt"
else
  echo "local-mp4 SKIP (CHROME_PATH, FFmpeg)" >> "$out/summary.txt"
fi
node .claude/skills/zvenya-goal-replay/scripts/test-post.cjs index.html "$out/post-ui" > "$out/post-ui.txt" 2>&1; echo "post-ui exit=$?" >> "$out/summary.txt"
node .claude/skills/zvenya-goal-replay/scripts/test-lite-post.cjs index.html "$out/lite-post-ui" > "$out/lite-post-ui.txt" 2>&1; echo "lite-post-ui exit=$?" >> "$out/summary.txt"
node .claude/skills/zvenya-goal-replay/scripts/test-all-goals.cjs index.html "$out/all-goals-ui" > "$out/all-goals-ui.txt" 2>&1; echo "all-goals-ui exit=$?" >> "$out/summary.txt"
node .claude/skills/zvenya-goal-replay/scripts/opponents.cjs index.html "$out/opponents" > "$out/opponents.txt" 2>&1; echo "opponents exit=$?" >> "$out/summary.txt"
node .claude/skills/zvenya-app/scripts/test-live-tabs.cjs index.html "$out/live-tabs" > "$out/live-tabs.txt" 2>&1; echo "live-tabs exit=$?" >> "$out/summary.txt"
node .claude/skills/zvenya-goal-replay/scripts/test-review.cjs index.html > "$out/video-review.txt" 2>&1; echo "video-review exit=$?" >> "$out/summary.txt"
node .claude/skills/zvenya-app/scripts/test-lineup.cjs index.html "$out/lineup-ui" > "$out/lineup-ui.txt" 2>&1; echo "lineup-ui exit=$?" >> "$out/summary.txt"
node .claude/skills/zvenya-app/scripts/test-matchdays.cjs index.html "$out/matchdays-ui" > "$out/matchdays-ui.txt" 2>&1; echo "matchdays-ui exit=$?" >> "$out/summary.txt"
node .claude/skills/zvenya-app/scripts/test-day-card.cjs index.html "$out/day-card" > "$out/day-card.txt" 2>&1; echo "day-card exit=$?" >> "$out/summary.txt"
node .claude/skills/zvenya-app/scripts/test-midnight.cjs index.html > "$out/midnight.txt" 2>&1; echo "midnight exit=$?" >> "$out/summary.txt"
node .claude/skills/zvenya-app/scripts/test-xg.cjs index.html "$out/xg" > "$out/xg.txt" 2>&1; echo "xg exit=$?" >> "$out/summary.txt"
node .claude/skills/zvenya-app/scripts/test-periods.cjs index.html "$out/periods" > "$out/periods.txt" 2>&1; echo "periods exit=$?" >> "$out/summary.txt"
node .github/khl/test_todo.js > "$out/khl.txt" 2>&1; echo "khl exit=$?" >> "$out/summary.txt"
python3 .github/khl/test_restore_toi.py > "$out/restore-toi.txt" 2>&1; echo "restore-toi exit=$?" >> "$out/summary.txt"
python3 .github/data/test_availability.py > "$out/availability.txt" 2>&1; echo "availability exit=$?" >> "$out/summary.txt"
node .claude/skills/zvenya-app/scripts/test-status.cjs index.html "$out/status-ui" > "$out/status-ui.txt" 2>&1; echo "status-ui exit=$?" >> "$out/summary.txt"
python3 .github/data/test_add_game.py index.html > "$out/addgame.txt" 2>&1; echo "addgame exit=$?" >> "$out/summary.txt"
cmp -s index.html "$out/before.html" || echo "WARN index.html changed by test_add_game" >> "$out/summary.txt"
python3 -B .github/data/test_season_recovery.py > "$out/season-recovery.txt" 2>&1; echo "season-recovery exit=$?" >> "$out/summary.txt"
node .github/data/test_season.js > "$out/season.txt" 2>&1; echo "season exit=$?" >> "$out/summary.txt"
node .github/qa/web-parts.cjs > "$out/web-parts.txt" 2>&1; echo "web-parts exit=$?" >> "$out/summary.txt"
node .github/qa/check.js index.html "$out/shots" > "$out/check.txt" 2>&1; echo "check exit=$?" >> "$out/summary.txt"
cat "$out/summary.txt" || exit 1
# Ошибка теста или сравнения исходников должна быть видна вызывающему процессу.
if grep -Ev '^[^ ]+ exit=0( |$)' "$out/summary.txt" >&2; then
  echo 'Проверка не завершена полностью. См. журналы в каталоге отчёта.' >&2
  exit 1
fi
