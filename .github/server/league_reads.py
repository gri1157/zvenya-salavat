"""Совместное чтение одного публичного протокола внутри процесса бота."""
import threading
import time
from collections import OrderedDict
from concurrent.futures import Future, TimeoutError

# Меньше любого периода опроса. Храним только неизменяемые байты, не события бота.
WINDOW = 2
_lock = threading.Lock()
_reads = OrderedDict()


def read(url, download, *, urgent=False):
    """Клуб всегда читает сам. Карточки и повторы могут присоединиться к чтению."""
    with _lock:
        now = time.monotonic()
        while _reads and now - next(iter(_reads.values()))[0] >= WINDOW:
            _reads.popitem(last=False)
        prior = _reads.get(url)
        if urgent or not prior:
            future = Future()
            _reads[url] = now, future
            _reads.move_to_end(url)
            if len(_reads) > 8:
                _reads.popitem(last=False)
            prior = None

    # Ни сеть, ни ожидание чужого ответа не занимают общую блокировку.
    if prior:
        start, pending = prior
        try:
            data = pending.result(timeout=min(0.4, WINDOW - (now - start)))
            if data and time.monotonic() - start < WINDOW:
                return data
        except TimeoutError:
            pass
        return download()

    data = None
    try:
        data = download()
        return data
    finally:
        with _lock:
            # Поздний ответ Lite не затирает более свежий ответ клуба.
            if (not urgent or not data) and _reads.get(url) == (now, future):
                del _reads[url]
        future.set_result(data)
