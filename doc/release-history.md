# Release History

## v2.2.0 (2026-12-14)

**This release closes a full review of McApp, mc-chat and the webapp: every high and medium finding
is fixed.** Writes to the API are now accepted only from the box's own LAN names, and the update
path refuses a slot that cannot start.

> Update from the Update page as usual. Schema 48 to 49 (adds a stored conversation key, filled
> once at startup), `SYSTEM_EPOCH` stays at 10, push contract v13, classifier 11.

> [!WARNING]
> **Reaching the box under a name that is not on your LAN?** Sending, settings and every other
> write now need a LAN name, a private IP or the public TLS name.
>
> - Works: `mcapp.local`, `*.fritz.box`, `*.home.arpa`, `*.lan`, `*.home`, private and loopback IPs,
>   and the `TLS_HOSTNAME` that `ssl-tunnel-setup.sh` writes.
> - Refused with 403: a Tailscale/CGNAT `100.64.x.x` address, a public IP, a `*.ts.net` name or a
>   private domain without `TLS_HOSTNAME`. Reading keeps working.
> - Fix: add the origin to `MCAPP_TRUSTED_ORIGINS` in the mcapp service environment, or use a LAN
>   name.

### Highlights

- **Cross-site writes are refused.** A web page on another site can no longer send a message,
  change a setting or start an update through your browser (DNS rebinding and cross-origin
  requests). A refusal is logged once per name and minute.
- **Push subscriptions are checked before they are stored.** Only public `https` push services are
  accepted, at most 20 subscriptions are kept, and a push error is read only up to a fixed size.
- **Scrolling back through history no longer skips or repeats messages** at the edge between the
  first load and the next page, and passes long runs of blocked messages.
- **Unread badges count faster and clear reliably**, also for `ALL`/`TIME` and for a feed message
  stamped in the future.
- **Signal history keeps its hourly averages.** The nightly prune now rolls the 5-minute buckets up
  before it deletes them. On a copy of the live database the old order lost 14,158 samples.

### Backend (MCProxy)

- **Origin guard** on every `POST`/`PUT`/`PATCH`/`DELETE`; `/events`, `/update-stream` and
  `/health` are untouched.
- **Push contract v13:** endpoint validation (https only, no IP literals or LAN names, port 443,
  at most 2048 characters), a cap of 20 subscriptions written in one transaction, and a bounded read
  of the push service's error body.
- **History paging cursor `next_before`**, a whole-timestamp page edge, and a `before` value out of
  range is ignored instead of logging a traceback.
- **Schema 49:** each message stores its conversation key; the unread recount uses it per
  conversation instead of scanning every message.
- **Input bounds:** telemetry `hours` is capped (a larger value answers 400), feed message and
  position times far in the future are refused or clamped, a numeric-string altitude is dropped.
- **Yearly telemetry is cached** and the classifier contract loads off the event loop. Classifier
  contract from mcmap (105 rules, classifier 11).
- **Node Admin:** a forged reply can no longer release the send guard; in-flight and cool-down are
  judged by the Pi's clock.
- **A message is never sent twice on air by a retry.** The BLE client no longer retries a send or a
  clock set after an HTTP error (P-04).
- **Link check:** a station on the blocklist, also under a bare call that covers every SSID, is not
  pinged, and only the target's own pong counts as its answer.
- **QRZ:** a credential change during a running lookup no longer uses the old password.
- **Update path:** a slot without a working Python environment is never activated, neither by a
  direct `mcapp.sh` run nor by the Update page's rollback; slot metadata is written atomically; the
  webapp bundle is copied only after `uv sync` succeeded.
- **Installer:** unwanted packages are purged only when nothing else would go with them; a
  root-only box keeps root SSH login with keys; apt keeps your changed config files; a missing
  tarball checksum stops the install unless `MCAPP_SKIP_CHECKSUM=1` is set.
