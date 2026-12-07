"""The SX127x driver's own refusals."""

import pytest


def test_sx127x_refuses_sf6():
    from loraham_rns.sx127x import SX127x
    radio = SX127x.__new__(SX127x)
    with pytest.raises(ValueError, match="SF7-12"):
        radio.configure(868_500_000, 125_000, 6, 5, 14)


def test_a_frame_with_a_bad_crc_is_told_apart_from_nothing_received():
    from loraham_rns.radio import CRC_ERROR
    from loraham_rns.sx127x import IRQ_CRC_ERROR, IRQ_RX_DONE, SX127x

    def radio(flags):
        r = SX127x.__new__(SX127x)                                  # no GPIO/hardware
        r.bus = type("B", (), {"xfer": lambda self, data: [0, flags]})()   # every register read returns `flags`
        return r
    assert radio(IRQ_RX_DONE | IRQ_CRC_ERROR).poll_rx() is CRC_ERROR
    assert radio(0).poll_rx() is None
