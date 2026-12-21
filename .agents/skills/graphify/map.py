"""Map the inline script with Graphify. No repository mount or external network."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('names', nargs='*', help='Optional start and end function names')
    args = parser.parse_args()
    if len(args.names) not in (0, 2):
        parser.error('Укажите две функции или запустите без аргументов.')
    root = Path(__file__).resolve().parents[3]
    home = Path(os.environ.get('ZV_QA_HOME', root.parent / '.zvenya')).resolve()
    venv = home / 'graphify-0.9.132'
    python = venv / 'bin/python'
    if home.is_relative_to(root) or not python.is_file():
        parser.error('Установите Graphify вне репозитория по инструкции SKILL.md.')
    runtime = python.resolve().parents[1]
    html = (root / 'index.html').read_text(encoding='utf-8')
    # Graphify classifies HTML as documentation. Preserve original line numbers.
    scripts = list(re.finditer(r'<script>(.*?)</script>', html, re.S | re.I))
    if len(scripts) != 1:
        parser.error('Изменилась структура index.html. Проверьте границы скрипта.')
    block = scripts[0]
    out = Path(tempfile.mkdtemp(prefix='map-', dir=home))
    with tempfile.TemporaryDirectory(dir=home) as src:
        Path(src, 'index.js').write_text('\n' * html.count('\n', 0, block.start(1)) + block[1], encoding='utf-8')
        box = ['bwrap', '--unshare-net', '--unshare-pid', '--unshare-ipc', '--unshare-uts',
               '--die-with-parent', '--new-session', '--cap-drop', 'ALL', '--clearenv',
               '--ro-bind', '/usr', '/usr', '--symlink', 'usr/lib', '/lib', '--symlink', 'usr/lib64', '/lib64',
               '--ro-bind', str(venv), '/venv', '--ro-bind', src, '/in', '--bind', str(out), '/out',
               '--dev', '/dev', '--proc', '/proc', '--tmpfs', '/tmp', '--dir', '/tmp/home',
               '--setenv', 'HOME', '/tmp/home', '--setenv', 'PATH', '/venv/bin:/usr/bin',
               '--setenv', 'GRAPHIFY_BACKEND', 'none', '--setenv', 'GRAPHIFY_NO_AUTO_REFRESH', '1',
               '--setenv', 'GRAPHIFY_QUERY_LOG_DISABLE', '1', '--chdir', '/out']
        if not runtime.is_relative_to('/usr'):
            box += ['--ro-bind', str(runtime), str(runtime)]
        cli = box + ['/venv/bin/python', '-I', '-B', '-m', 'graphify']
        subprocess.run(cli + ['extract', '/in', '--code-only', '--no-gitignore', '--max-workers', '1',
                              '--out', '/out'], check=True)
        print(out / 'graphify-out/graph.json', flush=True)
        if args.names:
            subprocess.run(cli + ['path', *args.names, '--graph', '/out/graphify-out/graph.json'], check=True)


if __name__ == '__main__':
    main()
