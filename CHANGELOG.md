# Unreleased
- The node no longer refuses non-loopback `listen_ip` settings. The client port has no login of its own: limit
  access with your firewall.
- A long run of short packets at a high airtime limit no longer blocks sending for good.

# 0.4.4
- Every `listen_ip` is checked (was the last one); SPI `preamble` must be 6-512 (as on the daemon); the
  location plugin drops a gpsd line over 64 KiB.

# 0.4.3
- Direct SPI: a frame with a bad CRC is logged with a running count (was dropped silently).

# 0.4.2
- loraham-rns-client: the check no longer brings the config's interfaces (the radio) up when the
  instance's address is taken but not accepting connections.

# 0.4.1
- `LoRaDaemonInterface` logs: a send after a timed-out CAD wait (TX_RESULT flag 0x04) is RF-log
  `outcome=ok-cad-timeout`; a packet whose frames were refused (busy channel) gets one node-log line.
- `LoRaDaemonInterface`: a reconnect after a missing TX result could mark the next frame unconfirmed
  or leave the interface offline.

# 0.4.0
- Upgrade: rns 1.5.5 or later is required (was 1.4.0); upgrade RNS before this package.
- `LoRaDaemonInterface`: Reticulum through the LoRaHAM daemon (1.6.0 or later); its keys, defaults and
  the pre-check `loraham-rns-check-section`: docs/daemon-interface.md. The direct-SPI interface is unchanged.
- loraham-rns-node: a daemon interface going offline (the radio not ready) is a hold, not an exit.
- `LoRaDaemonInterface` key `txqueue` (default 1): sent as `SET TXQUEUE` with the other settings;
  `0` is applied once the daemon's queue is empty (it answers `ERR BUSY` until then).
- loraham-rns-client: the check asks the instance over its RPC, with the config dir's key; a plain
  listener on the instance's address or another directory's instance is refused.
- Duty ledger: a wiped ledger (lock file older than the lock timeout) refuses at once, without the
  2 s wait for a creator; a younger lock file waits as before.
- loraham-rns-client: `--port N` / `--host` (127.0.0.1 or localhost) now state where the TCP instance
  must be; another address exits 3, another host is a usage error (2). Without them nothing changes.

# 0.3.1
- Kernel chip selects: when the SPI controller owns GPIO 8/7 (`dtparam=spi=on` alone), a radio on
  GPIO 8 or 7 uses `/dev/spidev0.0` or `/dev/spidev0.1` and claims no CS line; any other CS is refused.
- Duty ledger: a caller that finds the lock but no ledger waits (≤ the lock timeout) for the
  creator's first write instead of refusing with "has disappeared".
- Duty ledger: an exception while waiting for the lock closes the lock file's descriptor.
- Tests: the client tests use an instance name of their own; an `os.exec*` call in a test fails it.
- Known limit: loraham-rns-client accepts any listener on the instance's address as the instance
  (rns 1.5.7); `--host`/`--port` have no effect. See docs/audit/V040-CARRY.md.
- Known limit: with a wiped duty ledger each TX attempt waits about 2 s before it refuses.

# 0.3.0
- `rnode_framing = yes|no` (default `no`): the RNode firmware's one-byte air
  header on every frame, packets up to 508 bytes split over two frames and
  reassembled by sequence on receive, so a box can exchange packets with an
  RNode. `HW_MTU` follows (508 framed, 255 bare); while framing is on the
  preamble defaults to what the firmware programs for the same SF/BW/CR (18 at
  SF8/BW125) — an SX127x receiver needs at least that to hear an RNode at all.
  The RF log keeps showing the air bytes, one line per air frame.

# 0.2.1
- RF log: one lock around rollover and write — the RX and TX threads could race two
  rollovers and lose the previous segment.

# 0.2.0
- RF log: `rf_log = yes|no` + `rf_log_path` in the interface section append
  one line per packet the radio received (RSSI/SNR, before RNS sees it) or
  sent (`ok` on the radio's TX-done, `unconfirmed` when the window elapsed —
  the airtime was charged and the packet may have gone out). A packet dropped
  for duty or size writes nothing. Copy-truncate at 5 MB to `<path>.1`, same
  inode. `yes` without an absolute path refuses the interface.

# 0.1.0
- Direct-SPI LoRa interface for Reticulum.
