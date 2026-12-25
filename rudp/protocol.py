"""Sender and receiver for three reliable-transfer protocols.

* ``stop_and_wait``: Go-Back-N with a window of 1.
* ``gbn``: Go-Back-N. Cumulative ACKs ("next expected sequence number"); on
  timeout, resend every unacknowledged packet. The receiver discards
  out-of-order packets.
* ``sr``: Selective Repeat. One ACK per packet; the receiver buffers
  out-of-order packets within its window; only timed-out packets are resent.

Sequence numbers are 32-bit and do not wrap within one transfer.
"""

from __future__ import annotations

import socket
import threading
import time
from dataclasses import dataclass

from .channel import Impairments, LossyChannel
from .packet import ACK, DATA, FIN, FIN_ACK, CorruptPacket, Packet, segment


@dataclass
class TransferStats:
    protocol: str
    window: int
    bytes: int
    packets: int
    data_sent: int = 0
    retransmissions: int = 0
    acks_received: int = 0
    corrupt_received: int = 0
    seconds: float = 0.0

    @property
    def goodput_kbps(self) -> float:
        return 8 * self.bytes / 1000 / self.seconds if self.seconds else 0.0

    @property
    def efficiency(self) -> float:
        """Useful data packets / data packets sent."""
        return self.packets / self.data_sent if self.data_sent else 0.0


class Receiver(threading.Thread):
    def __init__(self, mode: str, window: int, imp: Impairments | None = None, seed: int = 1):
        super().__init__(daemon=True)
        self.mode, self.window = mode, window
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.settimeout(0.05)
        self.addr = self.sock.getsockname()
        self.chan = LossyChannel(self.sock, imp, seed)
        self.data: dict[int, bytes] = {}
        self.delivered = bytearray()
        self.expected = 0
        self.finished = threading.Event()
        self.stop_flag = threading.Event()
        self.corrupt = 0

    def run(self):
        linger_until = None
        while not self.stop_flag.is_set():
            if linger_until and time.time() > linger_until:
                break
            try:
                raw, peer = self.sock.recvfrom(65535)
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                p = Packet.decode(raw)
            except CorruptPacket:
                self.corrupt += 1
                continue
            if p.kind == FIN:
                self.chan.sendto(Packet(FIN_ACK, p.seq).encode(), peer)
                self.finished.set()
                linger_until = time.time() + 0.3  # answer repeated FINs if our FIN_ACK was lost
                continue
            if p.kind != DATA:
                continue
            if self.mode == "sr":
                if self.expected <= p.seq < self.expected + self.window:
                    self.data.setdefault(p.seq, p.payload)
                if p.seq < self.expected + self.window:
                    self.chan.sendto(Packet(ACK, p.seq).encode(), peer)
                while self.expected in self.data:
                    self.delivered += self.data.pop(self.expected)
                    self.expected += 1
            else:
                if p.seq == self.expected:
                    self.delivered += p.payload
                    self.expected += 1
                self.chan.sendto(Packet(ACK, self.expected).encode(), peer)
        self.sock.close()

    def stop(self):
        self.stop_flag.set()


def send(data: bytes, dest, mode: str = "gbn", window: int = 8, timeout: float = 0.05,
         imp: Impairments | None = None, seed: int = 2, max_seconds: float = 120) -> TransferStats:
    if mode == "stop_and_wait":
        mode, window = "gbn", 1
        label = "stop_and_wait"
    else:
        label = mode
    if mode not in ("gbn", "sr"):
        raise ValueError("mode must be stop_and_wait, gbn or sr")
    chunks = segment(data)
    n = len(chunks)
    st = TransferStats(label, window, len(data), n)
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", 0))
    sock.settimeout(0.002)
    chan = LossyChannel(sock, imp, seed)
    base = nxt = 0
    sent_at: dict[int, float] = {}
    acked: set[int] = set()
    start = time.time()

    def transmit(seq, retx=False):
        chan.sendto(Packet(DATA, seq, chunks[seq]).encode(), dest)
        sent_at[seq] = time.time()
        st.data_sent += 1
        st.retransmissions += retx

    try:
        while base < n:
            if time.time() - start > max_seconds:
                raise TimeoutError("transfer did not finish")
            while nxt < n and nxt < base + window:
                transmit(nxt)
                nxt += 1
            try:
                raw, _ = sock.recvfrom(65535)
                p = Packet.decode(raw)
                if p.kind == ACK:
                    st.acks_received += 1
                    if mode == "gbn":
                        if p.seq > base:
                            base = p.seq
                    else:
                        acked.add(p.seq)
                        while base in acked:
                            base += 1
            except socket.timeout:
                pass
            except CorruptPacket:
                st.corrupt_received += 1
            now = time.time()
            if mode == "gbn":
                if base < nxt and now - sent_at[base] > timeout:
                    for s in range(base, nxt):
                        transmit(s, retx=True)
            else:
                for s in range(base, nxt):
                    if s not in acked and now - sent_at[s] > timeout:
                        transmit(s, retx=True)
        # close: FIN until FIN_ACK
        for _ in range(50):
            chan.sendto(Packet(FIN, n).encode(), dest)
            deadline = time.time() + timeout
            got = False
            while time.time() < deadline:
                try:
                    raw, _ = sock.recvfrom(65535)
                    if Packet.decode(raw).kind == FIN_ACK:
                        got = True
                        break
                except (socket.timeout, CorruptPacket):
                    pass
            if got:
                break
    finally:
        st.seconds = time.time() - start
        sock.close()
    return st


def transfer(data: bytes, mode="gbn", window=8, timeout=0.05, imp=None, seed=0):
    """Run a receiver and a sender on localhost; return (stats, bytes received)."""
    rx = Receiver("sr" if mode == "sr" else "gbn", window, imp, seed + 100)
    rx.start()
    try:
        st = send(data, rx.addr, mode, window, timeout, imp, seed)
        rx.finished.wait(2)
    finally:
        rx.stop()
        rx.join(2)
    return st, bytes(rx.delivered)
