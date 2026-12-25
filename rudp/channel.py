"""An unreliable channel in front of a real UDP socket.

Outgoing datagrams can be dropped, corrupted, duplicated or delayed by a
random amount (which also reorders them). The randomness is seeded so runs
can be repeated.
"""

from __future__ import annotations

import heapq
import itertools
import random
import socket
import threading
import time
from dataclasses import dataclass


@dataclass
class Impairments:
    loss: float = 0.0
    corrupt: float = 0.0
    duplicate: float = 0.0
    delay: float = 0.005      # base one-way delay in seconds
    jitter: float = 0.0       # extra uniform random delay; causes reordering


class LossyChannel:
    def __init__(self, sock: socket.socket, imp: Impairments | None = None, seed: int = 0):
        self.sock, self.imp = sock, imp or Impairments()
        self.rng = random.Random(seed)
        self.lock = threading.Lock()
        self.sent = self.dropped = self.corrupted = self.duplicated = 0
        # one delivery thread and a time-ordered queue: equal delays keep FIFO order
        self._queue: list = []
        self._counter = itertools.count()
        self._wake = threading.Condition(self.lock)
        threading.Thread(target=self._deliver, daemon=True).start()

    def sendto(self, data: bytes, addr):
        with self.lock:
            self.sent += 1
            if self.rng.random() < self.imp.loss:
                self.dropped += 1
                return
            if self.rng.random() < self.imp.corrupt:
                i = self.rng.randrange(len(data))
                data = data[:i] + bytes([data[i] ^ 0xFF]) + data[i + 1 :]
                self.corrupted += 1
            copies = 2 if self.rng.random() < self.imp.duplicate else 1
            self.duplicated += copies - 1
            now = time.monotonic()
            for _ in range(copies):
                due = now + self.imp.delay + self.rng.uniform(0, self.imp.jitter)
                heapq.heappush(self._queue, (due, next(self._counter), data, addr))
            self._wake.notify()

    def _deliver(self):
        while True:
            with self.lock:
                while not self._queue:
                    self._wake.wait()
                due, _, data, addr = self._queue[0]
                wait = due - time.monotonic()
                if wait > 0:
                    self._wake.wait(wait)
                    continue
                heapq.heappop(self._queue)
            try:
                self.sock.sendto(data, addr)
            except OSError:
                return  # socket closed at shutdown