- **`ssl-tunnel-setup.sh`** backs up `config.json`, keeps its owner and mode, and restarts mcapp so
  the new public name is accepted at once.

### Frontend (webapp)

- **Stations west of Greenwich or south of the equator** are no longer plotted mirrored, and the
  positions list shows N/S and E/W again for coordinates sent with a sign.
- **Delivery state follows the server by rank**, so a stale local tick no longer hides a `failed` or
  `held` state, and `send_failed` marks only recent messages.
- **No blind resend:** a message the server refused (4xx) is not sent again; a server error (5xx)
  is retried at most five times; 408 and 429 count as network trouble and are retried.
- **Switching between boxes** clears the old box's messages, paging and read state, cancels pending
  read-cursor updates and keeps queued messages bound to the box they were written for.
- **A refused push endpoint is shown** in the settings instead of failing silently.
- **One read-cursor update per conversation per batch**, and Node Admin judges times by the Pi's
  clock.

### Known gaps

- **Short soak:** promoted 19 minutes after `v2.1.34-dev.1` reached mcapp.local (health log §76).
- **Yearly telemetry, first open after a restart:** 7.3 s on the Pi Zero 2W (§76, 4.3 s in §75),
  off the event loop; cached 17 ms. Watched as W32.
- **Open follow-ups** (push contract v14, a cap that refuses instead of evicting, protection of
  reads against DNS rebinding) are listed in `doc/backlog.md` B31.

### Upgrade notes

- Reload the webapp once after the update (Cmd+Shift+R in a desktop browser); the service worker may
  need a second reload.
- Push subscriptions stored before this release are not re-checked; one that no longer passes the
  new rules keeps working until the push service rejects it.

## Earlier releases, in brief

