"""Measure goodput and retransmissions under loss and reordering.

    python -m rudp.experiments

Runs real UDP transfers on localhost through the lossy channel
(5 ms one-way delay, 50 ms retransmission timeout).
"""

from __future__ import annotations

import json
import random
import statistics
from pathlib import Path

from .channel import Impairments
from .protocol import transfer

SIZE = 60_000
SEEDS = (1, 2, 3)


def run(mode, window, loss, jitter):
    rows = []
    for seed in SEEDS:
        data = random.Random(seed).randbytes(SIZE)
        st, got = transfer(data, mode, window, 0.05, Impairments(loss=loss, delay=0.005, jitter=jitter), seed)
        if got != data:
            raise AssertionError(f"corrupted transfer: {mode} loss={loss} seed={seed}")
        rows.append(st)
    return {"goodput_kbps": round(statistics.mean(s.goodput_kbps for s in rows)),
            "retransmissions": round(statistics.mean(s.retransmissions for s in rows), 1),
            "efficiency": round(statistics.mean(s.efficiency for s in rows), 3)}


def main(out="results"):
    res = {"file_bytes": SIZE, "packets": -(-SIZE // 1400), "one_way_delay_ms": 5, "timeout_ms": 50,
           "seeds": len(SEEDS), "loss_sweep": {}, "window_sweep_sr_5pct_loss": {}}
    for jitter in (0.0, 0.002):
        key = f"jitter_{int(jitter * 1000)}ms"
        res["loss_sweep"][key] = {}
        for loss in (0.0, 0.01, 0.05, 0.10, 0.20):
            res["loss_sweep"][key][str(loss)] = {
                "stop_and_wait": run("stop_and_wait", 1, loss, jitter),
                "gbn_w8": run("gbn", 8, loss, jitter),
                "sr_w8": run("sr", 8, loss, jitter),
            }
            print(key, loss, {k: v["goodput_kbps"] for k, v in res["loss_sweep"][key][str(loss)].items()}, flush=True)
    for w in (1, 2, 4, 8, 16, 32):
        res["window_sweep_sr_5pct_loss"][w] = run("sr", w, 0.05, 0.0)
    Path(out).mkdir(exist_ok=True)
    Path(out, "experiments.json").write_text(json.dumps(res, indent=2))
    print(json.dumps(res["window_sweep_sr_5pct_loss"], indent=2))


if __name__ == "__main__":
    main()
