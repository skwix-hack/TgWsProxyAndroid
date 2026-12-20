"""Measure Telegram WebSocket setup time before selecting Android DC routes."""

import asyncio
import time

from proxy.raw_websocket import RawWebSocket, WsHandshakeError
from proxy.utils import DC_DEFAULT_IPS, ws_domains

OVERRIDE_IP = '149.154.167.220'
CANDIDATES = tuple(
    (dc, ip) for dc in (2, 4) for ip in (OVERRIDE_IP, DC_DEFAULT_IPS[dc])
)


async def _probe_domain(ip, domain):
    started = time.monotonic()
    try:
        socket = await RawWebSocket.connect(ip, domain, timeout=4)
    except (OSError, EOFError, ValueError, asyncio.TimeoutError, WsHandshakeError):
        return None
    elapsed_ms = round((time.monotonic() - started) * 1000)
    try:
        await asyncio.wait_for(socket.close(), timeout=0.3)
    except (OSError, asyncio.TimeoutError):
        pass
    return elapsed_ms


async def _probe(dc, ip):
    # Measure both WebSocket domains and use the first successful result.
    tasks = [asyncio.create_task(_probe_domain(ip, domain)) for domain in ws_domains(dc, True)]
    try:
        for attempt in asyncio.as_completed(tasks):
            elapsed = await attempt
            if elapsed is not None:
                return dc, ip, elapsed
        return dc, ip, None
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def select_routes(stopped, report):
    tasks = {asyncio.create_task(_probe(dc, ip)) for dc, ip in CANDIDATES}
    pending = tasks.copy()
    best = {}
    completed = 0
    try:
        while pending and not stopped():
            done, pending = await asyncio.wait(pending, timeout=0.1,
                                               return_when=asyncio.FIRST_COMPLETED)
            if stopped():
                break
            for task in done:
                dc, ip, elapsed = task.result()
                completed += 1
                report(completed, len(tasks), dc, ip, elapsed)
                if elapsed is not None:
                    candidate = (elapsed, ip != DC_DEFAULT_IPS[dc], ip)
                    if dc not in best or candidate < best[dc]:
                        best[dc] = candidate
        return {dc: candidate[2] for dc, candidate in best.items()}
    finally:
        for task in pending:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
