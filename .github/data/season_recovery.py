"""Контроль двух окон календаря. Решение без записи, таймер основного запуска и отдельный резерв."""
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode
import json
import os
import subprocess

UFA = timezone(timedelta(hours=5))
CALENDAR = '.github/workflows/season.yml'
WRITERS = {'.github/workflows/' + name + '.yml'
           for name in ('league', 'match', 'khl-protocols', 'myscore', 'farm', 'so', 'gate')}
STEP = 'Календари КХЛ, ВХЛ, МХЛ'
PREFIX = 'Резерв календаря '


def window(now):
    local = now.astimezone(UFA)
    morning = local.replace(hour=8, minute=30, second=0, microsecond=0)
    evening = morning + timedelta(hours=8)
    if local < morning:
        return evening - timedelta(days=1)
    return morning if local < evening else evening


def parse(value):
    stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if stamp.tzinfo is None:
        raise ValueError('В истории отсутствует часовой пояс')
    return stamp


def decide(now, runs, jobs, *, current=None, requested=''):
    """current задан внутри season после получения блокировки league."""
    start = window(now)
    slot = start.strftime('%Y-%m-%dT%H:%M')
    if requested and requested != slot:
        return '', 'окно уже сменилось'
    if current is None and now < start + timedelta(hours=1):
        return '', 'ожидаем основной запуск'

    candidates = []
    for run in runs:
        if run['head_branch'] != 'main' or run['id'] == current:
            continue
        path = run['path']
        if current is None and path in WRITERS | {CALENDAR} and run['status'] != 'completed':
            return '', 'занята очередь ' + path
        if path != CALENDAR:
            continue
        if (current is None and run['event'] == 'workflow_dispatch'
                and run['display_title'] == PREFIX + slot):
            return '', 'резерв для этого окна уже запускался'
        if (run['status'] == 'completed' and run['conclusion'] == 'success'
                and parse(run['updated_at']) >= start):
            candidates.append(run)

    for run in candidates:
        # Успешное задание с пропущенным сбором не доказывает свежесть.
        # Время шага также учитывает очередь и переход через полночь.
        for job in jobs(run['id']):
            if job['conclusion'] != 'success':
                continue
            for step in job['steps']:
                if (step['name'] == STEP and step['conclusion'] == 'success'
                        and parse(step['started_at']) >= start):
                    return '', 'сбор подтверждён ' + str(run['id'])
    return slot, 'нужна сверка трёх лиг'


def api(path):
    response = subprocess.check_output(['gh', 'api', 'repos/{owner}/{repo}/actions/' + path])
    return json.loads(response)


def history(now):
    # Не отбрасываем занятые задачи. Неполную историю нельзя считать пропуском.
    since = (window(now) - timedelta(days=1)).astimezone(timezone.utc)
    query = urlencode({'created': since.strftime('>=%Y-%m-%dT%H:%M:%SZ')})
    result = {}
    for page in range(1, 11):
        data = api(f'runs?branch=main&per_page=100&page={page}&{query}')
        if not data['workflow_runs']:
            break
        for item in data['workflow_runs']:
            result[item['id']] = item
        if len(result) == data['total_count']:
            return list(result.values())
    raise ValueError('История запусков недоступна или неполна')


def jobs(run):
    data = api(f'runs/{run}/jobs?per_page=100')
    if not data['jobs'] or len(data['jobs']) != data['total_count']:
        raise ValueError('Нет подтверждения шагов календаря')
    return data['jobs']


def main():
    mode = os.environ['MODE']
    if mode not in ('watch', 'collect'):
        raise ValueError('Неизвестный режим')
    current = int(os.environ['GITHUB_RUN_ID']) if mode == 'collect' else None
    state = api('workflows/season.yml')
    if state['path'] != CALENDAR or state['state'] != 'active':
        raise ValueError('Календарь сезона не активен')
    now = datetime.now(UFA)
    morning = os.environ.get('MORNING_SLOT', '')
    recovery = os.environ.get('RECOVERY_SLOT', '')
    if morning and (recovery or not morning.endswith('T08:30')):
        raise ValueError('Недопустимая метка утреннего запуска')
    slot, reason = decide(now, history(now), jobs, current=current, requested=morning or recovery)
    print(reason, slot)
    with open(os.environ['GITHUB_OUTPUT'], 'a') as out:
        print('slot=' + slot, file=out)


if __name__ == '__main__':
    main()
