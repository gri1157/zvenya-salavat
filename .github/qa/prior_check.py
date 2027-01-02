"""После сборщика ищем полную проверку той же версии main. Только чтение GitHub."""
import json
import os
import subprocess
import time

WORKFLOW = '.github/workflows/check.yml'
JOB = 'Автопроверка'
STEP = 'Проверки по две без внешней сети'
UPLOAD = 'Run actions/upload-artifact@v4'
ACTIVE = {'queued', 'pending', 'in_progress'}


def api(path):
    base = 'repos/' + os.environ['GITHUB_REPOSITORY'] + '/actions/'
    return json.loads(subprocess.check_output(['gh', 'api', base + path], timeout=5))


def search(sha, number, get):
    # github.sha — вершина main при поступлении события. Сборщик мог создать
    # новый коммит, поэтому его исходный workflow_run.head_sha не подходит.
    data = get('workflows/check.yml/runs?branch=main&head_sha=' + sha + '&per_page=100')
    candidates = [r for r in data['workflow_runs']
                  if r['path'] == WORKFLOW and r['head_branch'] == 'main' and r['head_sha'] == sha
                  and r['event'] in ('push', 'workflow_run') and r['run_number'] < number
                  and (r['status'] in ACTIVE or r['conclusion'] == 'success')]
    # Два одновременных события смотрят только назад, по порядку выдачи номеров.
    # Сначала самый ранний запуск. Обычно достаточно одного запроса за заданиями.
    waiting = False
    for run in sorted(candidates, key=lambda r: r['run_number'])[:3]:
        rid, attempt = run['id'], run['run_attempt']
        jobs = get(f'runs/{rid}/attempts/{attempt}/jobs?per_page=100')['jobs']
        for job in jobs:
            if (job['name'] != JOB or job['head_sha'] != sha or job['head_branch'] != 'main'
                    or job['run_id'] != rid or job['run_attempt'] != attempt):
                continue
            if run['status'] in ACTIVE and job['status'] in ACTIVE:
                return rid, 'идёт'
            if (run['status'] == 'completed' and job['status'] == 'completed' and job['conclusion'] == 'success'
                    and {STEP, UPLOAD} <= {s['name'] for s in job['steps'] if s['conclusion'] == 'success'}):
                return rid, 'прошла'
        # У более раннего события мог ещё выполняться только этап сверки.
        waiting |= run['status'] in ACTIVE
    return None, waiting


def previous(sha, number, get=api, pause=time.sleep):
    try:
        for delay in (2, 4, 6, 0):
            rid, state = search(sha, number, get)
            if rid:
                return rid, state
            if not state or not delay:
                break
            pause(delay)
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError):
        print('Не удалось подтвердить историю. Выполняем все проверки.')
    return None


if __name__ == '__main__':
    old = previous(os.environ['GITHUB_SHA'], int(os.environ['GITHUB_RUN_NUMBER']))
    if old:
        rid, state = old
        url = os.environ['GITHUB_SERVER_URL'] + '/' + os.environ['GITHUB_REPOSITORY']
        note = f'Полная проверка {state} для этого коммита. {url}/actions/runs/{rid}'
        print(note)
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf8') as summary:
            print(note, file=summary)
        with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf8') as output:
            print('existing=true', file=output)
    else:
        print('Нужна полная проверка этого коммита.')
