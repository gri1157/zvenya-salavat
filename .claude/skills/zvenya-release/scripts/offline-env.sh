# Подключается из корня проекта. Не загружает пакеты и не читает данные бота.
export ZV_QA_OFFLINE=1 BOT_TOKEN='' ZV_OWNER_ID='' OMP_THREAD_LIMIT=1
qa_home=${ZV_QA_HOME:-"$PWD/../.zvenya"}
if [ -d "$qa_home/node_modules/playwright" ]; then
  export NODE_PATH="$qa_home/node_modules${NODE_PATH:+:$NODE_PATH}"
fi
if [ -d "$qa_home/browsers" ]; then
  export PLAYWRIGHT_BROWSERS_PATH="${PLAYWRIGHT_BROWSERS_PATH:-$qa_home/browsers}"
fi
if [ -f "$qa_home/tessdata/rus.traineddata" ]; then
  export TESSDATA_PREFIX="${TESSDATA_PREFIX:-$qa_home/tessdata}"
fi
if [ -z "${CHROME_PATH:-}" ]; then
  for browser in chromium google-chrome chromium-browser "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"; do
    if command -v "$browser" >/dev/null; then
      export CHROME_PATH="$(command -v "$browser")"
      break
    fi
  done
fi
unset qa_home
