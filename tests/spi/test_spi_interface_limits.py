"""The direct-SPI interface's limits towards RNS: a bounded outbound queue, a fixed hardware MTU
that leaves room for the IFAC bytes, a counted, logged drop of a frame with a bad CRC, and the
preamble range it accepts."""

import pytest


def test_the_outbound_queue_is_bounded():
    """A packet may wait MAX_DUTY_HOLD seconds for duty allowance; unbounded, a
    chatty local client fills memory on a Pi Zero."""
    from collections import deque

    from loraham_rns.interface import LoRaSPIInterface

    iface = LoRaSPIInterface.__new__(LoRaSPIInterface)
    iface.name = "LoRa"              # set by RNS's Interface.__init__ since rns 1.6 (a class default before)
    iface._tx_queue, iface._tx_dropped = deque(), 0
    iface._tx_event = type("E", (), {"set": lambda self: None})()
    iface.online, iface.max_packet = True, 255

    limit = LoRaSPIInterface.MAX_QUEUE_PACKETS
    for _ in range(limit + 10):
        LoRaSPIInterface.process_outgoing(iface, b"x" * 32)
    assert len(iface._tx_queue) == limit
    assert iface._tx_dropped == 10, "dropped packets must be counted, not silent"


def test_the_hardware_mtu_is_declared_as_fixed():
    """One RNS packet goes in one LoRa payload (255 B max). RNS's base MTU is 500, and
    it only honours an interface's HW_MTU when FIXED_MTU or AUTOCONFIGURE_MTU is set —
    otherwise links keep the 500 B default and oversized packets were dropped here."""
    from loraham_rns.interface import LoRaSPIInterface
    from loraham_rns.radio import MAX_PAYLOAD

    assert LoRaSPIInterface.FIXED_MTU is True
    assert LoRaSPIInterface.AUTOCONFIGURE_MTU is False, \
        "our limit is the radio FIFO, not the bitrate table"
    assert MAX_PAYLOAD == 255


def test_the_mtu_leaves_room_for_the_ifac_bytes():
    """RNS appends the IFAC in Transport.transmit(), AFTER packing: advertising the
    full 255 made a legal 255-byte packet leave as 263 and get dropped here."""
    from loraham_rns.interface import LoRaSPIInterface
    from loraham_rns.radio import MAX_PAYLOAD

    assert LoRaSPIInterface.DEFAULT_IFAC_SIZE == 8
    assert MAX_PAYLOAD - LoRaSPIInterface.DEFAULT_IFAC_SIZE == 247


def test_a_frame_with_a_bad_crc_is_counted_and_logged(tmp_path, monkeypatch):
    """The SPI drivers report a bad CRC apart from silence; the RX loop counts each one and logs the
    running count, and passes nothing of it on to RNS."""
    import RNS
    from spi_interface import FakeRadio, bare_interface

    from loraham_rns.interface import LoRaSPIInterface
    from loraham_rns.radio import CRC_ERROR

    heard = [CRC_ERROR, CRC_ERROR, (b"ok", -70.0, 9.0)]

    class _Polls(FakeRadio):
        def poll_rx(self):
            if not heard:
                iface._run = False      # the fake input is over: end the loop even if the frame was lost
            return heard.pop(0) if heard else None
    iface = bare_interface(tmp_path, _Polls(heard=None, confirm=True))
    logs = []
    monkeypatch.setattr(RNS, "log", lambda msg, level=RNS.LOG_NOTICE, *a, **k: logs.append(str(msg)))

    def stop_after_the_frame(data):
        iface._run = False
        LoRaSPIInterface.process_incoming(iface, data)
    iface.process_incoming = stop_after_the_frame
    iface._rx_loop()
    assert iface.rx_crc_drops == 2
    assert [m for m in logs if "bad CRC" in m][-1].endswith("(2 so far)")
    assert not [m for m in logs if "RX loop error" in m]
    assert iface.owner.inbound_packets == [b"ok"]


@pytest.mark.parametrize("extra,refused", [
    ({"preamble": -1}, True), ({"preamble": 5}, True), ({"preamble": 513}, True),
    ({"preamble": 6}, False), ({"preamble": 512}, False), ({"rnode_framing": "yes"}, False),
])
def test_a_preamble_outside_6_to_512_refuses_the_interface(tmp_path, monkeypatch, extra, refused):
    """The daemon backend bounds the preamble to 6-512; the SPI path took any integer, and -1
    booked a negative airtime."""
    import RNS
    from spi_interface import FakeOwner, spi_config

    from loraham_rns.interface import LoRaSPIInterface

    monkeypatch.setattr(RNS.Interfaces.Interface.Interface, "__init__", lambda self: None)

    class _Stop(Exception):
        pass

    def _no_bus(*a, **k):
        raise _Stop()

    monkeypatch.setattr("loraham_rns.interface.SpiBus", _no_bus)
    iface = LoRaSPIInterface.__new__(LoRaSPIInterface)
    if refused:
        with pytest.raises(ValueError, match="preamble must be between 6 and 512"):
            iface.__init__(FakeOwner(), spi_config(tmp_path, **extra))
    else:
        with pytest.raises(_Stop):
            iface.__init__(FakeOwner(), spi_config(tmp_path, **extra))