One entry per release. The full notes as published are in
[`doc/archive/release-history-full.md`](https://github.com/DK5EN/McApp/blob/development/doc/archive/release-history-full.md).

### v2.1.33 (2026-12-13)

- RSSI/SNR of a relayed frame go to the last hop; position lists show only stations with a position.
- Schema 47 to 48 (moves stored signal data to the last hop), `SYSTEM_EPOCH` 10.

### v2.1.32 (2026-12-13)

- Node settings page rebuilt on one row per setting; a bare blocklist entry covers every SSID.
- No schema change (47), `SYSTEM_EPOCH` 10.

### v2.1.31 (2026-12-12)

- Node settings complete for firmware 4.41a (ten new cards); heard list timed from the node's age field.
- No schema change (47), `SYSTEM_EPOCH` 10.

### v2.1.30 (2026-12-11)

- App Link: McApp can reach the node over the LAN (firmware 4.41a+) instead of Bluetooth.
- Schema 47 (encrypted App Link password), `SYSTEM_EPOCH` 10.

### v2.1.29 (2026-12-06)

- Board names for hardware IDs 59 to 64 (incl. 62 FakeTec v4, 63 Ebyte EoRa-S3, 64 KFR-LR2012-V1).
- Release gate limits file length. No schema change (46), `SYSTEM_EPOCH` 10.

### v2.1.28 (2026-11-26)

- Direct messages to your own callsign are never hidden by the spam filter; bot replies show again.
- Schema 46 (old `category` column removed, QRZ first names re-derived); suppression corpus v5.

### v2.1.27 (2026-11-22)

- Classifier v8: nine topics plus Bot/human origin on every message; chips on the bubble, details in the popover.
- Schema 44, `SYSTEM_EPOCH` 10 (SSH hardening rewrite); one-time re-sort of stored messages after the update.
- Update runner fails closed when the installer did not deploy the target version.

### v2.1.26 (2026-11-08)

- Weather history gaps filled from meshmap; 30-day weather charts read a pre-averaged table.
- Schema 42; `SYSTEM_EPOCH` stays at 9. The box needs outbound HTTPS to `meshmap.oevsv.at`.

### v2.1.25 (2026-11-06)

- Your own firewall rules and other services' log folders survive an update. McApp backs up config
  files before overwriting them.
- `SYSTEM_EPOCH` 9, schema 40. If you run other software on the box, read "Running other software on
  the box" in `archive/operations-reference-pre-split-2026-11-10.md`.

### v2.1.24 (2026-11-06)

- Caddy gzips `/events*` and `/api/*`: on a slow link about 3 times faster to connect and 84% less data.
- `SYSTEM_EPOCH` 8, schema 40, Caddyfile version 5. A public-TLS box keeps its old Caddyfile until
  `ssl-tunnel-setup.sh` runs again.

### v2.1.23 (2026-11-06)

- Gateway Availability bars show true time and a "Gateway off" state. FastAPI replaced by `weblite`, and Caddy serves the web app pre-compressed.
- Schema 40, `SYSTEM_EPOCH` 7. A slot from before schema 40 can no longer be activated.

### v2.1.22 (2026-10-30)

- QRZ card shows queued lookups, and "Session Timeout" clears itself; no false Caddy warning for a
  site line with an IP. Schema 39, `SYSTEM_EPOCH` 6.

### v2.1.21 (2026-10-25)

- BLE page shows and writes every setting of fork firmware 4.40a.10.25 (Max Hop, MTU, net console,
  KISS, voltage, fitted LEDs); ack latency in the message details. Needs fork firmware 4.40a.10.25
  for the new controls.

### v2.1.20 (2026-10-25)

- Group labels from the ICSSW list in sidebar, picker and header, with your own overrides for
  groups and callsign names; conversation segments. Schema 38 → 39, `SYSTEM_EPOCH` 6.

### v2.1.19 (2026-10-24)

- Call blocklist over RM1 in Remote Management (fork firmware 4.40a.10.23+), guarded against
  self-block, 39-character limit, locally set lists read-only. Schema 38, `SYSTEM_EPOCH` 6.

### v2.1.18 (2026-10-20)

- Classifier on MeshMap's shared rule set: messages carry tags, you hide by tag; custom rules
  retired (backed up to `classifier_rules_retired.json`). Schema 37 → 38, `SYSTEM_EPOCH` 5 → 6
  (reboot once on an Orange Pi with a RAM log).
- Update page refuses to activate a slot whose code is older than the database schema.

### v2.1.17 (2026-10-20)

- Form controls and scrollbars follow the app theme, not the OS. Schema 37, `SYSTEM_EPOCH` 5.

### v2.1.16 (2026-10-18)

- Phone layout fixes (diagram, Settings chips, BLE command row, system cards, tab-bar clearance);
  NF0JN, NF0JN-11 and NF0JN-12 added to the blocklist. Schema 37, `SYSTEM_EPOCH` 5.

### v2.1.15 (2026-10-17)

- Node Admin `net` and `upd` live (Network and Firmware update cards, install via Update now);
  verified replies release the 10 s spacing. Schema 37, `SYSTEM_EPOCH` 5.

### v2.1.14 (2026-10-17)

- Outgoing translation in the compose box (fr, it, es, pl, needs the on-device AI); QRZ subscriber
  QTH on the map; locator in the `!wx` reply. Schema 37, `SYSTEM_EPOCH` 5.

### v2.1.13 (2026-10-16)

- On-device Browser AI (opt-in, Settings > AI): annotations, emergency chip, catch-up summary;
  Q-codes and locators link in chat. Node Admin Max TX ceiling removed. Schema 36,
  `SYSTEM_EPOCH` 5.

### v2.1.12 (2026-10-13)

- Monitor DBG view parses the node's console (packet, `[LOG] STAT`, debug and raw-frame lines)
  with warnings and alarms; a DBG session also sets the node's `setlog` flag and restores it.
  Schema 36, `SYSTEM_EPOCH` 5.

### v2.1.11 (2026-10-11)

- Node Admin remote view at parity with the firmware's RM1 command set (radio, sensors,
  position, queues, heard list, charge LED); full 4.40a status replies. Schema 36,
  `SYSTEM_EPOCH` 5.

