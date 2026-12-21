---
name: graphify
description: Карта JavaScript «Звеньев Салавата» через локальный Graphify 0.9.132 перед изменением index.html. Поиск связей и вызовов функций по именам без облачного анализа кода.
---

# Graphify для «Звеньев Салавата»

Используйте установленный CLI [Graphify](https://pypi.org/project/graphifyy/0.9.132/). Этот адаптер проекта работает в Linux с Python 3.12 и bubblewrap. Из корня запустите `python3 .agents/skills/graphify/map.py`. Для поиска пути укажите два имени, например `python3 .agents/skills/graphify/map.py recover cover`. Файл графа сохраняется в отдельном каталоге, путь выводится при запуске. Проверьте строки по исходнику. Связь contains обозначает вложенность, обработчики событий могут отсутствовать.

На чистой машине один раз установите CLI в отдельное окружение. Сеть нужна только для установки. Команды не регистрируют глобальные хуки.

```sh
V="${ZV_QA_HOME:-$PWD/../.zvenya}/graphify-0.9.132"
python3.12 -m venv --without-pip "$V"
uv pip install --no-config --python "$V/bin/python" --index-url https://pypi.org/simple --only-binary :all: 'https://files.pythonhosted.org/packages/3f/83/abda584e9b6b77140ab3166bf8e435f2d2112205ff3962542470ee64937c/graphifyy-0.9.132-py3-none-any.whl#sha256=118465ee4112d4565f29d615279d7f500b53bf1b0a8f3fcea2d8dd9680bf6a18'
```

Не отправляйте исходники сервисам анализа. Если изоляция недоступна, сообщите об ограничении. Не открывайте доступ к сети для разбора.
