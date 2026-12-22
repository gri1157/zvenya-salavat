"""Проверка полноты вывода. Новые тесты можно добавлять сверх минимума."""
import json
import re


def summary(name, text):
    if name == 'check':
        data = json.loads(text)
        return data['ok'] is True and all(data[k] == [] for k in ('errors', 'failedChecks', 'overflow'))
    return bool(re.search({
        'postgame-audit': r'Сверка после матча .* проверены без сети\.',
        'pipelines': r'Проверены YAML, .+ связи задач ',
        'recovery': r'Проверены резерв, .+ отсутствие повторов\.',
    }[name], text))


def verify(job, state, text, png):
    """Count test cases separately from progress markers and script summaries."""
    name, kind = job['name'], job['evidence']
    count = 0
    if state != 'passed':
        return state, count
    if re.search(r'\bskip(?:ped|ping)?\b(?![=: ]+0\b)|не проверен[аоы]?\b|пропущено\b|^\s*пропуск\b',
                 text, re.I | re.M):
        return 'skipped', count
    if re.search(r'^✗|\b(?:WARN|PARTIAL|FAILED|ERRORS?)\b|^\s*частично\b', text, re.M):
        return 'partial', count
    if kind == 'unittest':
        matches = re.findall(r'^Ran (\d+) tests? in ', text, re.M)
        if len(matches) == 1 and text.rstrip().endswith('\nOK'):
            count = int(matches[0])
    elif kind == 'checks':
        count = len(re.findall(r'^(?:✓|ок )', text, re.M))
        if not text.rstrip().endswith('ВСЁ В ПОРЯДКЕ'):
            return 'partial', count
        if name == 'bot' and not all(s in text for s in ('✓ картинка 06.12', '✓ картинка 29.11')):
            return 'partial', count
        if name == 'teams' and '✓ картинка не состава (другая команда' not in text:
            return 'partial', count
    elif kind == 'markers':
        count = len(re.findall(r'^(?:OK\b|✓)|rows checked, .* OK$', text, re.M))
    else:
        try:
            count = int(summary(name, text.strip()))
        except (ValueError, KeyError, TypeError):
            return 'partial', 0
    if count < int(job['minimum']) or png < int(job['png']):
        return 'partial', count
    return state, count