### v2.1.10 (2026-10-11)

- Meshmap internet feed (off by default, Settings > Internet) with internet positions on the
  map; RM1 frames out of chat, decoded under Remote Management. Schema 36 (migration 36
  `internet_feed_state`), `SYSTEM_EPOCH` 5.

### v2.1.9 (2026-10-10)

- RF Monitor shows MH and CMD rows with a legend; BLE operator toggles in node settings; Node
  Admin Advanced section. Schema 35, `SYSTEM_EPOCH` 5.

### v2.1.8 (2026-10-10)

- Clear (x) buttons in the destination box and the filter field. The bin that deleted a
  conversation's messages is removed. Schema 35, `SYSTEM_EPOCH` 5.

### v2.1.7 (2026-10-10)

- The status bar's "Internet" button and the "seen on the internet" status are removed; the
  oevsv.at map feed they used was switched off upstream. Schema 35, `SYSTEM_EPOCH` 5.

### v2.1.6 (2026-10-06)

- Remote node administration over LoRa (signed `RM1` messages) in Node Admin > Remote Management;
  nodes and passwords are stored in Settings > Remote nodes. Schema 34 → 35, `SYSTEM_EPOCH` 5.
- New navigation: Node Admin holds BLE and Remote Management; the RF Monitor moved to Settings.

### v2.1.5 (2026-10-05)

- A time-zone rule on the node survives reconnects; a node with an empty rule gets the host's rule
  once (`MCAPP_NODE_TZ_POLICY=never` opts out, `MCAPP_NODE_TZ` overrides it).
- Overheard acknowledgements no longer mark your own message as delivered.

### v2.1.4 (2026-10-04)

- QRZ.com lookups are no longer limited to 50 per day on a paid subscription; free accounts keep
  every limit.

### v2.1.3 (2026-10-04)

- QRZ.com suspensions record why they were set, so a subscriber account recovers after a password
  re-entry; the settings card shows paid or free. Schema 33 → 34 (`qrz_state.suspend_reason`).

### v2.1.2 (2026-10-04)

- QRZ.com's own lookup counter only pauses lookups on free accounts; on a subscriber account it is
  not a daily count and paused every login.

### v2.1.1 (2026-10-04)

- First name and QTH next to callsigns, looked up on QRZ.com with your own account (Settings →
  QRZ.com Lookup). Schema 32 → 33 (`callsign_info`, `qrz_lookups`, `qrz_state`).

### v2.1.0 (2026-10-02)

- Matches node firmware v4.40a: the reading position holds when you scroll up (chat and RF
  Monitor), and a store node's `:sto` notice shows as "held by …" instead of a chat bubble
  (`ack_predicate_vectors.json` v3).

### v2.0.18 (2026-09-29)

- Message details show the right acknowledgements after a firmware message ID is reused, your own
  relayed message is one bubble, and retried direct messages count once on every path.

### v2.0.17 (2026-09-28)

- The Update page shows the release notes ("What's new") before you install, Web Push is sent
  without `pywebpush` (about 16 MB less memory), and the own-message ✓ tells which signal it rests
  on (`msg_www` split into `msg_echo`).

### v2.0.16 (2026-09-28)

- Direct messages that newer firmware resends up to three times count once: one row, one push,
  one bubble, one unread. Dedup contract v2.
- The ACK details list each station once.

### v2.0.15 (2026-09-26)

- New node registers `IS1` and `SN1` (build date, via state), needs firmware upstream `dev` or a
  DK5EN fork build from 2026-09-25 or later.
- The own station on the map no longer shows a relay's signal.

### v2.0.14 (2026-09-24)

- DBG button: the node's debug console inside the RF Monitor, plus colour and icons.
- Link check works without Extern-UDP pointed at McApp, given firmware that forwards the pong
  over BLE. A password-protected console needs `NODE_CONSOLE_PASSWORD` in the config.

