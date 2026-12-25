# Reliable UDP

Three classic reliable-transfer protocols, **Stop-and-Wait, Go-Back-N and Selective Repeat**, implemented over real UDP sockets, plus a channel emulator that drops, corrupts, duplicates, delays and reorders packets. Files arrive intact under every impairment, and experiments measure how each protocol's goodput degrades with loss and reordering.

This is the transport-layer material of a networking course (the ideas inside TCP) built and measured end to end. Standard library only.

## Design

* **Packet**: 11-byte header (type, 32-bit sequence number, length, CRC32) plus up to 1,400 bytes of payload. Corrupted packets fail the CRC and are dropped.
* **Channel emulator** in front of each socket: loss, corruption, duplication, fixed delay and random jitter. One delivery thread with a time-ordered queue keeps packets in order unless jitter reorders them, and a seed makes every run repeatable.
* **Go-Back-N**: cumulative ACKs carrying the next expected sequence number; the receiver drops out-of-order packets; on timeout the sender resends the whole unacknowledged window.
* **Selective Repeat**: an ACK per packet, a receive buffer for out-of-order packets inside the window, per-packet timers, and only timed-out packets are resent.
* **Stop-and-Wait**: Go-Back-N with a window of one.
* **Close**: FIN / FIN-ACK handshake, with the receiver lingering briefly to answer repeated FINs if its FIN-ACK is lost.

## Usage

```bash
python -m rudp myfile.bin --mode sr --window 16 --loss 0.1 --corrupt 0.02 --jitter 0.002
# sr window=16: ... goodput ... kbit/s, ... data packets sent for ... (... retransmissions), integrity OK
```

## Results

`python -m rudp.experiments`: a 60 KB file (43 packets) on localhost, 5 ms one-way delay, 50 ms timeout, window 8, average of 3 seeds. Goodput in kbit/s (retransmissions in brackets). Every transfer was checked byte for byte.

**In-order channel (no jitter)**

| Loss | Stop-and-Wait | Go-Back-N | Selective Repeat |
|---|---|---|---|
| 0% | 1,029 (0) | 6,476 (0) | 6,492 (0) |
| 1% | 962 (0.7) | 6,436 (0) | 4,861 (0.7) |
| 5% | 602 (6.7) | 2,387 (21.7) | 2,124 (6.7) |
| 10% | 440 (13) | 1,812 (37.7) | 1,322 (13) |
| 20% | 259 (26.7) | 894 (70.7) | 754 (26.7) |

**With 0 to 2 ms jitter (packets reorder)**

| Loss | Stop-and-Wait | Go-Back-N | Selective Repeat |
|---|---|---|---|
| 0% | 868 (0) | 423 (158) | **5,429 (0)** |
| 5% | 538 (6.7) | 364 (189) | **1,990 (6.7)** |
| 20% | 247 (26.7) | 287 (240) | **757 (26.7)** |

**Selective Repeat window size at 5% loss:** window 1 → 600, 2 → 944, 4 → 1,330, 8 → 2,124, 16 → 2,842, 32 → 3,565 kbit/s.

What this shows:

* Pipelining matters most: with a 10 ms round trip, Stop-and-Wait reaches about 1 Mbit/s, while an 8-packet window reaches about 6.5 Mbit/s on a clean channel.
* On an in-order channel, Go-Back-N was slightly *faster* than Selective Repeat despite resending more. With cumulative ACKs a lost ACK costs nothing, because the next ACK covers it, whereas Selective Repeat must resend any packet whose own ACK was lost; and resending the window refills the pipe quickly.
* Reordering breaks Go-Back-N: its receiver throws away every packet that arrives early, so even with no loss it resent 158 packets for a 43-packet file and fell below Stop-and-Wait. Selective Repeat buffers early packets and is barely affected.
* Larger windows keep raising goodput until the window covers the bandwidth-delay product of the path.

Full output: [`results/experiments.json`](results/experiments.json).

## Tests

```bash
pip install pytest && pytest -q     # 11 tests, about 3 seconds
```

Packet encoding and CRC rejection, segmentation, clean transfers with zero retransmissions, intact delivery under 15% loss with corruption, duplication and reordering for all three protocols, Selective Repeat retransmitting less than Go-Back-N under reordering, and the CLI.

## Limitations

* Fixed timeout; TCP estimates it from measured round-trip times (Jacobson/Karels) and adds congestion control, which this project does not.
* Sequence numbers do not wrap, and both ends run on one machine.

## License

MIT
