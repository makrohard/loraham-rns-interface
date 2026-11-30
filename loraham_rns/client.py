"""Launch an RNS client only when the radio owner is already up.

Reticulum makes the FIRST process the shared-instance owner. Our clients (lxmd,
NomadNet, Sideband) are pointed at the owner's config directory — which they must be,
because RNS derives the shared-instance RPC key from the identity in that directory —
and that config declares the LoRa interface. So a client started while `rns` is absent
does not fail: it becomes the owner and initialises the radio itself, taking the
hardware behind lhpc's back.

Upstream's own guard is the constructor argument `require_shared_instance`. We cannot pass
it without patching lxmd/NomadNet/Sideband (out of scope), and it does not cover every case:
when the instance's address is taken but nothing answers there, a Reticulum on this config
runs standalone and brings the config's interfaces (the radio) up. So this wrapper checks
from outside and constructs no Reticulum at all: it proves the owner's shared instance
accepts a connection and answers an RPC call with the config dir's key, then execs the client.

HONEST LIMIT: this closes the window that matters in practice (client started with no
owner running — the manual command, a client restarted outside lhpc, a stale unit), but
it is not atomic. If `rns` dies between the check and the client's own Reticulum
init, that client can still take ownership. Removing that race needs upstream support.
"""

import argparse
import os
import subprocess
import sys
import time

PROBE_S = 10                  # SIGALRM in the probe: a listener that accepts and never answers
LOOPBACK = ("127.0.0.1", "localhost")   # RNS reaches a TCP shared instance on 127.0.0.1 only
ADDRESS = "address: "         # the probe's line naming where the instance is


def instance_address(configdir, timeout=0.0):
    """Where the shared instance of `configdir` is ("AF_UNIX rns/<instance_name>" or
    "127.0.0.1:<shared_instance_port>") when it is there and answers with that directory's
    RPC key; None otherwise, after waiting up to `timeout` seconds.

    The check runs in a CHILD process and never constructs a Reticulum: one on the owner's
    config would bring the radio up when the address is taken but silent. It reads the
    config's `[reticulum]` section as RNS does (shared_instance_type, the ports,
    instance_name), connects to the instance's socket (an RPC alone is no instance a
    client can attach to) and asks the RPC for its interface stats. RNS authenticates
    that call with the key of `configdir` (a valid hex `rpc_key`, else its identity), so
    a plain listener on the instance's address, or an instance of another config dir, is
    refused; only a dict or list answer passes. SIGALRM after PROBE_S ends a probe that a
    listener keeps waiting (the subprocess timeout is the outer bound).
    """
    probe = (
        "import signal, sys\n"
        "signal.alarm(int(sys.argv[2]))\n"
        "try:\n"
        "    import socket, multiprocessing.connection as mc, RNS\n"
        "    from RNS.vendor import platformutils, umsgpack\n"
        "    from RNS.vendor.configobj import ConfigObj\n"
        "    d = sys.argv[1]\n"
        "    conf = ConfigObj(d + '/config').get('reticulum', {})\n"
        "    if str(conf.get('shared_instance_type', '')).lower() == 'tcp' or not platformutils.use_af_unix():\n"
        "        port = int(conf.get('shared_instance_port', 37428))\n"
        "        fam, inst, rpc = socket.AF_INET, ('127.0.0.1', port), ('127.0.0.1', int(conf.get('instance_control_port', 37429)))\n"
        "        where = f'127.0.0.1:{port}'\n"
        "    else:\n"
        "        name = str(conf.get('instance_name', 'default'))\n"
        "        fam, inst, rpc = socket.AF_UNIX, f'\\0rns/{name}', f'\\0rns/{name}/rpc'\n"
        "        where = f'AF_UNIX rns/{name}'\n"
        "    with socket.socket(fam) as s:\n"
        "        s.connect(inst)\n"
        "    try:\n"
        "        key = bytes.fromhex(conf['rpc_key'])\n"
        "    except (KeyError, TypeError, ValueError):\n"
        "        key = RNS.Identity.full_hash(RNS.Identity.from_file(d + '/storage/transport_identity').get_private_key())\n"
        "    with mc.Client(rpc, family='AF_INET' if fam == socket.AF_INET else 'AF_UNIX', authkey=key) as conn:\n"
        "        conn.send_bytes(umsgpack.packb({'get': 'interface_stats'}))\n"
        "        ok = isinstance(umsgpack.unpackb(conn.recv_bytes()), (dict, list))\n"
        "except Exception as exc:\n"
        "    sys.stderr.write(str(exc)[:200]); sys.exit(1)\n"
        f"print('{ADDRESS}' + where, flush=True)\n"
        "sys.exit(0 if ok else 1)\n")
    deadline = time.time() + max(timeout, 0.0)
    while True:
        try:
            done = subprocess.run([sys.executable, "-c", probe, configdir, str(PROBE_S)],
                                  capture_output=True, text=True, timeout=30, check=False)
            lines = [line for line in done.stdout.splitlines() if line.startswith(ADDRESS)]
            if done.returncode == 0 and lines:
                return lines[-1][len(ADDRESS):]
        except (OSError, subprocess.SubprocessError):
            pass
        if time.time() >= deadline:
            return None
        time.sleep(0.5)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    ap = argparse.ArgumentParser(
        prog="loraham-rns-client",
        description="Run an RNS client only if the shared instance already exists.",
        epilog="Exit 3: no shared instance for --configdir answers with its key, or it is not "
               "where --host/--port say; 2: a usage error; otherwise the command runs in this "
               "process and its status is the exit status.")
    ap.add_argument("--configdir", required=True,
                    help="the RNS config dir the client will use (the OWNER's)")
    ap.add_argument("--host",
                    help="the instance must be the TCP one on this host: 127.0.0.1 or localhost "
                         "(RNS reaches a shared instance there only)")
    ap.add_argument("--port", type=int,
                    help="the instance must be the TCP one on this port (shared_instance_type = tcp, "
                         "shared_instance_port); it is checked, not used to reach it")
    ap.add_argument("--wait", type=float, default=0.0,
                    help="seconds to wait for the instance before giving up")
    ap.add_argument("command", nargs=argparse.REMAINDER,
                    help="-- <program> [args...] to exec once the instance is present")
    args = ap.parse_args(argv)

    cmd = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not cmd:
        ap.error("no command given (use: -- <program> [args...])")

    if args.host is not None and args.host not in LOOPBACK:
        ap.error(f"--host {args.host}: RNS reaches a shared instance on 127.0.0.1 only")

    address = instance_address(args.configdir, args.wait)
    if address is None:
        sys.stderr.write(
            f"loraham-rns-client: no Reticulum shared instance for "
            f"{args.configdir} — refusing to start {os.path.basename(cmd[0])}, "
            f"because it would become the shared-instance OWNER and take the radio.\n"
            f"Start the node first:  lhpc stack start reticulum\n")
        return 3
    if args.host is not None or args.port is not None:
        wanted = f"127.0.0.1:{args.port}" if args.port is not None else "127.0.0.1 (TCP)"
        if address.startswith("AF_UNIX") or (args.port is not None and address != wanted):
            sys.stderr.write(
                f"loraham-rns-client: the instance of {args.configdir} is at {address}, not at "
                f"{wanted} — refusing to start {os.path.basename(cmd[0])}.\n")
            return 3

    os.execvp(cmd[0], cmd)     # replaces this process; never returns on success  # noqa: S606 (the operator's argv)


if __name__ == "__main__":
    sys.exit(main())