### v2.0.13 (2026-09-23)

- RF Monitor: a live, interpreted view of every frame the node hears or sends.
- Your own messages no longer disappear behind your own spam filters.

### v2.0.12 (2026-09-21)

- A firmware message ID repeats roughly every 1000 frames a node sends; a newer broadcast could
  show the ACK of an older, unrelated message that had reused the same ID. Acknowledgements are
  now bound within a 4 h window, and a reused ID no longer swallows the new message's own ACKs.
- A peer ACK that arrives as text shows who sent it.

### v2.0.11 (2026-09-20)

- An unread `+1` that could never be cleared is fixed; a bare link is no longer hidden as an
  advert.
- `@`-mentions raise a push notification, off by default (enable it in the notification
  settings). **Push contract v11.** First start re-classifies stored messages once in the
  background.

### v2.0.10 (2026-09-19)

- Ingest stalls fixed: they were SD-card fsyncs, not slow queries.
- A bootstrap run can no longer take the box off the network (network packages held and pinned).
  **`SYSTEM_EPOCH` 5.**
- Unread badges for digit-less callsigns such as `WLNK-1` clear again (#11); the Safari update
  banner clears.

### v2.0.9 (2026-09-18)

- Hotfix (#10): over plain `http://` the webapp could not send, scan for devices or show two
  cards. Webapp only.

### v2.0.8 (2026-09-16)

- Stall tracking: every slow call between webapp and API is recorded for reproduction.
- Memory on the Pi Zero: the CMA pool shrinks from 256 to 64 MB and MemTotal rises from 415 to
  473 MB; store-and-forward DM states (held, failed) are shown.
- **Schema v32, push contract v10, `SYSTEM_EPOCH` 4. Reboot the Pi once** after this update for
  the memory settings.

### v2.0.7 (2026-09-11)

- Position beacons carry the comment and node name as separate fields.

### v2.0.6 (2026-09-11)

- The Update page activates any deployed slot instead of "rollback", and never touches the
  database (the old rollback could restore a stale copy).
- BLE position frames follow the firmware's key contract: neighbour counts, QNH, telemetry typed.

### v2.0.5 (2026-09-10)

- BLE protocol audit: messages received while BLE was down keep their real time, a second
  transport copy enriches the message instead of being dropped, no phantom notifications after a
  reconnect. **Push contract v9.**

### v2.0.4 (2026-09-06)

- Unread badges are server-side read cursors, the same on every device.
- An ingest race that stored most messages twice is closed. **Schema v30.**

### v2.0.3 (2026-09-06)

- Who acknowledged a message is shown, not just that it was (needs node firmware
  v4.35s.09.06 or later).
- UDP/443 open for HTTP/3. **Schema v29, `SYSTEM_EPOCH` 2.**

### v2.0.2 (2026-09-01)

- Gateway Availability read 0 % while the link was fine; fixed and the spurious gaps removed.
- The blocklist applies to messages already stored; relayed MHeard beacons credit the sender
  (inert since the upstream 2026-08-28 firmware revert of MH `SRC`/`GW`/`PP` — parser retained).
- The dark map needs an API key. **Schema v28.**

### v2.0.1 (2026-08-22)

- Gateway Availability: a measured record of the node's uplink to the MeshCom server.
  **Schema v25.**

### v2.0.0 (2026-08-21)

- Major release, 765 commits since v1.6.13: Link Check, Web Push, hashtag channels, admin module
  with a backend-authoritative blocklist, self-converging deployments. **Schema v17 → v24, push
  contract v7.**
- Building the webapp needs Node 26 or later; the backend stays on Python 3.11 or later.

### v1.6.13 (2026-06-20)

- Maintenance release: high-frequency UDP/ACK log lines demoted from INFO to DEBUG, dependency
  updates only. No functional changes.
