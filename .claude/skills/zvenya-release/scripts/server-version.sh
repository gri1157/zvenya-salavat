#!/bin/bash
# Запускает «Проверку бота» на main и печатает, какая версия на сервере: bash server-version.sh
gh api -X POST repos/gri1157/zvenya-salavat/actions/workflows/botcheck.yml/dispatches -f ref=main
sleep 20
until s=$(gh run list -w botcheck.yml -L1 --json status,conclusion,databaseId --jq '.[0]|.status+" "+(.conclusion//"")+" "+(.databaseId|tostring)') \
  && echo "$s" | grep -q '^completed'; do sleep 15; done
echo "$s"
gh run view "$(echo "$s" | awk '{print $3}')" --log 2>/dev/null | grep -o 'Сервер:.*' | head -2
