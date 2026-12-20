"""Проверить локальные ссылки и учёт навыков и хуков. Без сети и запуска хуков."""
from pathlib import Path
import re
import sys


def check(root):
    root = root.resolve()
    errors = []
    instructions = root / 'AGENTS.md'
    journal = root / 'docs/regressions.md'

    def references(doc):
        paths = set()
        if not doc.is_file():
            errors.append(f'Нет документа {doc.relative_to(root)}')
            return paths
        for link in re.findall(r'\]\(([^)\s]+)\)', doc.read_text(encoding='utf-8')):
            target = link.split('#', 1)[0]
            if not target or ':' in target or target.startswith('/'):
                continue
            path = (doc.parent / target).resolve()
            if root not in path.parents or not path.exists():
                errors.append(f'{doc.name} — проверьте ссылку {link}')
            paths.add(path)
        return paths

    registered = references(instructions)
    recorded = references(journal)
    if journal not in registered:
        errors.append('Добавьте ссылку на журнал в AGENTS.md')
    skills = sorted((root / '.claude/skills').glob('*/SKILL.md'))
    for path in skills:
        if path not in registered:
            errors.append(f'Нет ссылки в AGENTS.md — {path.relative_to(root)}')
    for pattern in ('.githooks/*', '.claude/hooks/*', '.codex/hooks/*', '.codex/hooks.json'):
        for path in sorted(root.glob(pattern)):
            if path.is_file() and path not in recorded:
                errors.append(f'Опишите хук в журнале — {path.relative_to(root)}')
    if errors:
        print('\n'.join(errors), file=sys.stderr)
        return 1
    print(f'Учтено навыков — {len(skills)}. Проверено локальных ссылок в журнале — {len(recorded)}.')
    return 0


if __name__ == '__main__':
    sys.exit(check(Path(__file__).resolve().parents[4]))
