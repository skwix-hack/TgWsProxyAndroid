import asyncio
import logging

import threading
from collections import deque
from proxy import tg_ws_proxy as core
from proxy.config import proxy_config
import proxy.config as config
from route_search import CANDIDATES, select_routes

_lock = threading.RLock()
_stop = threading.Event()
_thread = None
_state = 'stopped'
_error = ''
_progress = (0, len(CANDIDATES), '')
_lines = deque(maxlen=250)

class LogSink(logging.Handler):
    def emit(self, record):
        message = record.getMessage()
        if 'secret' in message.lower() or 'tg://' in message:
            return
        with _lock:
            _lines.append(self.format(record))

_handler = LogSink()
_handler.setFormatter(logging.Formatter('%(asctime)s  %(message)s', '%H:%M:%S'))
logging.getLogger().addHandler(_handler)

def configure_routes(mode):
    routes = {
        'dc4': {4: '149.154.167.220'},
        'original': {2: '149.154.167.220', 4: '149.154.167.220'},
        'direct': {},
        'auto': {},
    }
    if mode not in routes:
        raise ValueError('Unknown routing mode')
    proxy_config.dc_redirects = routes[mode].copy()


def start(port, secret, verbose, reconnect=True, routing_mode='dc4'):
    global _thread, _state, _error, _progress
    with _lock:
        if _state not in ('stopped', 'error'):
            return
        configure_routes(str(routing_mode))
        _stop.clear()
        _error = ''
        _progress = (0, len(CANDIDATES), '')
        _state = 'searching' if routing_mode == 'auto' else 'starting'
        proxy_config.host = '127.0.0.1'
        proxy_config.port = int(port)
        proxy_config.secret = str(secret)
        logging.getLogger().setLevel(logging.DEBUG if verbose else logging.INFO)
        _thread = threading.Thread(target=_worker, args=(bool(reconnect), str(routing_mode) == 'auto'), daemon=True)
        _thread.start()

def _worker(reconnect, auto):
    global _state, _error
    while not _stop.is_set():
        retry = False
        try:
            asyncio.run(_serve(auto))
            if not _stop.is_set():
                raise RuntimeError('Прокси потерял локальный порт')
        except Exception as exc:
            with _lock:
                _lines.append(f'Ошибка: {exc}')
                retry = reconnect and _state == 'running' and not _stop.is_set()
                if retry:
                    _state = 'starting'
                elif not _stop.is_set():
                    _error = str(exc) or type(exc).__name__
        finally:
            config._refresh_stop.set()
        if not retry or _stop.wait(2):
            break
        auto = False
    with _lock:
        _state = 'error' if _error and not _stop.is_set() else 'stopped'

def _report_probe(done, total, dc, ip, elapsed):
    global _progress
    result = f'{elapsed} мс' if elapsed is not None else 'соединение не установлено'
    with _lock:
        _progress = (done, total, f'DC{dc} · {result}')
        _lines.append(f'Автопоиск: DC{dc} / {ip} · {result}')

def search_progress():
    with _lock:
        return _progress


async def _serve(auto):
    global _state, _progress
    if auto:
        routes = await select_routes(_stop.is_set, _report_probe)
        with _lock:
            if _stop.is_set():
                return
            proxy_config.dc_redirects = routes
            summary = ', '.join(f'DC{dc} → {ip}' for dc, ip in sorted(routes.items()))
            result = summary or 'Используются резервные маршруты'
            _progress = (len(CANDIDATES), len(CANDIDATES), result)
            _lines.append('Автопоиск: ' + result)
            _state = 'starting'
    event = asyncio.Event()
    task = asyncio.create_task(core._run(event))
    try:
        while not task.done():
            if _stop.is_set():
                event.set()
                break
            server = getattr(core, '_server_instance', None)
            if server is not None and server.is_serving():
                with _lock:
                    if not _stop.is_set():
                        _state = 'running'
            await asyncio.sleep(0.1)
        await task
    finally:
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

def stop():
    global _state
    with _lock:
        if _state not in ('stopped', 'error'):
            _state = 'stopping'
        _stop.set()

def status():
    with _lock:
        return _state

def error():
    with _lock:
        return _error

def logs():
    with _lock:
        return '\n'.join(_lines)

def clear_logs():
    with _lock:
        _lines.clear()
