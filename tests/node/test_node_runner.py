"""The service runner: its refusals before it reports ready, and what ends it once running."""

import signal
import socket
import subprocess
import sys
import types

import pytest
import RNS

from loraham_rns import node
from loraham_rns.daemon import LoRaDaemonInterface


@pytest.mark.parametrize("daemon_backend,ticks", [(False, 1), (True, 3)])
def test_offline_ends_the_runner_only_where_offline_is_a_fault(tmp_path, monkeypatch, daemon_backend, ticks):
    """The direct-SPI interface goes offline only with a fault: the runner exits at once. The daemon
    interface's offline is a hold (the daemon's radio not ready): the runner stays until a fault.
    Driven through main() with the node's surroundings faked; each check tick advances the script."""
    iface = types.SimpleNamespace(name="LoRa r1", online=True, fatal=None, bitrate=1)
    if daemon_backend:
        iface.OFFLINE_IS_FATAL = LoRaDaemonInterface.OFFLINE_IS_FATAL
    (tmp_path / "config").write_text("[interfaces]\n  [[Client]]\n    listen_ip = 0.0.0.0\n")   # open to the network: not refused
    script = [lambda: setattr(iface, "online", False), lambda: None,
              lambda: setattr(iface, "fatal", "radio failed")]
    done = []

    def tick(_seconds):
        script[len(done)]()
        done.append(1)

    reticulum = types.SimpleNamespace(is_connected_to_shared_instance=False, is_standalone_instance=False)
    monkeypatch.setattr(RNS, "Reticulum", lambda **_kw: reticulum)
    monkeypatch.setattr(RNS.Transport, "interfaces", [iface])
    monkeypatch.setattr(node, "_wait_own_listener", lambda port: True)      # the client port: a host seam
    monkeypatch.setattr(node, "time", types.SimpleNamespace(sleep=tick, monotonic=node.time.monotonic,
                                                            time=node.time.time))
    monkeypatch.setattr(signal, "signal", lambda *a: None)
    ready = tmp_path / "ready"
    rc = node.main(["--config", str(tmp_path), "--interface", "LoRa r1", "--ready-file", str(ready),
                    "--client-allow", "127.0.0.1"])           # LHPC passes it; the node only accepts it
    assert (rc, len(done)) == (node.EXIT_RADIO_FATAL, ticks)
    assert not ready.exists()


@pytest.mark.parametrize("bind", ["127.0.0.1", "0.0.0.0"])
def test_the_nodes_own_client_port_counts_at_any_address(bind):
    """Only 127.0.0.1 counted: a node whose config opens the port to the network ended itself (exit 7)."""
    with socket.create_server((bind, 0)) as srv:
        port = srv.getsockname()[1]
        assert node._own_listener(port)
    assert not node._own_listener(port)


def test_a_port_held_by_another_process_is_not_the_nodes_own():
    """The address no longer matters, the owner does: a foreign listener must not count."""
    code = ("import socket; s = socket.create_server(('127.0.0.1', 0)); "
            "print(s.getsockname()[1], flush=True); input()")
    with socket.create_server(("127.0.0.1", 0)), \
            subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as other:
        assert not node._own_listener(int(other.stdout.readline()))
        other.communicate("\n", timeout=10)
