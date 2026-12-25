import os
import random

import pytest

from rudp.channel import Impairments
from rudp.cli import main
from rudp.packet import ACK, DATA, CorruptPacket, Packet, segment
from rudp.protocol import transfer


def test_packet_roundtrip_and_corruption():
    p = Packet(DATA, 7, b"hello")
    raw = p.encode()
    assert Packet.decode(raw) == p
    flipped = raw[:-1] + bytes([raw[-1] ^ 1])
    with pytest.raises(CorruptPacket):
        Packet.decode(flipped)
    with pytest.raises(CorruptPacket):
        Packet.decode(b"\x01\x02")
    with pytest.raises(ValueError):
        Packet(ACK, 0, b"x" * 2000).encode()


def test_segment():
    assert [len(c) for c in segment(b"a" * 3000)] == [1400, 1400, 200]
    assert segment(b"") == [b""]


@pytest.mark.parametrize("mode,window", [("stop_and_wait", 1), ("gbn", 8), ("sr", 8)])
def test_clean_channel(mode, window):
    data = os.urandom(20_000)
    st, got = transfer(data, mode, window, imp=Impairments(delay=0.001))
    assert got == data and st.retransmissions == 0


@pytest.mark.parametrize("mode", ["stop_and_wait", "gbn", "sr"])
def test_survives_loss_corruption_duplication_and_reordering(mode):
    data = random.Random(5).randbytes(30_000)
    imp = Impairments(loss=0.15, corrupt=0.05, duplicate=0.05, delay=0.002, jitter=0.003)
    st, got = transfer(data, mode, 8, 0.03, imp, seed=3)
    assert got == data
    assert st.retransmissions > 0


def test_selective_repeat_retransmits_less_than_gbn_under_reordering():
    data = random.Random(1).randbytes(30_000)
    imp = Impairments(loss=0.05, delay=0.002, jitter=0.002)
    gbn, _ = transfer(data, "gbn", 8, 0.03, imp, seed=4)
    sr, _ = transfer(data, "sr", 8, 0.03, imp, seed=4)
    assert sr.retransmissions < gbn.retransmissions


def test_bad_mode():
    with pytest.raises(ValueError):
        transfer(b"x", "tcp")


def test_cli(tmp_path, capsys):
    f = tmp_path / "f.bin"
    f.write_bytes(os.urandom(5000))
    assert main([str(f), "--mode", "sr", "--loss", "0.1", "--delay", "0.001"]) == 0
    assert "integrity OK" in capsys.readouterr().out
