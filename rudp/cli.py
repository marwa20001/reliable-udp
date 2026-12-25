"""Send a file across the lossy localhost channel and check it arrives intact.

    python -m rudp somefile.bin --mode sr --window 16 --loss 0.1 --jitter 0.002
"""

from __future__ import annotations

import argparse
import hashlib
import sys

from .channel import Impairments
from .protocol import transfer


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="rudp")
    ap.add_argument("file")
    ap.add_argument("--mode", default="sr", choices=["stop_and_wait", "gbn", "sr"])
    ap.add_argument("--window", type=int, default=8)
    ap.add_argument("--timeout", type=float, default=0.05)
    ap.add_argument("--loss", type=float, default=0.0)
    ap.add_argument("--corrupt", type=float, default=0.0)
    ap.add_argument("--duplicate", type=float, default=0.0)
    ap.add_argument("--delay", type=float, default=0.005)
    ap.add_argument("--jitter", type=float, default=0.0)
    args = ap.parse_args(argv)
    try:
        data = open(args.file, "rb").read()
    except OSError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    imp = Impairments(args.loss, args.corrupt, args.duplicate, args.delay, args.jitter)
    st, got = transfer(data, args.mode, args.window, args.timeout, imp)
    ok = hashlib.sha256(got).hexdigest() == hashlib.sha256(data).hexdigest()
    print(f"{st.protocol} window={st.window}: {st.bytes} bytes in {st.seconds:.2f}s, "
          f"goodput {st.goodput_kbps:.0f} kbit/s, {st.data_sent} data packets sent for {st.packets} "
          f"({st.retransmissions} retransmissions), integrity {'OK' if ok else 'FAILED'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
