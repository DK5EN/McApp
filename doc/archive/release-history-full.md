# Release History — full notes of earlier releases

Archived 2026-09-28 when `doc/release-history.md` was condensed: that file is published verbatim
as the GitHub release body and rendered on the webapp's Update page, so it keeps full notes for
the newest release only. These are the notes as they were published, unchanged, newest first;
each production release adds the section it condenses at the top.

## v2.2.8 (2026-12-26)

**The message field is tidy again, a new "!cmd" button opens the list of commands, and long messages sent in numbered parts appear as one.** The button for emergency codes (MECP) is now off by default. If you use it, switch it on once in Settings > General > Emergency codes (MECP).

> Update from the Update page as usual. The database schema stays at 51, `SYSTEM_EPOCH` stays at 10, push contract v14, classifier 11.

### Highlights

- **Two lines next to the message field.** The destination is on top, one row of small buttons is below, and the text field is exactly as high. Translate is now a small button that shows the chosen language.
- **"!cmd" button.** It opens the list of ! commands, such as `!wx` or `!mheard`, and leaves your typed text alone. Typing "!" as the first character still works.
- **MECP button on request.** Settings explain what the emergency codes are for and have the switch for the button. The switch applies to one browser. Received emergency messages always show as cards, whether the button is on or off.
- **Long messages in one piece.** When a station sends a text in numbered parts such as "(1/2)" and "(2/2)", they appear as one message.

### Backend (MCProxy)

- **Message counter of personal messages.** The node removes the counter before it passes a message on over Bluetooth. McApp now takes it from the second copy that arrives over the network; the web app needs it to join the parts.
- **App Link:** McApp no longer tries the password stored before v2.2.7 at a node that has no password of its own.
- Dependency update: `regex`.

### Frontend (webapp)

- **Command list:** it no longer fills in the input of the previous command. Before, `!wx D` could come back in the next command and be sent by mistake.
- **Help page:** explains the "!cmd" button and where to switch on the MECP button.
- Small dependency updates.

### Known gaps

- **Not yet checked on a real phone or in Safari.** The new layout was measured in Chromium at phone and desktop width, in light and dark.
- **Joined long messages were tested with simulated messages only.**

### Upgrade notes

- If the old layout still shows, reload the page or accept the update banner.

## v2.2.7 (2026-12-25)

**Node Admin gets builders for the position frame, telemetry and APRS-IS weather, and every App Link node has its own password.** If you use App Link, type the password of each node once in Node Admin > Devices.

> Update from the Update page as usual. The database schema goes to 51 by itself, `SYSTEM_EPOCH` stays at 10, push contract v14, classifier 11.

### Highlights

- **Build your frames (Node Admin > Frames).** Needs a node firmware that reports its settings with `--getset`; on older firmware the tab says so and changes nothing.
  - **Position:** choose the sensor values and their order, with a preview and the size of the frame.
  - **Telemetry:** up to five channels with label and unit. The formula is under "Advanced".
  - **APRS-IS weather:** the fields of the report, the server and the account.
- **Devices tab.** Lists the App Link nodes in your network with board, firmware and state, and connects to them. The connect dialog shows the same cards.
- **One password per node.** McApp never tries the password of one node on another, and after an interruption it returns only to the last node it used.
- **Node Admin shows more of what the node has stored.** Display, beeper, system and store node settings now show the value from the node instead of an empty field.

### Backend (MCProxy)

- **Saved App Link nodes** are stored with encrypted passwords and are only reachable from your own network.
- **The new settings packets of the node** are kept and shown again after a page reload.
- Dependency update: `sse-starlette` 4.0.2.

### Frontend (webapp)

- **Pins card** (Node Admin > BLE > Power & Hardware): all GPIO numbers and the board LED in one place, with a warning when two functions use the same pin.
- **Moved:** the APRS-IS settings are in the Frames tab when the node supports it. The old telemetry page is gone.
- **Power sensor units corrected.** Shunt voltage, current and power are shown in mV, mA and mW.

### Known gaps

- **Saving from the Frames tab was only tested with a simulated node.** Reading was checked on a real Heltec V3 (2026-12-25). "Saved on the node" appears only when the node reports the new value.
- **Connecting with the new per-node passwords was not tested with a real node.**
- **Free pins are not listed.** The firmware does not report them yet. The node refuses a pin its board does not have.

### Upgrade notes

- **App Link users:** the password stored so far belongs to no particular node, so the Devices tab asks for it once per node.
- If the new tabs are missing, reload the page or accept the update banner.

## v2.2.6 (2026-12-25)

**The weather page shows temperature and humidity again for stations that only send their second temperature sensor.** Nobody needs to act.

> Update from the Update page as usual. The database schema stays at 50, `SYSTEM_EPOCH` stays at 10, push contract v14, classifier 11.

### Highlights

- **Weather charts for stations with only "Temp 2".** Some nodes report their sensor on the second temperature channel, for example after `--tempswap`.
  - Before: temperature and humidity were missing in the 24 h and 7 day views.
  - Now: both are drawn, also in the 1 year view.
- **The station list shows the temperature that was reported last**, whichever of the two channels it came from.

### Backend (MCProxy)

- No changes.

### Frontend (webapp)

- **An empty temperature line is left out** of the chart.
- **The library for the AI in your browser is updated** (@litert-lm/core 0.21.0). It is only used if you switched the browser AI on.
- Small dependency updates in the build tools.

### Known gaps

- **No trial period.** This version did not run on a Raspberry Pi before the release. It was checked with the automated tests only (2026-12-25).
- **The browser AI was not tested with a real model** after the library update. If it fails, everything else in McApp keeps working.

### Upgrade notes

- Nothing to do after the update.
- If the weather page still looks the same, reload it or accept the update banner.

## v2.2.5 (2026-12-24)

**McApp shows emergency messages with MECP codes as a readable card in your language and has a form to write them.** Nobody needs to act.

> Update from the Update page as usual. The database schema stays at 50, `SYSTEM_EPOCH` stays at 10, push contract v14, classifier 11.

### Highlights

- **MECP codes become readable.** MECP is a set of short codes for emergency messages. A text such as `MECP/1/M01 2pax` appears as a card with severity, meaning, number of people and position. The original text stays one tap away.
- **21 languages.** The card follows the language of your browser. You can choose another one in Settings > General > Emergency codes (MECP). It also works without internet.
- **A form writes the message for you.** The "MECP" button is next to the message field. Choose a severity and at least one code, then check the preview.
- **MAYDAY and URGENT ask before they go out.** The question names the destination.
- **Exercises are marked.** With "This is an exercise" switched on, the card says EXERCISE at every severity.
- **Message text is pure white in dark mode** and easier to read.

### Backend (MCProxy)

- **MECP messages are never hidden** by the spam filter or by blocked texts. A blocked station stays blocked.
- **MAYDAY and URGENT always send a push notification**, whatever groups you chose. Exercises follow your choice, and direct messages between two other stations do not notify.

### Frontend (webapp)

- **Notifications show the meaning of the codes.** Severity and sender are in the title.
- **On the air MECP is plain text.** A station without MECP support sees the codes as they were sent.
- The help has a new section on MECP.
- Dependency updates: chart.js 4.6.4, vue-router 5.7.7.
- The MECP language files are from the MECP project (CC BY 4.0).

### Known gaps

- **MECP was not tested on the air.** Reading and writing were checked with automated tests only, among them the 120 official MECP test cases.
- **Notifications were tested in a desktop browser with a simulated push**, not on an iPhone or Android phone.
- **Nothing proves who sent an emergency message.** The card shows what the sender wrote.
- **Short time on the box.** The MECP version ran on one Raspberry Pi Zero 2 W for about three hours, the white message text for minutes, both without warnings (2026-12-24). The dependency updates came after that and were covered by the automated tests only.

### Upgrade notes

- Nothing to do after the update.
- If the page still looks the same, reload it or accept the update banner.

## v2.2.4 (2026-12-24)

**The RF Monitor now understands the new log format of the node firmware as well as the old one.** Nobody needs to act; if your node has a password, McApp can now use it for the debug console too.

> Update from the Update page as usual. The database schema goes from 49 to 50 by itself, `SYSTEM_EPOCH` stays at 10, push contract v13, classifier 11.

### Highlights

- **Old and new firmware side by side.** The DBG view in Settings > Monitor reads both log formats, line by line. You do not have to set anything.
- **New lines are explained.** Each one shows its event, for example `rx.pkt`, with a hover text for the event and its values. Received and sent packets are split into their parts, and raw frames can be decoded.
- **The monitor says when something is missing.** It reports lost log lines, a restarted node and lines that arrived damaged.
- **Mute single events.** The console filter mutes one kind of line at a time. Your existing mutes stay.
- **The password for the debug console is set in the browser.** It is in Node Admin > Network > Network Services, row "Console password in McApp". The Monitor links there when the node rejects the login.
- **Easier to read on a phone.** The text of a console line has its own row.

### Backend (MCProxy)

- **A crafted radio message can no longer end a debug session.**
  - Cause: hiding passwords in a log line could fail on unusual characters.
  - Now: such a line is withheld and the session goes on.
- **Passwords that contain `--` are hidden completely** in log lines and confirmation dialogs. Before, the part after `--` stayed visible.
- **One password for App Link and the debug console.** The node has only one, so McApp uses the stored one for both. `NODE_CONSOLE_PASSWORD` in the config file counts only while none is stored.
- **MeshCom 5 is included but switched off.** The functions for the coming firmware are not visible in this release.
- Dependencies: regex 2026.12.23, pygments 2.21.1.

### Frontend (webapp)

- The monitor help has a new section on the log format.
- Dependency updates, among them maplibre-gl 6.23.1, dompurify 3.5.2 and marked 18.4.4.

### Known gaps

- **Short time on the box.** The dev version with the new log format ran on one Raspberry Pi Zero 2 W for about one and a half hours, the version with the password field for about 20 minutes, both without warnings (2026-12-24, operator decision to go on). The dependency updates came after that and were covered by the automated tests only.
- **The new log format was checked with 423 lines from three nodes** (T-Deck Plus, T-Beam, RAK4631; 2026-12-24). The clock line, which a node writes once an hour, was checked with simulated lines only.
- **The console login with a password was checked against a simulated node only.**

### Upgrade notes

- Nothing to do after the update.
- If DBG reports "authentication rejected", enter the node's password in Node Admin as described above.

## v2.2.3 (2026-12-19)

**Installing McApp no longer asks questions in the terminal; you set up your station in the browser.** Existing installations keep their settings and need no action.

> Update from the Update page as usual. Schema stays at 49, `SYSTEM_EPOCH` stays at 10, push contract v13, classifier 11.

### Highlights

- **Setup in the browser.** A new McApp opens a setup page by itself.
  - Connect your node by Bluetooth or App Link, and McApp takes the callsign from it.
  - With a network (UDP) node only, type your callsign.
  - Position, city and info text are optional.
- **Station settings without a text file.** Callsign, position, city and info text are now under Settings > General > Station. What a connected node reports itself is shown there and wins.
- **The installer checks your system first.** It refuses a 32-bit system, Debian 11 or older and a card with less than 2 GB free before it changes anything, and names the next step. This applies to a first installation only.
- **Hidden messages are no longer a mystery.** A bar shows how many messages your filters hide, with Show all and Hide again.
- **Reply, quote, send again.** Reply now works in direct messages too, a reply can quote the message, and your own message can be sent again.
- **The map works without map images.** Stations, distance and direction stay visible when the device is offline.
- **Help has a getting-started section** and a search.

### Backend (MCProxy)

- McApp runs without a callsign. It then receives normally and refuses to send, with a visible reason.
- New `GET` and `PUT /api/station`. Changes are stored in `/var/lib/mcapp/runtime.json`, which wins over `/etc/mcapp/config.json`.
- `--reconfigure` no longer asks anything; it points to the browser.
- DL0XYZ is on the global blocklist (fake callsign).
- Dependencies: starlette 1.11.2, regex 2026.12.19.

### Frontend (webapp)

- "All Messages" no longer shows a loading spinner again and again while the list is empty.
  - Cause: the app asked for a history page that no server offers.
  - Now: it does not ask.
- The Station card replaces the Callsign field in Settings.
- Dependency updates.

### Known gaps

- **Short time on the box.** The dev version of this release ran on one Raspberry Pi Zero 2 W for 31 minutes without warnings (2026-12-19, operator decision to go on). The dependency updates came after that and were covered by the automated tests only.
- **First installation on a real Raspberry Pi not tested.** It was tested on a virtual Debian 13 machine, including the setup page and a reboot.
- **First setup with a real node not tested.** An already installed box does take callsign and GPS position from its node over Bluetooth.

### Upgrade notes

- Nothing to do after the update. Your callsign, position and node address stay as they are.

## v2.2.2 (2026-12-18)

**McApp works behind a reverse proxy again.** Since v2.2.0, a McApp opened through a reverse proxy with
a public name showed messages but refused to send them: "Send failed: the server refused the message".

> Update from the Update page as usual. Schema stays at 49, `SYSTEM_EPOCH` stays at 10, push contract
> v13, classifier 11.

### Highlights

- **Sending and all other changes work through a reverse proxy**, whether the proxy keeps or rewrites
  the `Host` header. No setting is needed.
  - Cause: v2.2.0 introduced a check that accepted changes only from LAN addresses and from the name
    set up by McApp's own TLS setup. The name of your own proxy was neither.
  - Now: the check is removed.

### Security: please read if McApp is reachable from the internet

- **McApp has no login.** Anyone who can open your McApp address can send under your callsign and
  change settings. Put a login on the reverse proxy or use a VPN.
- **The removed check also protected against foreign web pages.** A page open in your browser can now
  start an update, a rollback or the node console on a McApp that browser can reach. This is a known
  and accepted risk (ADR-0024).

### Backend (MCProxy)

- Origin check on API writes removed. The cross-origin rules for reading (CORS) are unchanged.
- `MCAPP_TRUSTED_ORIGINS` is no longer needed behind a proxy. If you set it as a workaround, you can
  remove it.
- Dependencies: uvicorn 0.58.0, sse-starlette 4.0.1, http-ece 1.2.3.

### Frontend (webapp)

- Dependency updates only.

### Known gaps

- **Node Admin, App Link settings and the internet feed stay LAN-only.** They have their own checks and
  do not work properly through a public proxy name.
- **No soak on the box.** This release was promoted without a dev pre-release (operator decision
  2026-12-18). The proxy cases are covered by automated tests, not by a check with a real proxy.

### Upgrade notes

- Nothing to do after the update. Messages that failed to send can be sent with Retry.

## v2.2.1 (2026-12-15)

**McApp no longer gives up on its node after a network outage.** Until now a lost link to the node
was retried four times in about 95 seconds and then abandoned for good, so a WiFi outage of three
minutes left the box without its node until someone reconnected by hand.

> Update from the Update page as usual. Schema stays at 49, `SYSTEM_EPOCH` stays at 10, push contract
> v13, classifier 11. Nothing to do after the update.

### Highlights

- **The node reconnect keeps trying until it succeeds** (INC-148).
  - Cause: after its four fast attempts (5, 10, 20 and 60 s) the reconnect stopped for good. On
    2026-12-15 the weekly access point reboot took mcapp's WiFi away for 2 min 41 s; the App Link
    reconnect gave up 40 s before WiFi returned and the box stayed disconnected for over three hours.
  - Now: after the fast attempts McApp keeps trying every 60, 120 and 240 s, then every 5 minutes,
    until the node answers, you press Disconnect or Cancel, or the node refuses the login.
  - Applies to BLE and App Link, and to the connect after a restart of the box.
- **A down network on the box no longer uses up attempts.** While the box itself has no network, it
  checks every 10 s without counting and reconnects within seconds of WiFi coming back.
- **The connect dialog says what is happening:** "attempt 7, next try in 240s" or "Waiting for
  network" instead of a final failure.

### Backend (MCProxy)

- **Retry schedule** in `ble_service/src/reconnect_policy.py`: fast 5/10/20/60 s, then 60/120/240 s
  and 300 s repeating. A wrong App Link password or a takeover by another client still stops the
  retries at once, as before.
- **Your own actions win over the retries.** Connect and the switch from App Link to BLE in the
  connect dialog cancel a running retry instead of answering "busy". A scan on the same transport
  still asks you to cancel the reconnect first.
- **A connect that loses the link again during setup counts as a failed attempt.** Before, it could
  end the retries while the link was already down.
- **Status events carry a `phase`** (`fast`, `slow`, `network_wait`); `max_attempts` 0 means the
  retries have no end. The fast phase is unchanged on the wire.
- **Quieter logs:** one WARNING per outage (`fast attempts used up`), one line per slow attempt, and
  network checks at DEBUG. mcapp relays the network-wait status at most once a minute.
- **Dependencies:** sse-starlette 4.0.0 (event stream format checked unchanged), uvicorn 0.57.0.

### Frontend (webapp)

- **The connect dialog shows the slow and network-wait phases** with the next retry time. The
  reconnecting state no longer falls back to "Disconnected" during a 5-minute wait.
- Dependency updates.

### Known gaps

- **No soak on the box.** This release was promoted without a dev pre-release on mcapp.local
  (operator decision 2026-12-15). The fix ran against a simulated App Link node on a development
  machine: it reconnected 75 s after the node came back and made no attempt after a Disconnect. The
  first real check is the next access point reboot (health log §78, W35).
- **Not tested on real hardware:** the network-wait phase. A real "network unreachable" error was
  only produced in unit tests.

### Upgrade notes

- Reload the webapp once after the update (Cmd+Shift+R in a desktop browser) to get the new
  connect dialog texts; the service worker may need a second reload.
- If your box was switched from App Link to BLE as a workaround for this bug, you can switch back.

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

## v2.1.33 (2026-12-13)

**Signal strength now belongs to the station you actually heard.** When a message reaches your node
over a relay, its RSSI and SNR describe the last relay's transmission, not the far-away sender.
McApp now records it that way, and the position lists no longer fill up with stations that have no
position.

> Update from the Update page as usual. Schema 47 to 48 (cleans up stored signal data, see below),
> `SYSTEM_EPOCH` stays at 10.

### Highlights

- **RSSI/SNR of a relayed frame go to the last hop.** A chat message from a distant station that
  came in over a relay no longer shows up as that station with the relay's signal.
- **Position lists show only stations with a position.** The chat sidebar and the Positions page no
  longer list stations at 0 / 0 that were only known from a relayed chat message.
- **The message details say where the signal came from:** `Signal (via <last hop>)` when the frame
  was relayed.

### Backend (MCProxy)

- **Signal attribution follows the last hop** for the signal log and the station signal columns, as
  the signal buckets already did. A relayed chat message no longer creates a station row for its
  originator; an existing row keeps its last-seen time and hardware. A relayed position still puts
  its coordinates on the originator.
- **Schema 48 repairs stored data:** signal readings that were filed under the originator move to
  the last hop, foreign signal values are cleared from station rows, and station rows left with no
  data at all are removed.

### Frontend (webapp)

- **Live relayed frames are attributed the same way** as on the server, so the map and lists agree
  before and after a reload.
- **Chat and Positions lists require a position fix**; the message popover names the relay.

### Known gaps

- **Short soak:** promoted about 20 minutes after the dev build reached mcapp.local (operator
  decision, 2026-12-13).

### Upgrade notes

- Reload the webapp once after the update (Cmd+Shift+R in a desktop browser); the service worker may
  need a second reload.

## v2.1.32 (2026-12-13)

**The node settings page is rebuilt on one pattern: every setting is one row, changed in place, and
nothing takes effect before you confirm it.** Plus a blocklist entry that covers every SSID of a
call, and a custom command box that shows what the node answers.

> Update from the Update page as usual. No schema change (stays 47), `SYSTEM_EPOCH` stays at 10, no
> re-sort of stored messages.

### Highlights

- **One row per setting, no "Set" buttons.** Each value is edited where it is shown and sent on
  Enter or when you leave the field. Settings that can cut the link (radio, WiFi, gateway server,
  PIN, time zone, remote management) ask first; Cancel sends nothing and restores the value.
- **Fewer, clearer cards.** Radio is one card (frequency, bandwidth, SF and CR only editable with
  country MAN), the Bluetooth PIN sits in Identity, WiFi and network credentials are one card,
  on/off tiles live in the card they belong to, and one-off actions sit in one row at the bottom.
- **Dropdowns where the firmware has a fixed set:** beacon interval (15 to 60 min, showing the node's
  current value), gateway server (OE, DL, IT, HC, HB, SP, TT) and battery display (volts or percent).
- **A bare blocklist entry blocks every SSID**: `DK5EN` now also blocks `DK5EN-98` and `DK5EN-14`.
- **Custom Command shows the node's answer** under the box: text replies and the register data that
  arrive within 10 s of the command.

### Backend (MCProxy)

- **Blocklist: a bare-call entry matches every SSID of that call**, for messages, push notifications,
  positions and ctcping (push contract v12). NF0JN-13 is on the curated list (unlicensed callsign).
- **Bluetooth scan works again after an App Link disconnect** (the scan used the App Link backend
  and failed).
- Dependencies refreshed (sse-starlette 3.7.3).

### Frontend (webapp)

- **Node Admin Bluetooth page on one row pattern** (see Highlights). Settings the node does not
  report back show the last value sent, and only once the command was actually transmitted.
  Without a connected node every row is read-only.
- **Tiles sorted by name** in each card; "BME(P)280" is now "BME280". Relay noise and the MSS line
  are gone; Track, GW No Pos and "GPS based Symbol switch" sit in the GPS card.
- **Custom Command** turns a leading en dash or single dash into `--` (macOS replaces a typed `--`),
  so the node no longer answers "wrong command".
- **App Link panel** shows the connected node's IPv4 address and `*****` when a password is stored.
- Dependencies refreshed.

### Known gaps

- **Short soak:** promoted about 15 minutes after the last dev build reached mcapp.local (operator
  decision, 2026-12-13).
- **Not sent to a node by the release tests:** the reworked controls were checked against a mocked
  node and on the live page without transmitting.
- **The node's full text output** (`--info` as on the serial console) is not available over
  Bluetooth; it appears only in the DBG console on the Monitor page.
- **Open:** the Boost tile is offered on boards that ignore the command.

### Upgrade notes

- Reload the webapp once after the update (Cmd+Shift+R in a desktop browser); the service worker may
  need a second reload.

## v2.1.31 (2026-12-12)

**McApp now understands everything MeshCom firmware 4.41a reports, and the node settings page can
configure it.** Ten new setting cards, a correct heard list on 4.41a, clear feedback when the node's
send queue is full, and node passwords that never appear in clear.

> Update from the Update page as usual. No schema change (stays 47), `SYSTEM_EPOCH` stays at 10, no
> re-sort of stored messages.

### Highlights

- **Node settings complete for firmware 4.41a.** Ten new cards: App Link with the node password, network
  credentials, battery and power, beeper, advanced radio, wind/UV/INA226 sensors, remote management,
  firmware update, APRS-IS weather and store node. Existing cards gained the new 4.41a values.
- **The node clock is set after every connect.**
  - Cause: only an old command path set the time, so connects from the dialog, auto-connect and
    reconnects left the node clock unsynced (backlog B29).
  - Now: one clock sync runs after every successful connect, over Bluetooth and App Link.
- **"Not sent" from the node turns the message red.** When the node's send queue is full it reports
  `NOT SENT`; McApp marks the matching message as failed instead of showing it as a chat line.
- **Node passwords are never shown in clear.** The Bluetooth PIN and the web password appear as "set"
  or "not set" only, and are masked in logs, the RF monitor and the debug console.
- **Current dependencies** in the backend and the webapp.

### Backend (MCProxy)

- **Heard list for firmware 4.41a.** The time a station was heard comes from the node's age field,
  never from the node's local clock. A gateway flag now marks the station on every frame.
  - A heard list the node replays on connect never overwrites newer signal data.
  - Older firmware without the age field is stamped with the arrival time.
- **Queue notices (QRS, QRT, QTA, QRV) from the node are absorbed**, not shown as chat. A human writing
  "QRT, 73" stays a normal message, because only the node's own exact text is matched.
- **The register sweep after a connect also asks for the App Link state**, so the App Link card fills
  after auto-connect and reconnect too (found on the bench with v2.1.31-dev.1).
- **One register table** shared by McApp and the Bluetooth service decides which command answers with
  which register.
- Dependencies refreshed (flatbuffers 26.12).

### Frontend (webapp)

- **Node settings in six collapsible sections**, with refusal reasons when a value is out of range for
  the board. Each board shows only the cards it supports; a section with none says so.
- **Dangerous commands need a confirmation**, also when typed into the custom command box. Commands
  that transmit or expose settings ask first.
- **Changing the node password updates the stored App Link password** right after the node accepts it.
- **Settings clear on disconnect** and when switching node or transport, so no stale values remain.
- Dependencies refreshed.

### Known gaps

- **Short soak:** promoted about an hour after the dev build reached mcapp.local, not after
  hours (operator decision, 2026-12-12). The read-only bench on DK5EN-98 (Heltec V3, 4.41a, App Link) passed.
- **Not on the bench:** none of the new setting cards sent a change to a node; the bench was
  read-only.
- **Open:** the APRS weather call cannot be cleared from the GUI yet. Wire-log files and stall
  records written before this release may still hold a node secret (backlog B30).
- **Firmware, not McApp:** the node refuses `--txfreq 869.525` at 250 kHz although the band allows
  it. Reported to the firmware side.

### Upgrade notes

- Reload the webapp once after the update (Cmd+Shift+R in a desktop browser).
- The new setting cards need firmware 4.41a; older firmware shows the cards it supports.

## v2.1.30 (2026-12-11)

**McApp can now reach the node over the LAN instead of Bluetooth.** Firmware from 4.41a offers App
Link, a WebSocket on the node's WiFi; pick it in the connect dialog and McApp works exactly as over
BLE. Nothing changes for boxes that keep using Bluetooth.

> Update from the Update page as usual. Schema 46 → 47 (one new table for the App Link password),
> `SYSTEM_EPOCH` stays at 10, no re-sort of stored messages.

### Highlights

- **App Link as a second node connection.** The connect dialog has a Bluetooth and an App Link tab.
  App Link lists the nodes it finds on the LAN, takes the node's App Link password once and then
  connects, reconnects and survives a node reboot like BLE.
  - Needs MeshCom firmware 4.41a or later with App Link switched on and a password set on the node.
  - Bench on mcapp.local with DK5EN-98 (Heltec V3, 4.41a, 2026-12-11): connect, node settings, chat
    in and out, reconnect after a node reboot (back in 20 s).
- **Current dependencies** in the backend and the webapp.

### Backend (MCProxy)

- **App Link transport in the BLE service.** Messages, positions and node settings arrive in the same
  form as over BLE, so chat, maps, Node Admin and the RF monitor work unchanged.
- **Wrong password, lockout and takeover are stops, not retry loops.** A wrong password is never
  retried, because the node locks a repeating address out. When a phone takes the node over, McApp
  stops and says so instead of fighting back.
- **The password is stored encrypted** on the box (same scheme as the QRZ password) and never shown
  or logged.
- **LAN only.** McApp connects only to private or link-local IPv4 addresses on port 8002, and the App
  Link routes refuse requests from outside the LAN.
- **Meshmap identity** over App Link uses the node's last known Bluetooth address for the same
  callsign.
- Dependencies refreshed (uvicorn 0.56, uvloop 0.24, regex); new: `websockets`.

### Frontend (webapp)

- **App Link tab in the connect dialog**: node search, password, connect and disconnect. Nodes whose
  App Link is off or has no password are marked and cannot be picked.
- **Connection chip and dialog show the transport** and plain-language stop reasons (wrong password,
  taken over, node busy, locked out).
- Dependencies refreshed (Vite 8.4.2, MapLibre GL 6.22, Vue Router 5.7).

### Known gaps

- **RAK4631 with an Ethernet module:** App Link switches the node's Extern-UDP off, so no RSSI/SNR on
  positions and no UDP fallback. The dialog warns before connecting.
- **Not on the bench:** a phone taking the node over while McApp is connected.
- **Accepted behaviour:** a McApp box on Bluetooth takes the node back from a phone on App Link. After
  McApp reconnects, messages the node received in between are not replayed.
- **Open, not new in this release:** McApp does not set the node clock after a connect on either
  transport (backlog B29).

### Upgrade notes

- Reload the webapp once after the update (Cmd+Shift+R in a desktop browser).
- To use App Link: update the node to 4.41a or later, switch App Link on and set its password on the
  node, then pick the node in the App Link tab.

## v2.1.29 (2026-12-06)

**Board names for the newest MeshCom hardware.** Nodes with hardware IDs 59 to 64 showed only their
number in the station lists, the map popups, the chat and the RF monitor. They now show the board
name, including the three IDs the MeshCom firmware assigned on 2026-12-06.

> Update from the Update page as usual. No schema change (stays 46), `SYSTEM_EPOCH` stays at 10, no
> re-sort of stored messages.

### Highlights

- **New hardware names.** 59 ESP32 LoRaPRS E22, 60 ESP32 LoRaPRS RA01, 61 T-Watch S3 (all three were
  already on the air), and the newly assigned 62 FakeTec v4, 63 Ebyte EoRa-S3 and 64 KFR-LR2012-V1.
- **Current dependencies** in the backend and the webapp.

### Backend (MCProxy)

- Dependencies refreshed (cryptography 51, uvicorn 0.55, idna, regex).
- The release gate now also limits file length (warn above 400 lines, fail above 600) and syncs every
  workspace package, so a fresh checkout can run it.

### Frontend (webapp)

- The hardware name table moved into its own module and gained IDs 59 to 64.
- Dependencies refreshed (Vue 3.5.47, MapLibre GL 6.21, Vite 8.4.1, the on-device AI runtime
  `@litert-lm/core` 0.20).

### Upgrade notes

- Reload the webapp once after the update (Cmd+Shift+R in a desktop browser).

## v2.1.28 (2026-11-26)

**Bot answers to your commands show up again.** In v2.1.27, replies to `!time`, `!help`, `!mheard`,
`!pos`, `!dice` and similar commands could be hidden even though they arrived: the new classifier
labels them as automated (Bot) with a low info score, and the spam filter hid them when "Hide
auto-detected beacons" or a minimum info score was set. A direct message to your own callsign is now
never hidden by the spam filter.

> Update from the Update page as usual. Schema goes from 44 to 46, `SYSTEM_EPOCH` stays at 10. After
> the update McApp re-sorts every stored message once (about 4 minutes on a Pi Zero 2W), while the app
> stays usable.

### Highlights

- **Direct messages to you are always shown.** The spam filter (topics, Bot, minimum info score) no
  longer applies to messages addressed to your callsign, whatever the SSID. Your blocked-texts list
  still applies. Unread badges count the same way, so no badge gets stuck.
- **Clearer filter wording.** The toggle is now called "Hide machine-generated messages": it hides
  everything classified as automated (beacons, bot replies, telemetry), the same as hiding the Bot
  chip. The minimum-score preview no longer counts direct messages to you.
- **First names from QRZ.com without titles.** "Dr. Ralph" or "Ing. Wolfgang" now show as Ralph and
  Wolfgang.

### Backend (MCProxy)

- The server's unread count applies the new rule, through the shared suppression test corpus (v5,
  from mc-chat).
- Schema 45 re-derives stored QRZ first names; schema 46 removes the old `category` column. Messages
  now carry only topics and origin; the classifier's compatibility layer for older settings is gone.
- ICSSW group labels refreshed (Portugal, Corrèze).
- Dependencies refreshed (httpx 0.29, sse-starlette 3.7.1, regex).

### Frontend (webapp)

- The spam filter takes your callsign into account in the chat, the sidebar and the unread badges.
- New label and description for the machine-generated toggle in Settings > Filters.
- Topics and origin come straight from the server; the old category fallback is gone.
- Dependencies refreshed.

### Upgrade notes

- Allow about 4 minutes after the update for the one-time re-sort of stored messages.
- Reload the webapp once after the update (Cmd+Shift+R in a desktop browser).
- A hidden topic saved under a name from before v2.1.27 (qso, time, node, software) no longer hides
  anything. If something you had hidden shows again, hide it in Settings > Filters.

## v2.1.27 (2026-11-22)

**Every message now says what it is about and whether a person or a bot sent it, and the chat
shows only the chips that help you read it.** The classifier from meshmap (mcmap 7c46e61) sorts
messages into nine topics and tells human-typed messages from automated ones. Background details
such as timing and writing style stay in the message details.

> Update from the Update page as usual. Schema goes from 42 to 44, `SYSTEM_EPOCH` goes from 9 to 10.
> After the update McApp re-sorts every stored message once: about 4 minutes on a Pi Zero 2W for
> 11,000 messages, while the app stays usable.

### Highlights

- **Topics and origin on every message.** Greeting, Weather, QSL, Test, Question, Bulletin,
  POTA/SOTA, Alert and URL, plus Bot for automated messages. Each topic chip has its own colour in
  light and dark mode, with text contrast of at least 6.4:1 (BITV/WCAG AA asks for 4.5:1).
- **A calmer chat bubble.** It shows the topic chips, Bot and echo. Whether a person typed it,
  its timing (one-shot, scheduled, burst, jittered) and its writing style (prose, measurement,
  ...) are in the details you open by tapping the bubble.
- **Filters match what you see.** Settings > Filters shows each option with the same chip as the
  chat. "Machine" is now "Bot". The option "Messages typed by a person" is gone; if you had it
  ticked, it is cleared, so those messages show again.
- **Nothing is hidden by default.** A new install shows every message until you hide a topic.
- **A failed update can no longer look successful.** If the update could not install the
  release you picked, the Update page reports a failure instead of "success" on the old version.
- **Stronger SSH settings** with post-quantum key exchange, applied to existing boxes on update.

### Backend (MCProxy)

- Schema 43 stores each message's timing and echo, schema 44 its origin (human or bot) and the
  rule that decided it. Both are computed when a message arrives, and once at startup for older
  messages.
- Classifier and contracts follow mc-chat (taxonomy v8, 102 rules). Saved hides of the retired
  bot, node, software and time tags now mean Bot.
- The update runner fails closed when the installer did not deploy the target version, and the
  health check warns when the served webapp is not the version that was deployed.
- `SYSTEM_EPOCH` 10 rewrites the SSH hardening drop-in: post-quantum key exchange, ed25519 host
  keys, RSA keys of at least 3072 bits. A backup is kept, and the old file comes back if `sshd -t`
  rejects the new one.
- Dependencies refreshed (pydantic 2.14.4, certifi, regex, ruff 0.17.6).

### Frontend (webapp)

- Topic, Bot and echo chips on the bubble; timing, format and origin in the detail popover.
- Chip colours for QSL, Question, Bulletin and POTA/SOTA; a darker neutral grey for Test, URL and
  Bot in light mode.
- Charts load only when a chart is opened, so the first page load is smaller.
- Drag-and-drop sorting uses VueUse instead of the unmaintained vuedraggable.
- npm 12, dependencies refreshed.

### Upgrade notes

- Allow about 4 minutes after the update for the one-time re-sort of stored messages. Badges and
  filters are correct once it finishes.
- Reload the webapp once after the update (Cmd+Shift+R in a desktop browser) if the chips still
  look the old way.

## v2.1.26 (2026-11-08)

**Weather history fills its gaps from meshmap, and the 30-day weather charts load faster.** Where McApp
has no weather samples for a station, it fetches them from meshmap. The 30-day charts read a
pre-averaged table, and the chart shows a break where no sample exists instead of drawing a line across it.

> Update from the Update page as usual. Schema goes to 42, `SYSTEM_EPOCH` stays at 9. The box now
> fetches weather history from `meshmap.oevsv.at`, so it needs outbound HTTPS.

### Highlights

- **Gaps in weather history are filled.** McApp asks meshmap for the samples it missed, for the
  stations shown in the weather picker. Stations without a weather sensor are skipped.
- **30-day weather charts load faster.** The server returns two-hour means in a compact columnar
  form, and the medians are computed in SQLite. A cache serves the last result while it refreshes.
- **Honest gaps.** Central samples are hollow points, and a line breaks where no sample exists.
- **The 30-day sidebar shows the real last sample** instead of a value from the bucket grid.
- **Text fields render at 16 px on touch devices**, so iOS no longer zooms in when you tap one.
- **Easier to read.** Control borders, placeholders and faded text are adjusted toward BITV/WCAG
  legibility, and the font scale is adjusted.

### Backend (MCProxy)

- Schema 41 adds the storage layer for the gap fill, and a fetch job plus a status route. Schema 42
  adds expression indexes on the telemetry buckets and builds the JSON arrays in SQLite.
- The telemetry read path runs off the event loop, so a long chart query no longer stalls live
  messages.
- Dependencies refreshed: bleak 3.1.0, sse-starlette 3.7.0, types-regex.

### Frontend (webapp)

- Weather charts read the columnar response and compute their statistics per bucket.
- Hollow points, breaks at real gaps, and the sidebar's last-sample fix are in the same chart code.
- Accessibility and touch fixes listed above. Transitive dependencies refreshed in `package-lock.json`.

### Upgrade notes

- **Schema 41 and 42 run on first start.** The telemetry index build was not timed on a Pi; on a large
  database it can take a while.
- **Gap fill needs outbound HTTPS to `meshmap.oevsv.at`.** Without it the fill logs warnings and the
  rest of McApp runs as before.
- **Soak:** `v2.1.26-dev.5` ran on mcapp.local from 10:39 CET to the release, through the 04:00
  nightly prune and the overnight meshmap fetches. All 1,379 fetches returned 200, and no gap-fill
  errors were logged.

## v2.1.25 (2026-11-06)

**A McApp update no longer breaks other software on the box.** Your own firewall rules, the log folders
of other services and your own Caddy sites now survive an update. Before McApp overwrites a config file,
it keeps a backup.

> Update from the Update page as usual. `SYSTEM_EPOCH` goes to 9, schema stays at 40. If you run other
> software next to McApp, read "Running other software on the box" in `operations-reference-pre-split-2026-11-10.md`.

### Highlights

- **Your firewall rules stay.** A firewall file with real rules and no McApp marker counts as yours. It
  stays byte-identical, and McApp applies nothing to it.
  - Cause: a saved `nft list ruleset` dump lost McApp's marker, so the next bootstrap run replaced the
    file and a port opened by hand was closed again.
- **A place for your own rules.** On Trixie, put a rule into `/etc/mcapp/nftables.d/custom.nft`, for
  example `tcp dport 8080 accept`. Updates never touch that folder.
- **A faulty custom file cannot leave the box open.** A reload refuses it and the running firewall stays.
  At boot the box retries without your rules, so McApp's own rules stay active, and logs that it did.
- **Docker and fail2ban keep their firewall tables.** McApp edits its own table and reloads, and never
  flushes the whole ruleset.
- **Other services' log folders survive a reboot.** `/var/log` is on tmpfs, so a service whose folder
  vanished, such as nginx, could fail after a reboot. McApp now recreates those folders at boot.
- **A warning instead of a silent block.** Every update and health check lists listening ports the
  firewall blocks and any port or config conflict. It only warns and never fails the update.
- **Config backups.** McApp copies a config file to `/var/lib/mcapp/config-backups` before it overwrites
  it. Copies are readable by root only, because `config.json` and `caddy.env` hold secrets.
- **Updates do less.** A converge now runs only the steps that changed since the box's installed epoch,
  and no longer runs a system-wide `apt upgrade`.

### Backend (MCProxy)

- `bootstrap/lib/converge.sh`: a table of steps, each with the epoch it last changed in. `ensure_web_frontend`
  always runs. A full `mcapp.sh` run still runs everything.
- Firewall on Bookworm: flushes only on a real first install. Otherwise it adds missing rules with
  `iptables -C || -A`.
- SSH ports other than 22 stay open on the paths that write the whole firewall file, taken from `sshd -T`
  and `SSH_CONNECTION`.
- Caddy imports `/etc/caddy/conf.d/*.caddy`, so your own sites have a home that updates do not rewrite.
  A public-TLS box gets this only when `ssl-tunnel-setup.sh` runs again.
- Python locks refreshed: click 8.5.1, regex 2026.11.7.

### Frontend (webapp)

- No code changes. Transitive dependencies refreshed in `package-lock.json`, mainly Rollup 4.68.0.

### Upgrade notes

- No action needed on a box with only McApp on it.
- **Your firewall file may be left alone on purpose.** If it holds real rules and no McApp marker, it is
  not updated. McApp's newer rules then do not reach it, and the update tells you.
- **Soak before this release was minutes, by operator decision.** `v2.1.25-dev.1` ran from 22:59,
  including one reboot, and `v2.1.25-dev.2` from 23:19, with Chrome on a Mac.
- **Tested in VMs only:** the 8 to 9 converge that this update runs on an existing box, a custom rule
  surviving it, a faulty custom file at boot, and the Bookworm path. These ran in OrbStack VMs with Debian
  Trixie and Bookworm, not on a real Pi. The test box, a Pi Zero 2W, took the full bootstrap run instead.
- **Not tested at all:** Docker or fail2ban on a real box, and the Orange Pi.

## v2.1.24 (2026-11-06)

**On a slow connection, McApp now connects about 3 times faster and uses 84% less data.** Caddy gzips
the live event stream and the large API responses. On a fast LAN you will barely notice a change.

> Update from the Update page as usual. `SYSTEM_EPOCH` goes to 8, schema stays at 40. A box with public
> TLS keeps its old Caddyfile until `ssl-tunnel-setup.sh` is run again, and works as before.

### Highlights

- **Faster connect on a weak link.** Time until the message history has arrived, measured on the Pi
  Zero 2W with `mcapp.local`'s real data, plain against gzip, median of 5 to 7 runs:
  - 1 Mbit/s: 6.5 s to 2.2 s.
  - 10 Mbit/s: 2.1 s to 1.6 s.
  - LAN: 1.6 s in both cases, because that time is spent on the server, not on the network.
- **Less data on every reconnect.** The burst of data a client gets when it connects shrinks from 631 KB
  to 103 KB. A phone waking from sleep pays this each time.
- **Live messages arrive as fast as before.** Over 200 s, 89 of 89 real events arrived 2.9 ms after a
  direct connection, against 1.8 ms without gzip.
- **No extra memory cost measured.** Caddy peaked at 28 MB with 8 connected clients, with and without
  gzip.

### Backend (MCProxy)

- `encode { gzip 1 }` on `/events*` and `/api/*`, in all four Caddyfile templates. Caddyfile version 5.
- Gzip level 1, because a trial on the Pi showed zstd holding 7 MB more with 3 clients, and level 5
  costing about 50% more CPU for a smaller gain.
- Responses under 512 bytes stay plain, and static files keep their pre-built Brotli and gzip files.
- `/events` compresses only on Caddy 2.11.5 or newer, and stays plain and working on an older one.
- New `scripts/measure_front_door.py` for wire bytes and timing. Full numbers:
  `2026-11-06_1400-runtime-compression-measurements.md`.

### Frontend (webapp)

- No code changes. Transitive dependencies refreshed in `package-lock.json`. Python locks were already
  current.

### Upgrade notes

- No action needed. The update restarts Caddy once to load the new configuration.
- Soak before this release was 67 minutes, on a dev build, with Chrome on a Mac.
- Not tested: iPhone Safari over HTTP/3 with gzip, and a real slow link. The slow links above were
  simulated with a throttling relay.

## v2.1.23 (2026-11-06)

**The Gateway Availability card now shows the truth for a month and a year, and knows when a node's
gateway is switched off.** McApp also loads less into memory: FastAPI is gone, and Caddy serves the web
app pre-compressed. Schema goes to 40, `SYSTEM_EPOCH` to 7.

> Update from the Update page as usual. After this update, a slot from before schema 40 cannot be
> activated: the slot guard refuses it.

### Highlights

- **Last Year is no longer all yellow.** The bar now shows true time.
  - Cause: every outage was drawn at least 2 px wide, taken from the green. 131 short gaps erased
    all green. The percentages were right all along.
  - Now: month and year bars are made of 6 h and 1 day blocks. Green means 99% or more, amber 80% or
    more, red below that.
  - A single lost beacon still costs about 20 minutes, so it turns its day amber. That is intended.
- **Gateway off is no longer an outage.** Time with the node's gateway off counts against Coverage,
  not against Uptime, and the card shows a "Gateway off" badge.
  - Older periods cannot be reclassified, because the gateway state was never recorded.
  - A UDP-only box has no gateway state to read and measures as before.
  - Not yet tried on a node with its gateway off.
- **Less memory on the Pi.** Measured in a fresh process on the Pi Zero 2W, old against new:
  - `mcapp` import 60.2 to 54.7 MB, BLE service import 45.0 to 38.0 MB.
  - numpy and TimezoneFinder, 19.5 MB together, now load only during a timezone lookup.
  - The saving in a long-running `mcapp` has not been measured at equal load yet.
- **Smaller downloads.** Caddy serves the web app from Brotli and gzip files built at release time:
  4.9 MB of text assets ship as 1.2 MB of Brotli, measured on this release. Hashed assets are cached
  for good. lighttpd stays installed for boxes with public TLS.
- **National characters in both directions.** Letters, the euro sign, typographic quotes and emoji
  pass unchanged, and nothing is transliterated (MeshCom firmware CHARS-01). A message holding only
  invisible characters no longer becomes an empty chat line.
- **Map worker works.** Positions no longer logs "Worker failed to load" on every visit.

### Backend (MCProxy)

- FastAPI replaced by `weblite`, a small compatible layer on Starlette. `/docs` and `/openapi.json`
  are gone. A 422 no longer echoes the rejected input.
- `/api/uptime` adds `gateway_enabled`, `buckets` and the kind `disabled`; existing fields keep their
  meaning. Silence the proxy watched before a restart is now stored as a gap instead of reading as
  uptime.
- `/api/timezone` runs in a short-lived child: one lookup at a time, at most 4 queued, 8 s limit,
  400 for coordinates out of range.
- New wire log: every raw UDP and BLE frame goes to `/var/lib/mcapp/wire/<day>.jsonl`, gzipped daily
  and never pruned. Measured about 350 KB per day on `mcapp.local`, 2026-11-02 to 11-05. Switch:
  `WIRE_LOG_ENABLED`.
- The BLE device scan finds devices named during the scan. Before, a node could be missing from the
  picker while `bluetoothctl` saw it.
- The internet feed no longer sends a macOS CoreBluetooth UUID as the identity MAC. `ble_service`
  gains a macOS backend for development hosts only.
- `NodeAdminService.drain` could hang forever; fixed. Dependencies refreshed in both locks.

### Frontend (webapp)

- Gateway Availability: new month and year bar, the legend gains "No data", "Gateway off" badge.
- MapLibre worker shipped with a content hash and precached for offline use.
- mc-chat admin views: month and year history, and the activity card shows classifier tags.
- Security: `deepmerge` vendored with a fix for its prototype-poisoning alert, `glob` and `minimatch`
  overrides. All are build-time only.
- Dependencies refreshed, `jsdom` to 31. TypeScript deliberately stays on 6.

### Upgrade notes

- Nothing to do on the box. The update converges `SYSTEM_EPOCH` 7, which rewrites the Caddy
  configuration.
- Activating an older slot that still carries its own `mcapp.sh` can write the previous Caddy
  configuration back until the next update.

## v2.1.22 (2026-10-30)

**The QRZ card now shows how many lookups are still waiting, and a recovered session no longer
leaves a stale "Session Timeout" note behind.** Updates no longer warn about Caddy HTTPS on boxes
that serve their own IP address as an extra site. Dependencies refreshed in both repos, ICSSW group
list updated. Schema stays at 39, `SYSTEM_EPOCH` at 6.

### Highlights

- **Queued lookups on the QRZ card.** It shows how many callsigns wait for a first lookup and how
  many wait for a refresh, counted from the same list the lookup loop works through.
- **"Session Timeout" clears itself.** The first lookup that works after a re-login removes the
  note, also when the note was written before a restart. Daily cap, QRZ refusal and backoff notes
  stay until their own condition ends.
- **No false Caddy warning after an update.** A box whose `:443` site line also lists its own IP,
  e.g. `10.0.0.236:443`, got `[WARN] Caddy HTTPS not responding` after every update while HTTPS
  worked fine.
  - Cause: the health probe picked the IP as host name; a connection to an IP sends no server name,
    so Caddy could not pick a certificate.
  - Now: the probe uses the first host name on the line and skips IP addresses.
- **Three more ICSSW groups.** 11 (WW-FR, French), 14 (WW-SP, Spanish), 16 (WW-IT, Italian).

### Backend (MCProxy)

- QRZ status reports `pending_new` and `pending_refresh`; a working lookup clears any stored
  session note, never a cap, refusal or login reason.
- Bootstrap `caddy_site()` returns the first host name of a site line, never an IP literal.
- ICSSW group label snapshot refreshed.
- Dependencies refreshed: pydantic 2.14.2, sse-starlette 3.6.0, ruff 0.17.3.

### Frontend (webapp)

- QRZ card: the "QRZ reports" row is gone, queued new and refresh lookups are shown instead.
- Dependencies refreshed.

### Upgrade notes

- Nothing to do on the box.

## v2.1.21 (2026-10-25)

**Every node setting the new firmware reports is now on the BLE page, and the message details show
how long each acknowledgement took.** Firmware 4.40a.10.25 (fork) adds Max Hop, MTU, voltage, net
console, KISS and the fitted LEDs to its settings register; McApp shows and writes all of them.
Dependencies refreshed in both repos. Schema stays at 39, `SYSTEM_EPOCH` at 6.

### Highlights

- **Max Hop on the Radio card.** Same choices as the firmware's own web page (4, 3, 2), plus the
  node's current value when it is outside that list.
- **New Network Services card.** MTU with 1280, 1400, 1500 or a custom value, the resulting MSS
  shown next to it, the net console switch and the four KISS flags.
- **One Voltage toggle.** It replaces the Show Voltage and Show Percent pair on new firmware; older
  firmware keeps the pair.
- **LEDs match the board.** A Charge LED toggle, and LEDs the board does not have appear as disabled
  "Not fitted on this board" tiles.
- **INA226 only where fitted.** The INA226 tile and the Sensor card disappear on a build without
  the current sensor.
- **Ack latency in the message details.** Each line reads e.g.
  `Acknowledged by DM3KS-12 via udp · 31.1 s`: seconds below 100 s, minutes or hours above, which
  covers store-and-forward holds.

### Backend (MCProxy)

- No runtime change. A new test pins the firmware's new settings keys through the register cache
  and the truncation salvage: a worst-case settings frame is 245 bytes against the 244-character
  BLE limit, and a cut there must never make McApp treat the node as old firmware and clear its
  time-zone rule.
- Dependencies refreshed.

### Frontend (webapp)

- BLE page: Max Hop, Network Services card, Voltage and Charge LED toggles, not-fitted LED tiles,
  INA226 hiding, each confirmed by the settings push the node sends after a command.
- A missing key means the firmware lacks the feature: the control is hidden, never shown as off.
- Ack latency behind every ack in the details popover; number and unit stay on one line.
- Dependencies refreshed.

### Upgrade notes

- Nothing to do on the box.
- The new BLE controls need fork firmware 4.40a.10.25 or later. On older firmware the BLE page
  looks as before.
- No ack latency is shown when the ack's timestamp lies before the message's, which happens when a
  BLE node's clock runs ahead of the Pi.

## v2.1.20 (2026-10-25)

Group numbers now have names. McApp ships the ICSSW list of MeshCom groups, so the sidebar, the
destination picker and the conversation header show what a group is (`DACH · D-A-CH`,
`DL · Deutschland`) instead of a bare number, and you can set your own labels and your own
name/QTH for a callsign. The conversation list gets segments: Groups, Direct and Other.
Dependencies refreshed in both repos. Schema 38 → 39; `SYSTEM_EPOCH` stays at 6.

### Highlights

- **Group labels.** Each group number gets a prefix, a hint and a remark (range), shown compact in
  the sidebar and the destination picker and in full in the conversation header. Numbers without
  an exact entry fall back to their range (`2321-2329` = OE1-OE9) or their country prefix.
- **Your own labels and names.** Settings > Groups edits prefix, hint and remark per field, and
  adds groups nobody has heard yet. For callsigns you can override the first name and QTH that
  QRZ.com supplies; a later QRZ refresh never overwrites them. Clearing a field returns to the
  upstream value.
- **Conversation segments.** Groups | Direct | Other above the conversation list, with unread
  counts per segment, remembered per device. Direct rows show the station's first name; unread
  conversations sort first.
- **Calmer desktop filter.** The filter bar sits behind a funnel icon in the conversation header,
  and the mobile drawer lost its category chips.

### Backend (MCProxy)

- ICSSW GRC snapshot shipped as `group_labels_icssw.json` (71 entries), with range expansion; the
  box never fetches it, every production release refreshes it.
- Migration 39: `group_label_overrides` and `callsign_info_overrides`, per field, `NULL` = inherit.
- `GET/PUT/DELETE /api/group_labels` and `PUT/DELETE /api/callsign_info/{call}/override`; a bad
  request never echoes its input.
- New bare SSE event `proxy:group_labels` in the connect burst and after every edit;
  `proxy:callsign_info` carries `manual: true` for an overridden callsign, otherwise unchanged.

### Frontend (webapp)

- Group label store fed by `proxy:group_labels`, with the country-prefix fallback.
- Labels in sidebar rows, destination picker, desktop conversation header and mobile header.
- Settings > Groups as full-width Groups, Conversations and Stations tables with in-cell editing,
  per-field revert and Add for unheard numbers.
- Segment toggle, collapsible desktop filter, drawer without chips; saved chip preferences no
  longer light the funnel when no filter is set.
- Dependencies refreshed.

### Upgrade notes

- The migration to schema 39 runs on its own at startup; nothing to do on the box.
- mc-chat does not serve group labels yet: on an mc-chat backend the webapp shows bare numbers and
  label edits fail.
- Editing one field of a group that only resolves through its country prefix blanks the other
  fields for that number; set all three if you edit such a group.

## v2.1.19 (2026-10-24)

Remote management can now read and edit a node's call blocklist. Firmware 4.40a.10.23 (fork) lets a
node drop every frame from or relayed by the calls on its list; McApp's Remote Management view
gets a Call blocklist card for it, with guards so you cannot lock yourself out. Dependencies
refreshed in both repos. No schema change (stays at 38); `SYSTEM_EPOCH` stays at 6.

### Highlights

- **Call blocklist over RM1.** Node Admin > Remote Management has a new Call blocklist card:
  **Read** fetches the node's list, **Save list** replaces it, **Clear all** empties it (with a
  confirm). The node's answer to a write is the list it actually stored, and the card shows
  whether that matches what you sent.
- **You cannot block yourself.** An entry that would block your own station (the attached node or
  any call McApp sends remote commands from) or the managed node itself is refused before
  anything goes on air. A bare call counts for every SSID: `DK5EN` is refused when you send from
  `DK5EN-98`.
- **Length is checked before sending.** One remote command carries at most 39 characters, about
  3-4 calls. A longer list, or one the node set locally (up to 16 calls), is shown read-only and
  can only be cleared remotely, so a remote write never drops entries you cannot see.

### Backend (MCProxy)

- RM1 command `blockcall` in the allowlist, with the firmware's argument shape.
- Server-side guards before any counter value is used: no self- or target-block, 39-character
  limit, and a write needs a complete, already-read list (otherwise only `none` is allowed).
  Calls are normalised exactly as the firmware does (`-01` becomes `-1`, `-0` the bare call).
- Node state `fields.blockcall` with the stored list, entries the reply left out, and whether a
  write's echo matches the request; firmware without the command is reported as unsupported.
- New shared test corpus `rm_blocklist_vectors.json`, mirrored by the webapp.
- Dependencies refreshed: FastAPI 0.162.0, Starlette 1.10.0, timezonefinder 9.2.0 (smaller in
  memory), including the standalone `ble_service` lock.

### Frontend (webapp)

- Call blocklist card in Remote Management: chips per call, add/remove, live `N/39` counter,
  read-only and unsupported states, and the read-back result after a save.
- History no longer offers **Run again** for a blocklist write: replaying an old full list would
  drop entries added since, or clear the list without asking. Reads can still be run again.
- Dependencies refreshed.

### Upgrade notes

- The card needs a node on fork firmware 4.40a.10.23 or newer; older firmware shows "no call
  blocklist".
- Blocking a station also drops the frames it relays. If it sits between McApp and the managed
  node, remote replies stop arriving without any error.
- Nothing to do on the box: no migration, no system converge.

## v2.1.18 (2026-10-20)

The classifier now runs the same rule set as MeshMap: every message carries tags (greeting, bot,
weather, test, node, ...) instead of one category, and you hide traffic by tag. Custom classifier
rules are retired. Slot activation on the Update page became safe against a newer database, and
Orange Pi boards with a RAM log are supported. Schema 37 → 38; `SYSTEM_EPOCH` 5 → 6.

### Highlights

- **Hide by tag.** Messages are classified with MeshMap's exported rule set and carry multiple
  tags. A message is hidden when any of its tags is hidden. Tag chips sit under the All/Filtered
  row and on every bubble; click one to hide that tag. Daily greeting bots are hidden by hiding
  **Greetings**.
- **Custom classifier rules are retired.** Rules you created yourself are no longer applied. They
  are saved to `classifier_rules_retired.json` next to the database before the table is dropped,
  and your hidden categories are carried over as hidden tags.
- **Safe slot activation.** The Update page refuses to activate a slot whose code is older than
  the database schema (it would crash-loop), shows the reason on the slot row, and rolls back to
  the previous slot if an activation fails its health check.

### Backend (MCProxy)

- Classifier on the shared mcmap contract (vendored via mc-chat); startup backfills auto-beacon
  templates, then reclassifies.
- Migration 38: `classifier_rules` backed up to `classifier_rules_retired.json` and dropped;
  `hiddenCategories` becomes `hiddenTags`.
- Update runner: schema guard before anything is stopped, rollback on failed activation, never
  rolls back into a blocked slot; `/api/update/slots` reports per-slot schema and
  `blocked_reason`. lighttpd's log directory is recreated before each restart.
- Gateway uptime: startup reconciliation no longer wedges in a crash loop after a crash between
  start and the first heartbeat.
- `mcapp-ble`: `rfkill` / `bluetoothctl` pre-start steps are time-bounded and non-fatal, so a hung
  BlueZ no longer blocks the unit.
- Bootstrap (epoch 6): on boards with `armbian-ramlog` / `orangepi-ramlog` McApp writes no
  `/var/log` tmpfs and no journal bind; the ramlog's own persistence takes over.
- Dependencies refreshed (FastAPI 0.156.1), including the standalone `ble_service` lock.

### Frontend (webapp)

- Tags replace categories: Settings spam filter shows one toggle per tag with a 30-day count;
  Node and Software share one toggle; time beacons are no longer offered.
- Tag filter chips under the All/Filtered row (Alt-click shows only one tag) and clickable chips
  on each message.
- Classifier Rules card, Beacon Templates card and the advanced-tools toggle removed.
- Update page: blocked slots have Activate disabled with the reason, slot badges compare against
  the active slot, failures show the runner's message.
- Dependencies refreshed.

### Upgrade notes

- Migration 38 runs on first start, followed by a one-time reclassification of stored messages.
- After this update, slots holding v2.1.15 to v2.1.17 can no longer be activated: their code does
  not know schema 38. The Update page shows them as blocked.
- System converge to epoch 6 runs automatically. On an Orange Pi with a RAM log, reboot once when
  the box asks for it.
- Rules you wrote yourself are in `/var/lib/mcapp/classifier_rules_retired.json`.

## v2.1.17 (2026-10-20)

Maintenance release: a webapp fix so form controls and scrollbars follow the theme you picked, plus
refreshed dependencies in both repos. No schema change (stays at 37); `SYSTEM_EPOCH` stays at 5.

### Highlights

- **Theme-correct controls.** The browser's built-in controls and scrollbars now follow the
  resolved app theme instead of the operating-system setting, so a dark app on a light OS (or the
  reverse) no longer shows mismatched inputs.

### Backend (MCProxy)

- Dependencies refreshed (FastAPI 0.150.0, Starlette 1.9.0, certifi), including the standalone
  `ble_service` lock; CI action `setup-uv` 10.3.0.

### Frontend (webapp)

- `color-scheme` follows the resolved theme, not the OS.
- Dependencies refreshed (typescript-eslint 8.72).

### Upgrade notes

- No migration, no system converge. Reload the app once to pick up the new bundle.

## v2.1.16 (2026-10-18)

Phone layout fixes across the app: clipped diagrams, chips and command rows now fit. Backend change
is limited to the blocklist and refreshed dependencies. No schema change (stays at 37);
`SYSTEM_EPOCH` stays at 5.

### Highlights

- **No more clipping on phones.** The diagram, Settings chips, the BLE command row and the system
  cards in Settings > General fit the screen width, and the bottom tab bar no longer covers the
  last row of content.
- **Blocklist:** NF0JN, NF0JN-11 and NF0JN-12 (unlicensed callsign) are blocked.

### Backend (MCProxy)

- `sperrliste.json`: three NF0JN entries added.
- Dependencies refreshed (FastAPI 0.145.0).

### Frontend (webapp)

- Mobile overflow fixes: diagram, settings chips, BLE command row, system cards, tab-bar clearance.
- Dependencies refreshed.

### Upgrade notes

- No migration, no system converge. Reload the app once to pick up the new bundle.

## v2.1.15 (2026-10-17)

Node Admin can now read a remote node's network and firmware-update state and install an update,
and the remote view is tidier. `net` and `upd` are live against firmware that implements the RM1
reply of 2026-10-17 (DK5EN-1 on 4.40a). No schema change (stays at 37); `SYSTEM_EPOCH` stays at 5.

### Highlights

- **Network and Firmware update cards work.** Read shows MTU, MeshCom server and network mode
  (Internet or HAMNET); Firmware update shows mode, channel, the release the node found, a staged
  release, busy and "go armed", and the last check. Check asks the node to look now. Update now
  installs the staged release, or the newer one the node found, only while the node is idle.
  Boards without auto-update (RAK4631) answer that the feature is not available.
- **Plain-language update errors.** The node's refusals read as sentences: no internet, no valid
  clock or phone connected, release changed, already current, no firmware file for the board.
- **Faster follow-up commands.** A verified reply from the node releases the 10 s spacing at once
  instead of making you wait it out.
- **Tidier remote view.** The node picker, key and transport block now sits in a card like Node
  control; the Sync button shows its state, and Max hop is in the Radio card.

### Backend (MCProxy)

- RM1 `net` and `upd` (`check`, `go <tag>`) are on the allowlist; the firmware vector corpus is
  adopted. `-` means "none" in the replies and never reads as a release tag or an error.
- `upd go` is an install: never re-asked and never offered by history Run again.
- Dependencies refreshed.

### Frontend (webapp)

- Network and Firmware update cards enabled; Update now offered only when a release is ready and
  the node is neither busy nor waiting on an armed update.
- Positions keeps the map camera, style, selection and filters across route changes.
- Node Admin: Telemetry tab hidden (not working yet).
- Sidebar, setup checklist, search, update-version and status-panel polish from the UX campaign.
- Dependencies refreshed.

### Upgrade notes

- No migration, no system converge. Reload the app once to pick up the new bundle.
- Update now starts a real firmware install on the remote node and restarts it. The download path
  (a node that must fetch the release first) has not been tested on air; staged installs have.

## v2.1.14 (2026-10-17)

The on-device AI can now translate what you send: pick French, Italian, Spanish or Polish in the
compose box and the translation is what goes on air. QRZ.com subscriber lookups now carry the
station's position, so the QTH links to the map, and the `!wx` reply names the weather station's
locator. Schema 36 → 37 (runs automatically); `SYSTEM_EPOCH` stays at 5.

### Highlights

- **Outgoing translation (opt-in, needs the on-device AI).** With Browser AI switched on and a
  model downloaded, a language picker appears below Dest. Choose fr, it, es or pl and the message
  box splits: you type in your language, the translation appears next to it (stacked on a phone)
  and that is what is sent. Callsigns, numbers, locators, Q-codes and 73/55 are kept as written;
  you can edit the translation before sending, and a stale translation is never sent. The choice
  is remembered per conversation. If the AI is not ready, a notice says the original will be sent.
- **QTH on the map.** A QRZ.com subscriber lookup now stores the station's coordinates and
  6-character locator; the QTH in the station card opens the map at that point. On a free
  account the locator in the QTH text is linked instead.
- **Locator in `!wx`.** The weather reply reads `WX <station> <LOCATOR>:`, e.g.
  `WX Leonding JN78dg: 12.0C ...`, using the node's GPS position or the configured one. When the
  reply is too long the locator is the last thing dropped.

### Backend (MCProxy)

- Schema 37: `callsign_info` gains `lat`, `lon` and `locator`, filled from QRZ.com subscriber
  records and carried on `proxy:callsign_info` and `GET /api/callsign_info`. Coordinates are
  never logged.
- Beacon-template promote/demote overrides: `GET /api/classifier/templates?user_action_only=true`
  lists exactly the overridden templates, and every change is broadcast as
  `proxy:template_override`.
- Deploys install the runtime environment without the development tools (mypy and helpers are no
  longer in every slot).
- Command contract synced with mc-chat (locator cases for `!wx`).
- Dependencies refreshed.

### Frontend (webapp)

- Template overrides apply to the spam filter from the first connect, not only after opening the
  Beacon Templates card; this fixes unread badges that disagreed with the server after a reload.
- Gateway Availability: hover, tap or focus a segment to see its state, exact from/to times and
  duration.
- Locators are recognised when glued to an emoji, written in lower case or followed by a slash
  suffix.
- RF Monitor: the message text no longer collapses into a one-character column next to a long
  relay path; long paths are shortened to first ··· +N ··· last.
- Dependencies refreshed.

### Upgrade notes

- Migration 37 runs on the first start (adds three columns, no data rewrite). No system converge.
- Outgoing translation sends the translated text only; the original stays on your screen.
- Reload the app once (the "Update available" banner) to pick up the new bundle.

## v2.1.13 (2026-10-16)

The webapp can now run an AI model in your own browser. Once you switch it on in Settings > AI
and download a model, it annotates incoming messages (language, tone, translation), marks
emergencies, and summarises what you missed in a conversation. Everything runs on your device:
no message leaves the browser, and the Pi never serves or runs the model. Off by default.
Schema stays at 36 and `SYSTEM_EPOCH` stays at 5.

### Highlights

- **On-device AI (opt-in).** Settings > AI offers Gemma 4 E2B (about 2.0 GB) or E4B (about
  3.0 GB). The model is downloaded once from Hugging Face into the browser's own storage and
  runs on the GPU (WebGPU). Without a capable GPU or browser the tab says so and nothing changes.
- **Message annotations.** A small row under a chat bubble shows the language with a
  translation, and a tone chip (humorous, urgent, question, help, testing). Positions and
  telemetry are skipped; an `@CALL` mention counts as chat.
- **Emergency chip.** With AI switched on, a red chip marks any received message that says
  MAYDAY, SOS, NOTFALL or EMERGENCY (HILFE when written in capitals). The keyword check does not
  wait for the model; the model can flag further emergencies.
- **Catch-up summary.** A Summary button in the conversation filter bar summarises the messages
  that were unread when you opened the conversation (or the newest 40). The summary is shown in
  place and is never sent or stored.
- **Q-codes and locators in chat, no AI needed.** Q-codes and common abbreviations (QTH, 73, ...)
  explain themselves on hover. A Maidenhead locator such as `JO40nu` is underlined as a link,
  shows its hint at once on hover, and opens the map centred on it.

### Backend (MCProxy)

- Node Admin: the per-node "Max TX" ceiling is gone. TX power is now bounded by the node's own
  board range from its latest status, or 30 dBm when that is not known yet. Older webapps that
  still send `tx_max` are accepted and the value is ignored.
- The installer unpacks releases on disk (`/var/tmp`) instead of the 150 MB `/tmp` RAM disk,
  which a release with the AI runtime no longer fits into on the manual install path.
- Dependencies refreshed (fastapi 0.143.3, py-vapid 1.9.6).

### Frontend (webapp)

- Settings > AI: model download with progress, storage status, and delete. Safari downloads now
  complete, and the browser is asked to keep the model so it is not evicted.
- Node Admin: the Max TX field is gone; the TX power control follows the node's board maximum.
- Gateway Availability cards name their gateway in the title.
- Feed Deliveries flags a path that has never received anything.
- Loading chat history: a slow page request for one conversation no longer blocks another, and
  a page answer that arrives after the 10 s timeout is still shown.
- Dependencies refreshed.

### Upgrade notes

- No migration, no system converge. Nothing to do on the Pi.
- The release tarball grew to about 35 MB because it carries the AI runtime (WebAssembly). The
  Update button handles it; the first update from v2.1.12 takes a little longer to download.
- The AI model itself (2-3 GB) is never part of the release. It is downloaded by each browser
  that enables AI, directly from Hugging Face.
- Reload the app once (the "Update available" banner) to pick up the new bundle.

## v2.1.12 (2026-10-13)

The Monitor's DBG view now reads the node's console. Console lines from an ESP32 node used to
show as plain text with a colour highlighter that misread most real firmware lines. McApp now
parses each line: packet lines, `[LOG]` records including the 5-minute `STAT` health line,
debug events and raw frame dumps. The Monitor shows them with fields, units, normal ranges and
warnings. Schema stays at 36 and `SYSTEM_EPOCH` stays at 5.

### Highlights

- **Structured DBG rows.** Each console line shows its family (packet, `LOG STAT`, `DBG
CRC_ERROR`, ...), the time to the millisecond and the node's own clock. Packet lines show hops
  left, server/track/mesh flags, the relay path with the originator first, FCS, hardware and
  firmware, and RSSI/SNR. Hovering a line explains its fields, with units and normal ranges.
- **Warnings and alarms are marked.** A TX watchdog, dropped user traffic (priority 1-2), a
  failed send, a radio restart error or a crash reboot is an alarm; CRC errors, relay drops
  under load and channel use of 70 % or more are warnings. Both have a coloured stripe and a
  text label.
- **Frame decode.** A raw `RX_FRAME` / `TX_FRAME` dump opens a decode panel with every header
  field, the FCS check (OK or FAIL) and the full hex.
- **Less noise, more control.** The new Console filter hides radio plumbing (state machine,
  timers, restarts) by default but never hides a warning or alarm. It also offers "alarms only",
  per-family mute, and how many DBG lines to keep (500 / 2000 / 5000, default 2000). DBG lines
  no longer push RF rows out of the 5000-row history. Pause freezes the view while new lines
  are still counted.
- **The session states what it is doing.** While DBG runs, the toolbar names the board, its
  firmware and the debug flags that are on.

### Backend (MCProxy)

- Every console line carries a parsed record next to the raw text
  (`console_parse.py`, `frame_decode.py`, about 3 µs per line). The parser never fails a line:
  anything it does not recognise stays plain text.
- A DBG session now also turns on `--setlog` (the `[LOG]` lines) and restores it at the end
  like `loradebug` and `txcapture`. The node reports it as `DisplyLog` in `--info`.
- Restore safety: a flag whose state the node did not report is left untouched. This matters
  because `--setlog on` clears a node's `--setlog <CALL>` filter. A flag is recorded as turned
  on before the command is sent, so a dropped link still restores it, and an unexpected
  session error keeps the flags in the pending-restore list.
- `GET /api/monitor/console` adds the live `flags` and the node's `node` (board, hardware id,
  firmware).
- Dependencies refreshed (starlette 1.8.0).

### Frontend (webapp)

- RF rows show per reception: hops left, server/track/mesh flags, a failed FCS and the
  last-hop hardware, where the frame carries them.
- The console highlighter (used for lines without parsed data) now matches real firmware lines.
  It no longer marks `rx=`/`tx=` fields as direction, 8-digit counters as message ids or
  `FCS:06DB` as a dB value.
- The Monitor help has a new chapter on reading DBG output.
- Dependencies refreshed (vue 3.5.44, vitest 5.0.4, dompurify 3.4.17).

### Upgrade notes

- No migration, no system converge. Nothing to do on the Pi.
- DBG works with ESP32 nodes only (TCP console 2323). A DBG session now sets three flags in the
  node's flash, `loradebug`, `txcapture` and `setlog`, and restores the ones it turned on when
  you stop it. While `setlog` is on, the node prints no `[HEAP]` or `[MC-HWM]` lines; free
  heap appears in `[LOG] STAT heap=` instead.
- Reload the app once (the "Update available" banner) to pick up the new bundle.

## v2.1.11 (2026-10-11)

Node Admin's remote view reaches parity with the firmware's RM1 command set. A stored node can
now be read and configured card by card: radio, sensors, position, queues, the heard list and
the charge LED, beside the existing status, TX power, LED and identity controls. Status replies
from firmware 4.40a are read completely. Schema stays at 36 and `SYSTEM_EPOCH` stays at 5.

### Highlights

- **New remote cards.** Sensors, Position, TX queue, Mailbox + Max hop, Heard list (paged read
  with Stop, plus a lookup of one call) and Charge LED. The Radio card reads frequency, SF, CR
  and bandwidth; the Identity card reads and writes the node name and APRS text under the
  firmware's text rules. Every card has its own Read button, gated like every other send.
- **TX power respects the board minimum.** The status `p=` field (current/min/max) is read in
  full, the TX power and Board max values render, and a setting below the board minimum is
  refused before anything is sent.
- **LED is three-way.** Off / On / Flash; a status that cannot tell on from flash reads
  "On or flash".
- **Counter catch-up.** A verified reply addressed to this box that another sender triggered
  (for example the node's own web page) raises the stored high-water mark, so the next command
  is not rejected as a replay. Observed sessions mark such exchanges as coming from elsewhere.

### Backend (MCProxy)

- The remote-view state fold covers radio, sens, name, atxt, pos, txq, mbox, maxhop, chgled and
  the paged mh list plus mh lookups. A status resets only its own fields; a reboot marks the
  others stale. `err hidden` / `err unsupported` are stored as markers, not errors.
- The RM1 allowlist matches the firmware's `rm_commands.h`; `remote_cmd_vectors.json` re-synced
  from the firmware repo (sha256 pinned).
- Observed-session `origin` (`mcapp` / `other`) is set only on verified exchanges.
- Dependencies refreshed (pydantic 2.14.1).

### Frontend (webapp)

- Remote cards laid out as a six-cell grid; a pending switch shows its reply window
  (`0:27 of 2:00`).
- Connect turns into Re-sync while connected; the result box no longer keeps "Sent.
  Waiting..." after the reply arrived.
- Observed sessions label reply fields per command.
- The Via badge reads "Checking BLE..." until the first BLE status arrives, instead of claiming
  "not connected" for a few seconds on every page load.
- Dependencies refreshed (maplibre-gl 6.14.0).

### Upgrade notes

- No migration, no system converge. Nothing to do on the Pi.
- The new cards need a node whose firmware supports the command; an unsupported read shows as
  such instead of an error.
- Reload the app once (the "Update available" banner) to pick up the new bundle.

## v2.1.10 (2026-10-11)

McApp can now join the meshmap internet feed. With it, group and broadcast messages and station
positions from meshmap.oevsv.at reach the box over the internet, beside what the node hears on
RF. The feed is off until you enable it in Settings > Internet. RM1 remote-admin traffic is no
longer shown in chat and appears decoded under Remote Management instead. Schema 35 → 36;
`SYSTEM_EPOCH` stays at 5.

### Highlights

- **Internet feed (meshmap).** Settings > Internet turns it on and shows what will be sent.
  You choose up to 10 groups (they can be imported from the node's groups) and whether to
  receive broadcast. The box registers itself with meshmap once. A globe chip in the status bar
  shows the feed state. Messages from the feed are marked in the chat, and the details popover
  names their origin.
- **Internet positions on the map.** Positions can be off, within a radius around the node
  (10 to 2000 km), or worldwide. Stations known only from the internet are drawn as dashed,
  muted markers with their own legend entry. They do not appear in the station list, the chat
  positions panel, counts, hop buckets or Link check. An RF fix always takes precedence over an
  internet one.
- **RM1 frames out of chat.** Remote-admin commands and replies, your own and other stations',
  no longer appear in chat, unread counts, push or history. Node Admin > Remote Management gains
  **Observed sessions**: command/reply pairs per commander and target, decoded, and marked
  "verified" only when every frame checks out against a key stored on this box. The RF Monitor
  still shows the frames.
- **Conversation delete is back** in the Messages filter bar, next to the clear (x), with a
  confirmation. Deleting a group in Settings > Groups now asks first as well.

### Backend (MCProxy)

- New `InternetFeedService`: meshmap registration (token encrypted at rest), the SSE box feed,
  and `GET/PUT /api/internet-feed` + `POST /api/internet-feed/forget`. The routes are LAN-only,
  like Node Admin. `/api/status` `features` gains `internet_feed`.
- Feed messages are stored as `src_type "www"`. A www row never feeds the uptime, ack, RM1 or
  signal paths. When the same message also arrives over RF, the row is upgraded to the RF copy.
  RF never goes the other way.
- Push skips feed messages older than 15 min, and replayed feed messages are not pushed again.
- Feed positions are held in RAM only (5000 rows, 3 h). They never reach `station_positions`,
  and blocked callsigns are dropped. A GPS move over 5 km reconnects, at most once per 10 min.
- RM1 frames get the `rm1` broadcast verdict and are still stored.
  `GET /api/node-admin/observed` serves them decoded. The tag is never exposed.
- Migration 36: `internet_feed_state` (one row, inert until the feed is enabled).
- Dependencies refreshed (numpy 2.5.4).

### Frontend (webapp)

- Settings > Internet card, globe status chip, www message marker and origin in the details
  popover.
- Internet positions on the map: dashed markers, legend entry, "Source: Internet (meshmap)"
  popup. Feed rows are never written to the offline cache.
- Remote Management > Observed sessions. Cached RM1 rows are removed at startup.
- Messages filter bar: delete conversation restored with confirmation. Settings > Groups:
  per-group delete confirms, and the list fills the page height.

### Upgrade notes

- The database migrates to schema 36 on the first start. Nothing else to do on the Pi.
- The internet feed stays off until you enable it in Settings > Internet. Enabling it registers
  the box with meshmap.oevsv.at and needs outbound internet from the Pi.
- Reload the app once (the "Update available" banner) to pick up the new bundle.

## v2.1.9 (2026-10-10)

The RF Monitor shows more of the traffic it captures, and the node settings gain operator
toggles for the BLE board. Node Admin gets an Advanced section for a stored node. The backend
change is limited to the monitor. Schema stays at 35 and `SYSTEM_EPOCH` stays at 5, so there is
no operator action beyond the normal update.

### Highlights

- **RF Monitor shows more kinds of traffic.** Heard-station (MH) and command (CMD) rows are now
  shown, each row carries a source label, the page has a legend, and long sub-lines are capped.
  Node command replies get their own verdict, and the echo of a flag command the console just
  wrote is suppressed, so it no longer appears as a duplicate of the DBG line.
- **Monitor reading guide.** A short HTML guide explains how to read the monitor's rows.
- **BLE operator toggles.** The node settings gain toggles for the button, the board LED, the
  "no PM for other" option, the GPS symbol, the BMP280/BME390 sensors, soft serial and analog
  inputs. Battery readout commands are added, and tiles a node rejects are hidden. Boost Gain
  asks before rebooting the node.
- **Node Admin Advanced section.** The BLE Advanced section lets you store a node, set
  autoupdate and choose the update channel. Each change asks for confirmation first.

### Backend (MCProxy)

- The monitor gives node replies a verdict of their own and suppresses the echo of flag commands
  sent from the DBG console. Both are covered by new monitor tests.
- No schema or configuration change.

### Frontend (webapp)

- Settings: the Appearance and McApp Raspi Proxy cards swap places.
- Remote nodes: the redundant max TX power field is removed from the add form.
- RF Monitor: hairline separators between payload values, and a fix to the RX counter.

### Upgrade notes

- Nothing to do on the Pi. Reload the app once (the "Update available" banner) to pick up the
  new bundle.
- The BLE toggles change settings on the node. Each one is applied only when you set it.

## v2.1.8 (2026-10-10)

Small clean-ups in the web interface: the node settings are laid out more tidily, and the message
view gets two clear (x) buttons. The backend is unchanged. Schema stays at 35 and `SYSTEM_EPOCH`
stays at 5.

### Highlights

- **Clear (x) button in the destination box** above the message field. It empties the box in one
  click, for example the "2" left over from the last group, and keeps the cursor in the field.
- **Clear (x) button in the top filter field**, replacing the red garbage bin. The bin deleted
  every stored message of the filtered conversation from the database; that function is removed
  from the interface. The x only clears the filter text.
- **Node settings re-ordered:** Time Zone and Via are their own cards, and the BLE PIN card now
  sits in the grid next to Weather instead of below it.

### Backend (MCProxy)

- No functional change.

### Frontend (webapp)

- `DestinationPicker` and `ChatFilterBar` gain the clear button; `ChatFilterBar` loses its
  `showDelete` prop and `delete` event, and `MessagesView` loses the confirm dialog behind it.
- `NodePinCard` moved into the settings grid; the node settings tiles were reordered and the Time
  Zone and Via cards split apart.

### Upgrade notes

- Nothing to do on the Pi. Reload the app once (the "Update available" banner) to pick up the new
  bundle.
- Deleting all messages of one conversation is no longer possible from the web interface.

## v2.1.7 (2026-10-10)

The "Internet" button in the status bar is gone. It opened a direct connection from the browser to
the oevsv.at MeshCom map server, which has been switched off upstream, so pressing it only produced
a permanent red "Internet: Connection failed" message. The function is removed without
replacement: McApp shows exactly what your own node and the McApp backend deliver. Schema stays at
35 and `SYSTEM_EPOCH` stays at 5.

### Highlights

- **No more Internet button and no more red "Internet: Connection failed" popup.** The button is
  gone from the desktop status bar and from the mobile status sheet. A browser that had it switched
  on simply forgets the setting.
- **The "Sent — seen on the internet" status is gone with it.** It could only be set by the
  removed feed. Your own messages still show "Sent", "Echo" and the acknowledgements from your node,
  the gateway and the addressee exactly as before.
- **Stations that only the internet feed knew about disappear from the map** at the next start of
  the app. Everything your node or the backend reported stays.

### Backend (MCProxy)

- No functional change. Dependencies refreshed (both `uv.lock` files: httptools 0.9.0, pycparser
  3.11, ruff 0.17.0); fastapi 0.143.0 and pydantic 2.14.0 came in earlier in this cycle.

### Frontend (webapp)

- The browser's WebSocket client for `mcmap.oevsv.at` is deleted, together with its settings key,
  its connection toasts and the offline-banner state "Local proxy unreachable — Internet data live".
- Messages cached in the browser are cleaned up once on load: the old "seen on the internet" flag
  is dropped, and an acknowledgement that only the internet feed had seen is treated like any other
  acknowledgement your browser matched itself. If McApp itself never saw that acknowledgement, the
  ✓✓ on such an old message goes away at the next reconnect.
- vite 8.3.4, vue-router 5.4.0, maplibre-gl 6.13.0 and a transitive refresh.

### Upgrade notes

- Nothing to do on the Pi. Reload the app once (the "Update available" banner) so the browser
  drops the old bundle and the Internet button with it.

## v2.1.6 (2026-10-06)

McApp can now administer other MeshCom nodes over LoRa. Store a node's callsign and its
remote-management password once, then switch GPS, tracking, display, light, mesh and gateway on or
off, change TX power, trigger a position or track beacon, or restart the node, all from the web
page, with the node's last answer shown as green and grey tiles. Node Admin is now also the home of
the BLE page, and the RF Monitor moved into Settings. Schema 34 → 35 (three `node_admin_*` tables,
migrated automatically); `SYSTEM_EPOCH` stays at 5.

### Highlights

- **Remote node administration (Node Admin > Remote Management).** Pick a node and press
  **Connect**: McApp syncs the command counter, then reads the node's status. Switches show the
  last verified answer: green is on, grey off, amber "no answer yet, may or may not have run".
  Restart, "Send position now" / "Send track now", TX power and an Advanced section (output pin,
  re-sync, raw command, history) are on the same page.
- **Settings > Remote nodes** stores each node's callsign, its password (encrypted on the Pi,
  never shown again; Generate offers a random 14-character one) and a per-node TX power limit.
  **Remove** deletes the node from McApp completely after a confirmation.
- **McApp protects the node from itself.** One command in flight per node, 10 s between frames,
  no new frame for 5 minutes after a command that got no answer (the node may still act on a late
  copy), a 2-minute pause while another station is administering the same node, and TX power never
  above the board maximum the node reported. Each of these refusals tells you why and for how long.
- **New navigation.** Node Admin has two sub-tabs, **BLE** (the former BLE page, the default) and
  **Remote Management**, and is shown on every backend. The RF Monitor is now **Settings >
  Monitor**. Old links (`/bluetooth`, `/monitor`, `/nodeadmin`) forward to the new places.
- **QRZ.com lookups no longer get stuck for days.** The count QRZ reports at login is treated as a
  hint, never as a reason for a 24-hour suspension.

### Backend (MCProxy)

- Remote admin uses the firmware's signed `RM1` direct messages (HMAC-SHA-256, monotonic counter,
  sync handshake). Commands: `status`, `sync`, `sendpos`, `sendtrack`, `gps`, `track`, `display`,
  `led`, `gateway`, `mesh`, `txpower`, `setout`, `reboot`. Replies up to 108 characters are
  accepted (firmware draft 2).
- `GET /api/node-admin/targets/{target}/state` folds the verified answers, in send order, into the
  node's last known state; `DELETE /api/node-admin/targets/{target}` removes a node (refused while
  a command is in flight, the post-silence cool-down or a possible lockout runs).
- The feature is always on and inert until a node is stored; `/api/status` lists `node_admin` under
  `features`. The routes are LAN-only: they refuse a foreign `Host` or `Origin`, so they are not
  usable through the public TLS hostname.
- QRZ: the daily budget is `min(50 - ledger, 100 - (Count at login + lookups since))`; a `Count`
  of 100 or more is ignored as implausible, and a persisted server-count suspension is lifted.
- Dependencies refreshed (both `uv.lock` files).

### Frontend (webapp)

- Remote Management reuses the BLE page's register bar, card grid and toggle tiles; the BLE page
  itself is unchanged.
- The QRZ card shows what QRZ reports and why a suspension is running.
- vite-plugin-pwa 2.0.0, vite 8.3.3 and a transitive refresh. TypeScript stays on 6.x.

### Upgrade notes

- Schema 34 → 35 runs automatically at start. Nothing else to do.
- To administer a node it needs remote management enabled (`--remotemgmt on`) and a password
  (`--passwd`). That password is also the node's net-console password, and one captured frame
  allows offline guessing, so use a long random one (Generate).
- Reload the app once (the "Update available" banner) to get the new navigation.

## v2.1.5 (2026-10-05)

The node's time zone is no longer overwritten. Firmware with TZ support keeps a time-zone rule on
the node, and the proxy's time sync used to clear it every time it connected. The proxy now reads
the node's rule first and only ever sets one when the node has none. Schema stays at 34 and
`SYSTEM_EPOCH` at 5.

### Highlights

- **A time-zone rule on the node survives a reconnect.** If the node has a rule, the proxy sends
  only the current UTC time and leaves the offset alone.
- **A node without a rule gets yours, once.** On time-zone firmware with an empty rule the proxy
  sets the rule of the host it runs on (for example `CET-1CEST,M3.5.0,M10.5.0/3`) and confirms
  that the node took it. Set `MCAPP_NODE_TZ_POLICY=never` to opt out, or `MCAPP_NODE_TZ` to use a
  different rule.
- **Older firmware behaves exactly as before:** a fixed UTC offset, then the time.
- **When the proxy cannot tell what the node is, it sends the time only.** UTC is always right;
  a wrong fixed offset could destroy a rule.
- **Overheard acknowledgements no longer mark your own message as delivered.** The browser now
  matches an `:ack` text against the same addressing and one-hour window as the backend, and
  keeps internet-only acknowledgements when the connection reconnects.

### Backend (MCProxy)

- `set_time()` classifies the node from its settings register (`SN1.TZ`) before sending any
  offset, ignores a cached value until the node has answered since the last hello, and reports the
  branch taken (`utcoff`, `settz`, `rule`, `unknown`, `settz_unverified`) in the
  `/api/ble/settime` message.
- The inline `:ack` matching corpus (`ack_match_vectors.json`) is replayed through production
  ingest and shared with the webapp.

### Frontend (webapp)

- The node GPS card shows the node's time-zone rule, offers presets and a rule field with a
  grammar check while the rule is empty, and a "Clear rule" button while one is set. The locate
  button no longer sends a fixed offset to a node that follows a rule.
- The inline `:ack` matcher mirrors the backend rule; the matching corpus runs in the test suite.

### Upgrade notes

- Nothing to do. A node on time-zone firmware with an empty rule receives your host's rule at the
  next time sync; one that already has a rule is left alone.
- Reload the app once (the "Update available" banner) to see the time-zone controls.

## v2.1.4 (2026-10-04)

QRZ.com lookups on an account **with a paid QRZ.com subscription** are no longer limited to 50 per
day. QRZ.com sets no daily limit for subscribers, and the proxy now follows that. Free accounts
keep every limit they had. Schema stays at 34 and `SYSTEM_EPOCH` at 5.

### Highlights

- **No daily cap on a paid subscription.** The proxy looked up at most 50 callsigns per 24 hours
  on every account, which protected the free tier but also held back paid accounts. A subscriber
  now works through all heard stations, still at most one request every 30 seconds.
- **A paused subscriber account resumes by itself.** If the 50-lookup pause was already running
  when the update arrives, it is lifted within about a minute.
- **Free accounts unchanged:** at most 50 lookups per 24 hours, and a pause when QRZ.com's own
  counter reaches 50. A pause after QRZ.com refused the login is never lifted early, on any
  account.

### Backend (MCProxy)

- The 50/24 h ledger cap applies only while `SubExp` reads `non-subscriber`, is missing or is
  empty (fail closed). Every login rewrites the stored tier, so a stale "subscriber" can never
  lift the cap on an account that is no longer one.
- A running cap or Count suspension on a subscriber is lifted on the next step; a refusal stays.
- `GET /api/qrz/status` returns `daily_cap: null` on a subscriber.

### Frontend (webapp)

- QRZ.com card: "Lookups (24 h)" reads "N (no daily limit)" on a paid subscription instead of
  "N / 50", and the state hint no longer mentions a daily limit there.

### Upgrade notes

- Nothing to do. A subscriber account that showed "Suspended" switches to active by itself within
  about a minute of the update.
- Reload the app once (the "Update available" banner) to see the new lookup counter.

## v2.1.3 (2026-10-04)

Completes the QRZ.com fix of v2.1.2: an account **with a QRZ.com subscription** could stay paused
after the update if its password had been entered again in the meantime. The settings card now
also shows whether the account is a paid subscription or a free one. Schema goes from 33 to 34
(one new column, added automatically at startup); `SYSTEM_EPOCH` stays at 5.

### Highlights

- **Subscriber accounts recover after the update, password re-entered or not.** v2.1.2 recognised
  the wrong pause by its error message, and entering the password again clears that message while
  the pause kept running. The proxy now records why a pause was set, so a subscriber account starts
  looking up names within about a minute of the update.
- **Paid or free at a glance.** Settings → QRZ.com Lookup shows "Paid subscription (until …)" or
  "Free account" instead of QRZ.com's raw value.
- **Limits unchanged:** at most 50 lookups per 24 hours and one request every 30 seconds, for
  every account. A free account still pauses when QRZ.com's own counter reaches 50; a pause after
  50 of the proxy's own lookups, or after QRZ.com refused the login, is never lifted early.

### Backend (MCProxy)

- Migration 34: `qrz_state.suspend_reason` (`cap`, `server_count`, `refused`), written with every
  suspension. The subscriber lift keys on it instead of on `last_error`. A suspension written by
  v2.1.1/v2.1.2 (no reason recorded) is lifted on a subscriber when its message names QRZ.com's
  counter, or when the message was cleared and the proxy's own lookups are under the cap.
- `GET /api/qrz/status` gains `account_tier` (`subscriber` / `free`).

### Frontend (webapp)

- QRZ.com card: "Account" row with paid subscription and expiry date, or free account.
- Test-only dependencies refreshed (`jsdom`'s `data-urls` 8.0.0).

### Upgrade notes

- Nothing to do. A subscriber account that still showed "Suspended" switches to active by itself
  within about a minute of the update.
- Reload the app once (the "Update available" banner) to see the new Account row.

## v2.1.2 (2026-10-04)

A fix for the QRZ.com lookup introduced in v2.1.1: on an account **with a QRZ.com subscription**,
lookups paused for 24 hours right after every login and never actually ran. Schema stays at 33 and
`SYSTEM_EPOCH` at 5.

### Highlights

- **QRZ.com lookups work on subscriber accounts.** v2.1.1 paused lookups whenever QRZ.com's own
  counter for the account reached 50. On a subscriber account that counter is not a daily count:
  one account reported 77,678 while QRZ.com's own account page showed a single lookup that day and
  an unlimited daily limit. The proxy therefore paused at every login, with no lookup made. The
  counter now only pauses lookups on free accounts, where it protects the free tier.
- **The proxy's own limits are unchanged for everyone:** at most 50 lookups per 24 hours and one
  request every 30 seconds.
- **No action needed after the update.** A pause that v2.1.1 set on a subscriber account because
  of that counter is lifted automatically and lookups start within a minute. A pause after 50 of
  the proxy's own lookups stays in place, as before.

### Backend (MCProxy)

- `qrz_service`: the QRZ.com `Count` gate applies only while `SubExp` reads `non-subscriber` or is
  missing (an unknown account type keeps the gate on). A running suspension recorded by that gate
  on an account known to be a subscriber is cleared at the next step.

### Frontend (webapp)

- Dependencies refreshed (`@lucide/vue` 1.52.0).

### Upgrade notes

- If the QRZ.com card showed "Suspended" with "QRZ reports … lookups in 24 h" on a subscriber
  account, it switches back to active by itself after the update.

## v2.1.1 (2026-10-04)

McApp now shows the first name and home town (QTH) of a station next to its callsign, looked up on
QRZ.com with your own account ([issue #14](https://github.com/DK5EN/McApp/issues/14), suggested by
dm3ks). The schema goes from 32 to 33 (three new tables, created automatically at startup);
`SYSTEM_EPOCH` stays at 5.

### Highlights

- **Names and QTH next to callsigns.** Chat bubbles and the station cards (Messages panel and
  Positions list) show the first name as a chip and the QTH with a 📍 pin. Names appear live as
  soon as a lookup finds them, without reloading. Callsigns without an entry look as before.
- **Set up in Settings → QRZ.com Lookup.** Enter your QRZ.com username and password; your browser's
  password manager can fill them in. A free QRZ.com account is enough: it delivers name, town and
  country. Two-factor login on the QRZ.com account does not affect this interface.
- **Gentle on your account.** At most 50 lookups per 24 hours and one request every 30 seconds.
  At 50 lookups — or when QRZ.com's own counter for your account reaches 50, for example because a
  logging program uses the same account — lookups pause for 24 hours. Errors back off with growing
  pauses, and a rejected password stops all attempts until you enter new credentials, so the
  account cannot be locked by retries. Chat partners are looked up first; names are refreshed after
  90 days, unknown callsigns are retried after 7 days.
- **The password stays on the proxy, encrypted.** The key is tied to this installation and to the
  Raspberry Pi's board: a copy of the database or of the SD card alone does not reveal it. It is
  never shown again and never appears in logs or stall reports.

### Backend (MCProxy)

- `qrz_service` runs the lookup loop with the limits above, following the QRZ.com XML
  specification's session and error rules (re-login when a session expires, 24 h pause on
  `Connection refused`). Each lookup is counted before its request goes out, so a failed request
  still counts against the daily cap.
- `secret_box`: AES-256-GCM under a key derived (HKDF) from `/var/lib/mcapp/secret.key` (created
  with the first credentials, mode 0600) and the board serial; the ciphertext is bound to the
  username.
- Migration 33: `callsign_info` (cache by base callsign), `qrz_lookups` (cap ledger), `qrz_state`.
- New API: `GET /api/qrz/status`, `PUT`/`DELETE /api/qrz/credentials`, `PUT /api/qrz/enabled`,
  `GET /api/callsign_info`; new SSE event `proxy:callsign_info` (full map on connect, one entry per
  new lookup). The password is write-only.
- Stall tracking never records the body of the credentials request and masks every `*password*`
  key. Without this, a sampled request would have stored the password in `stall_events`.
- Dependencies refreshed (`ast-serialize` 0.12.1).

### Frontend (webapp)

- New "QRZ.com Lookup" settings card: login form, status, lookups used today, next lookup, last
  error, enable switch and removal.
- Name chip and 📍 QTH in chat bubbles and station cards, fed live by `proxy:callsign_info` and kept
  in memory only.
- The client stall reporter drops the credentials request body and masks password keys.
- Dependencies refreshed (`@lucide/vue` 1.51.0, `rollup` 4.64.0, transitive patches).

### Upgrade notes

- Nothing changes until you enter QRZ.com credentials; without them the feature makes no requests.
- Moving the SD card to another Raspberry Pi means entering the QRZ.com password again: the stored
  one cannot be decrypted on a different board, by design.
- QRZ.com delivers the first-name field as registered; a club or repeater entry may read, for
  example, "REPEATER".
- Reload the app once (the "Update available" banner) to get the new display.

## v2.1.0 (2026-10-02)

McApp 2.1.0 is the release that matches MeshCom node firmware **v4.40a**. Scrolling up to read a
conversation no longer gets pulled back down by new messages, and a store node's `:sto` notice now
shows as "held by …" on your message instead of as a chat bubble. Schema stays at 32 and
`SYSTEM_EPOCH` at 5, so there is no migration and no bootstrap convergence.

### Highlights

- **Your reading position holds.** Reported by DJ8MEH on a tablet: after scrolling up to follow a
  discussion, every incoming message moved the view down again. Two causes, both fixed. Anything
  within 250 px of the bottom (8 to 12 text lines on a tablet) was scrolled to the newest message;
  the band is now 80 px. And while you read inside the newest messages, each new one removed the
  oldest bubble above you, which shifted the text under you. The chat now holds the visible
  messages in place as soon as you scroll up; a "Jump to latest" button appears once newer
  messages exist.
- **Live messages are followed again on a full store.** With 2000 messages held in the browser,
  every new message replaced an old one, the count stayed the same and auto-follow never fired.
  It now reacts to the newest message of the open conversation.
- **The RF Monitor holds its place too.** Scrolled up, live frames no longer remove rows above
  the one you are reading.
- **`:sto` becomes "held by …".** A store node that keeps your direct message for later delivery
  answers with a text like `DK5EN-98 :sto071 DJ8MEH-81`. Behind a node that forwards that text, it
  used to appear as an ordinary message from the store node. It is now matched to your message
  and shown as held by that station, the same state the binary `0x04` frame sets, and the text
  itself is hidden. A notice that matches nothing is hidden as well.

### Backend (MCProxy)

- `store_message` absorbs an inline `:stoNNN` notice: original sender equals the notice's
  destination, echo counter matches, the held destination must match when named, within 1 h. It
  writes `send_success`, rank `held`, a `held` ledger row and the same `msg_status` event as the
  `0x04` frame. Both arriving for the same holder count once.
- The notice row stays in the database and is excluded from history, paging, the initial burst
  and unread counts. It never appears among delivery receipts.
- `ack_predicate_vectors.json` v3 adds `is_sto`, shared with mc-chat and the webapp.
- Dependencies refreshed: `cryptography` 50.0.2, `fastapi` 0.142.2, `uvloop` 0.23.0 (also in the
  standalone BLE service lock).

### Frontend (webapp)

- The chat pins its render window when you scroll up, also after returning from another view.
  Your own send still jumps to the newest message, except while older history is loading.
- The `:sto` notice is hidden in every view and never lights an unread badge. On the direct
  internet feed, which bypasses the backend, it is matched locally. A held status never
  overwrites "acknowledged" or "not delivered", and a repeat keeps the first holder.
- Dependencies refreshed (transitive).

### Upgrade notes

- Matching node firmware: **v4.40a**. Store-and-forward status (`held`, `failed`) and the `:sto`
  handling above come from the firmware's store node; older nodes keep working, they just send
  fewer of these signals.
- Same code as the short-lived v2.0.19, whose GitHub release was removed; v2.1.0 replaces it.
- Nothing to configure. Reload the app once (the "Update available" banner) so the scroll fix
  takes effect. Older `:sto` texts disappear from history, but the messages they refer to are not
  marked held retroactively.

## v2.0.18 (2026-09-29)

Message details show the right acknowledgements again after a firmware message ID is reused, a
message you sent from another node and got relayed back is one bubble instead of two, and
retried direct messages are recognised on every path. Schema stays at 32 and `SYSTEM_EPOCH` at 5,
so there is no migration and no bootstrap convergence.

### Highlights

- **The right ACKs on the right message.** Firmware message IDs repeat after roughly a thousand
  frames from one node. An older message's "Acknowledged by" list used to show the stations that
  acknowledged the newer message that reused its ID. The list is now anchored on the message
  itself. The older message's own records are already gone by then, so it shows nothing rather
  than the wrong station. An acknowledgement without a sender no longer appears next to the same
  acknowledgement from a named station.
- **One bubble for your own relayed message.** A message you sent from another node and got back
  through the mesh arrived over Bluetooth with the relay as sender and over UDP with you as
  sender, so it appeared twice. The first station in the path is now always the sender; only
  relay positions drop your own callsign.
- **Retried direct messages count once on every path.** Scrolling back through history, the
  offline cache and the send outbox now use the same identity as live messages. A message the
  firmware resent up to three times no longer comes back as separate bubbles there, and a direct
  message you send is no longer always transmitted twice because its echo was not recognised.
- **"Echoed" and "seen on the internet" no longer depend on arrival order.** Your own message
  reads the same whether the node echo or the MeshCom server copy arrives first, and a message
  loaded by scrolling back is marked as echoed by your own node.
- **No beep for a retry of a message that was already pushed.** A resend of a direct message that
  reached you as a push while the app was closed no longer plays the foreground sound with no
  bubble behind it.

### Backend (MCProxy)

- `split_path` in the Bluetooth protocol keeps the first path component as `src`; only relay
  positions drop the own callsign.
- `GET /api/messages/{msg_id}/acks` takes an optional `?since=<ms>` (the message's own timestamp).
  The window is 60 s before to 4 h after it, or 168 h when a held record lies inside the narrow
  window. Without `since` the answer is unchanged, which is what an older webapp gets.
- Release tooling: the GitHub release body is the release's own section plus a footer link, the
  script refuses to start a release whose notes are not on top, and `uv.lock` versions follow the
  bump.
- Dependencies refreshed: `sse-starlette` 3.5.0, `librt` 0.16.0.

### Frontend (webapp)

- The ACK details send the message timestamp as `since`; a backend without the parameter ignores
  it.
- Message identity follows the dedup key on history paging, offline hydration and the outbox
  echo scan; an own message keeps its identity when a foreign one shares its raw ID.
- Echo and internet-sighting flags are set by the same rule on first insert and on duplicates.
- The "What's new" card on the Update page shows only its own release's section. Its Markdown
  sanitizer uses an explicit allowlist, and `marked` and `DOMPurify` load as separate chunks so an
  installed PWA stops downloading them again on every release.
- Dependencies refreshed (`typescript-eslint` 8.71.0, transitive).

### Upgrade notes

- Nothing to configure. A webapp from before this release works against this backend, and this
  webapp works against an older backend; only the ACK details fix needs both halves.

## v2.0.17 (2026-09-28)

The Update page shows what a release changes before you install it, McApp uses about 16 MB less
memory, and the single ✓ on your own messages now says which signal it rests on. Schema stays at
32 and `SYSTEM_EPOCH` at 5, so there is no migration and no bootstrap convergence.

### Highlights

- **Release notes on the Update page.** Next to the "Update to vX.Y.Z" button a "What's new" card
  shows these notes for the release that button installs. Long notes start collapsed. Links open
  in a new tab; images and any script in the notes are removed before display.
- **16 MB less memory.** Web Push no longer loads `aiohttp` and `requests` for one HTTP request
  per notification, and both services stop loading two web-server extras they never used.
  Measured on mcapp.local at the same uptime: 97 MB instead of 113 MB for the main service.
- **What the ✓ means.** Hover the single check on your own message: "sent" (your node or a gateway
  confirmed it), "seen on the internet" (the message came back from the MeshCom server), or
  "echoed by our own node". "Seen on the internet" used to be hidden behind the echo, and on a
  BLE-connected box it never showed at all. ✓✓ Delivered still means the addressee answered.

### Backend (MCProxy)

- Web Push is sent by `push_send.py`: the same encryption (`http_ece`) and signing (`py_vapid`)
  libraries as before, posted with `httpx`. Headers and signature were checked identical against
  the old sender; a live notification to an iPhone arrived. Subscriptions are still removed on
  401/403/404/410 only.
- An unreachable push service now logs one warning line per attempt instead of a full traceback.
- Both services depend on plain `uvicorn` plus `uvloop` and `httptools`, and run with WebSockets
  off. `websockets`, `watchfiles`, `pyyaml` and `python-dotenv` are no longer installed.
- The deploy health check probes `uvicorn`, `httptools` and `dbus_next`; it used to import
  `websockets`, which would have failed every deploy once that package was gone. A new test
  suite checks that every module the probe imports is installed.

### Frontend (webapp)

- Release notes card on the Update page (Markdown rendered through a sanitizer).
- `msg_www` is split: `msg_echo` for your own node's echo, `msg_www` only for a copy from the
  MeshCom server. Messages cached before this release are read as echoes, so they never claim an
  internet sighting they did not have.
- Dependencies refreshed (`browserslist` 4.29.2, `earcut` 3.2.4, transitive).

### Upgrade notes

- Nothing to configure. Existing push subscriptions keep working; no browser needs to subscribe
  again.
- A box on v2.0.16 or older updates from the old Update page, so it sees the notes card from the
  next release on.

## v2.0.16 (2026-09-28)

McApp copes with the new MeshCom firmware that resends every direct message on its own, and the
ACK details stop listing the same station twice. Schema stays at 32 and `SYSTEM_EPOCH` at 5, so
there is no migration and no bootstrap convergence. The shared dedup contract moves to v2.

### Highlights

- **Resent direct messages count once.** Firmware from 2026-09-28 (`v4.35t.09.28-neo`, DK5EN fork)
  resends every direct message up to three times, 40 s apart, until the addressee answers. Each
  resend changes two bits of the message ID. A node on this firmware filters the copies itself, but
  a node on older firmware (most of the fleet) passes each one on as a new message. McApp now
  recognises such a copy by the unchanged part of the ID plus the sender, so it stores one message,
  sends one push, shows one bubble, plays one sound and counts one unread. A resent `!command` no
  longer draws a second "Command throttled" reply over the air.
- **One line per station in the ACK details.** When the addressee confirmed a DM with a text ACK,
  the details listed "Acknowledged by DK5EN-1 via lora" and "Acknowledged by unknown station" for
  the same answer. The second line is gone.

Checked live on mcapp.local: a DM to an unreachable station went out as `1AE1E330`, was resent as
`1AE1E730`, `1AE1EB30` and `1AE1EF30`, and gave up after four minutes. McApp holds one message,
marked "not delivered", with every "heard by" entry on the original ID.

### Backend (MCProxy)

- `util.msg_core()` (mask `0xFFFFF3FF`, exactly 8 hex digits) and `msg_id_retry_variants()`. The
  core is never used without the sender, because the two masked bits are also part of the sender's
  node ID and would otherwise let two stations collide.
- Ingest dedup (in-memory claim and restart backstop) matches resent copies of a DM from the same
  sender. Groups, broadcasts and hashtags keep matching on the exact ID. The stored `msg_id` stays
  the value received.
- Command dedup keys on sender plus core; push dedup keys on resolved sender plus core
  (`dedup_contract.json` v2, synced from mc-chat).
- The "who acknowledged" list and the live `msg_status` event use the matched message's own ID. An
  ACK whose ID matches only a resent copy is looked up for our own sent messages only.
- A numeric `msg_id` or `dst` from Extern-UDP no longer aborts ingest or command routing.

### Frontend (webapp)

- Message dedup, the foreground notification sound and the contract tests use the v2 key; a
  relay path in the sender field no longer splits the BLE and UDP copy of one message.
- The ACK details merge an unattributed peer ACK into the named one. Gateway and node ACKs are
  unchanged, because an unattributed one there is usually a different station.
- Dependencies refreshed (transitive only, `ws` 8.22.0).

### Upgrade notes

- Nothing to configure. The change only shows behind a node on older firmware that relays
  another station's resent DMs; behind a node on the new firmware McApp never sees the copies.
- The IS1/SN1 registers from v2.0.15 have since been checked against a live node (DK5EN-98).

## v2.0.15 (2026-09-26)

A small release: McApp understands two new node registers, and the map no longer shows a
signal reading on the operator's own station. Schema stays at 32 and `SYSTEM_EPOCH` at 5, so
there is no migration, no bootstrap convergence and no contract version change.

### Highlights

- **Own station no longer shows a relay's signal.** When a relay repeats one of our own frames,
  the node hears it again over the air. McApp stored that reading on our own station, so the map
  popup for DK5EN-98 read "DL2JA-2: −118 dBm / −8 dB", a measurement of the relay shown as if it
  described us. Such a reading is now kept off our own station in the backend and the webapp. It
  still counts towards the signal chart of the relay link, because that link was really measured.
  The match is on the exact callsign, so other nodes of the same operator (DK5EN-1, DK5EN-90, …)
  keep their readings. A reading already stored is cleared once at startup; on mcapp.local that
  was the one row for DK5EN-98.
- **New node registers IS1 and SN1.** Newer firmware sends two extra registers: `IS1` after `I`
  (the firmware build date) and `SN1` after `SN` (the via setting). McApp used to drop both with a
  "Type not found!" warning. They are now passed to the webapp and cached. The node settings show
  the build date in the Identity card, and the Via card shows the node's real via setting instead
  of the last value typed in. Older firmware never sends them, and nothing waits for them.

### Backend (MCProxy)

- Own-echo gate in signal ingest: a frame originated by our own callsign writes neither
  `signal_log` nor the signal columns of our own `station_positions` row. The relay link's
  `signal_buckets` still accumulate. The own callsign reaches storage through the same path as
  every callsign change, including a live change after a node swap.
- `IS1` and `SN1` are dispatched, cached in both mcapp and `ble_service`, and replayed to new SSE
  clients. `--info` and `--nodeset` now answer with two frames and use the multi-part query
  delay. `/api/status` reports `node_fwver` and `node_build`, and a change of the node's via
  setting logs one INFO line.
- `../reference/ble-state-machine.md` rewritten for the current two-process BLE architecture.
- Dependencies refreshed (uvicorn 0.54.0), including the standalone `ble_service` lock.

### Frontend (webapp)

- The own station's position row never carries RSSI/SNR or a signal hop, for live frames, backend
  snapshots and the offline cache alike. A reading cached in the browser is cleared on the next
  load.
- Node settings: Identity "Build" row from `IS1` (`YYYY-MM-DD HH:MM:SS`, falling back to the old
  `FWDATE`); the Via card is driven by `SN1`, with the previous optimistic behaviour as fallback.
- Dependencies refreshed (vitest 5.0.2).

### Upgrade notes

- Nothing to configure. The build date and via state appear only once the node runs firmware that
  sends `IS1`/`SN1` (upstream `dev`, DK5EN fork builds from 2026-09-25). This has not yet been
  checked against a live node.

## v2.0.14 (2026-09-24)

The RF Monitor learns to read the node's own debug console, gets colour and icons, and passes
the BITV contrast check in both themes. The link check no longer depends on the node's Extern-UDP
being pointed at McApp. Schema stays at 32 and `SYSTEM_EPOCH` at 5, so there is no migration, no
bootstrap convergence and no contract version change.

### Highlights

- **DBG button: the node's debug console inside the RF Monitor.** A new **DBG** toggle, left of
  the MSG filter, connects McApp to the node's net console (TCP 2323). It switches on
  `--loradebug` and `--txcapture` and streams every console line into the monitor as its own
  highlighted row type. On stop, after 30 minutes, or when the service shuts down, the two
  switches go back to exactly the state they were in. Only a switch this session turned on is
  switched off, and the restore is only reported once the node's own `--info` confirms it. Tested
  on DK5EN-98: both switches went off → on → off, confirmed by the node, and the console showed a
  complete ping/pong exchange line by line. The console accepts one client at a time. While
  another client holds it (a meshlogger run, for example), DBG reports "console busy" instead of
  fighting for it.
- **Colour and icons in the monitor.** Each frame type (MSG / POS / TEL / ACK / SYS / DBG) and
  each path (UDP, BLE, LoRa, node, server) has its own colour. Every RSSI/SNR value gets Wi-Fi
  bars from the SNR (above −4 dB three bars, above −8 two, above −12 one, otherwise none), and
  every battery value gets a battery icon that turns amber at 33 % and red at 10 %.
- **Link check without Extern-UDP.** The ping now goes out over BLE whenever BLE is connected. A
  node with Extern-UDP switched off never reads the UDP socket, so the ping used to be silently
  dropped while the dialog still showed "ping sent". The node's BLE copy of the ping supplies
  its msg_id, and a pong counts whichever transport it arrives on. When no copy of the ping comes
  back, a pong is still matched through the node's own ID, which is built into every msg_id the
  node assigns. The firmware keeps the last step to itself for now. It shows a pong only on its
  own display and does not pass it on over BLE, so a node without Extern-UDP still times out
  until that firmware change lands. Measured 2026-09-24 on DK5EN-98 → DK5EN-1: McApp had the
  ping's id 2 s after sending, the pong reached the node 6 s after transmission (−71 dBm / 6 dB),
  and it went no further than the node's display.

### Backend (MCProxy)

- Node console bridge: `GET /api/monitor/console`, `POST /api/monitor/console/start` and
  `POST /api/monitor/console/stop` (`stop` returns immediately). Status changes go out as the SSE
  event `monitor:console`. Console lines are kept in their own ring buffer, so a busy console
  can never push radio frames out of the monitor's history. Flags whose restore could not be
  confirmed are listed in `pending_restore` and retried after 5, 30 and 60 seconds, and at the
  next session.
- Link check: the node's `I` register now supplies the node's ID. BLE frames are recognised under
  both of their transport labels (`ble` and `ble_remote`). A pong carrying the server flag still
  counts as reached over the internet, not over the air. A pong that arrives over BLE first is
  reported at once, and its signal values are filled in if the UDP copy follows within 2 s.
- Link check: a late answer to an earlier attempt, or a late signal copy for it, no longer ends
  the attempt currently in flight as a timeout. The late-answer case has been present since
  v2.0.13; the review before this release found it.
- Classifier v5 (pulled from mc-chat): a message that merely mentions _WebDesk_ is chat, not a
  software advert. The one-time reclassification runs at startup.
- Dependencies refreshed (starlette 1.7.0, ruff 0.16.9), including the standalone `ble_service`
  lock.

### Frontend (webapp)

- RF Monitor: coloured labels, battery and signal icons in rows, copies and the status bar, the
  DBG toggle, and DBG rows with syntax highlighting. Console text is always rendered as plain
  text, never as HTML.
- Accessibility (BITV / WCAG AA). The active filter chips measured 4.43:1 in light mode and
  now reach 6.02:1. Filtered rows used to be dimmed down to 2.15:1 (light) and 2.37:1 (dark).
  They now keep full contrast and are marked with a warning-coloured stripe. A new test checks
  every monitor colour pair in all three theme blocks: at least 4.5:1 for text, 3:1 for icons.
- Dependencies refreshed (Vite 8.3.1, MapLibre GL 6.11.2, Lucide 1.48.0). TypeScript stays on 6.

### Upgrade notes

- If the node's console is password-protected, set `NODE_CONSOLE_PASSWORD` in
  `/etc/mcapp/config.json`. The console host is the existing `MESHCOM_IOT_TARGET`. Without a
  password nothing needs to be configured.
- The link check needs one of two things to show a pong: Extern-UDP pointed at McApp (works as
  before), or a firmware that forwards a pong addressed to the node over BLE (not released yet).

## v2.0.13 (2026-09-23)

One new view and one reported bug. The RF Monitor shows every frame the node hears or sends,
including the ones the normal views deliberately hide. Separately, a message the operator sent
could vanish from their own chat when it tripped their own spam filter. Schema stays at 32 and
`SYSTEM_EPOCH` at 5, so there is no migration, no bootstrap convergence and no contract version
change.

### Highlights

- **RF Monitor: a live, interpreted view of the wire.** A new **Monitor** entry in the navigation
  opens a terminal-style view with one line per frame. Each line shows the time, the kind
  (MSG / POS / TEL / ACK / SYS), RX or TX, how the frame reached the backend (UDP, BLE, or sent
  from the app), where it came from on the mesh (LoRa, node, UDP gateway), the sender, the via
  path, the destination, the payload, RSSI/SNR and the msg_id. Frames the chat and map views
  filter out are shown too, dimmed, with the reason (blocklist, link check, command echo, ...).
  The same frame arriving several times (UDP and BLE copies, several relays, an app send and the
  node's echo of it) collapses into one line with a copy count, and it expands to show each copy.
  The monitor collects from app start, whatever view is open, and fills its scrollback from the
  backend on load and after a reconnect. In its first 15 minutes on the production node it captured
  131 frames with no gaps in the sequence numbers, and its message lines matched the stored
  messages one for one.
- **Your own messages no longer disappear behind your own filters.** Sending a message that the
  classifier took for spam made it vanish from the conversation it was sent to, with no feedback:
  it looked like a failed send. On 2026-09-21 an ordinary message mentioning _WebDesk_ in group 262
  was hidden as a software advert. A message from the operator's own callsign (any SSID, so
  DK5EN-14 counts as own traffic on a DK5EN-98 node) is now exempt from every display filter: the
  spam classifier, the blocked-texts list and the callsign blocklist. Protocol frames stay filtered
  for own traffic too: duplicates, `{ping}`/`{pong}`, bare acks and `:ackNNN`.

### Backend (MCProxy)

- New in-memory frame ring (2000 frames per process, not persisted) that records every frame
  received over UDP or BLE and every send attempt. It is broadcast live as the SSE event
  `wire:frame` and served with paging at `GET /api/monitor/frames`.
- Whether a frame is shown or dropped is decided by one function, shared by the live message
  stream and the monitor, so the monitor can never disagree with what the app actually displays.
  The live stream's own behaviour is unchanged.
- Dependencies refreshed. The `multidict` hold from v2.0.12 is lifted: 6.9.1 has since been
  re-published with a source distribution and Python 3.13 wheels, and it was confirmed to install
  on the production node's Python 3.13 (aarch64) before it was taken.
- The standalone `ble_service` lock is regenerated. It now records the `uvicorn>=0.53.0` requirement
  that the pyproject already carried.

### Frontend (webapp)

- New `/monitor` view with a status bar showing the own node's state and an expand-all / collapse-all
  toggle. It follows the app theme.
- The own-message exemption sits above the shared filter functions, not inside them, so the
  cross-repo vector files that pin those functions are unchanged. Unread counting is also
  unchanged: it has always excluded own traffic.
- Against a backend that does not provide the monitor stream, the view falls back to tapping
  the normal message stream, with live frames only.
- Dependencies refreshed (MapLibre GL 6.11.0).

### Upgrade notes

- Nothing to do. No schema migration, no system convergence, no contract version change.
- The monitor's backend history lives in memory only. It starts empty after every service restart
  or update, and fills from live traffic.
- Other stations' ordinary messages that merely mention _WebDesk_ are still classified as software
  adverts. This release fixes only the operator's own messages; a narrower classifier rule is
  not part of it.

## v2.0.12 (2026-09-21)

One reported bug, with a root cause that reaches further than the symptom: the firmware message id
a node stamps on every frame it originates is not unique over time, and the backend was treating it
as though it were. Schema stays at 32 and `SYSTEM_EPOCH` at 5 — no migration, no bootstrap
convergence, no contract change.

### Highlights

- **A group broadcast reported "Acknowledged by OE5HWN-12" — a station that cannot acknowledge a
  group message.** The details popover was showing the acknowledgements of a completely different
  message: a direct message sent 24 hours and 45 minutes earlier that happened to carry the same
  `msg_id`. A firmware message id is the node's address in the upper 22 bits plus a counter in the
  lower 10, and that counter wraps at 999 — so every node reuses its ids roughly every 1000 frames
  it originates. On the production node that measured as a **median of 24.8 hours** between
  reuses (shortest 24.75 h, longest 499 h), and 13 of 85 ids in the acknowledgement ledger already
  matched more than one message. Every acknowledgement is now bound to a message sent within the
  last **4 hours**, which sits about six times below the measured reuse gap and far above any real
  acknowledgement latency.
- **The same collision was also losing acknowledgements.** Because the ledger is keyed on the
  message id alone, the previous owner of a reused counter was still occupying the key and the new
  message's acknowledgements were silently discarded as duplicates. The broadcast above did not
  merely display the wrong four — it lost all three of its own.
- **A peer acknowledgement that arrives as text now shows who sent it.** The `:ackNNN` reply — the
  only form of "the addressee answered" that exists on the UDP path and in the mock backend, which
  have no binary acknowledgement frame at all — set the delivered tick but recorded nothing, so the
  popover read "✓✓ Delivered" with an empty attribution.

### Backend (MCProxy)

- One clamped lookup now resolves which message an acknowledgement belongs to, shared by the
  transport flag, the delivered flag, the store-and-forward state and the attribution ledger, so
  they can no longer land on different messages for the same frame.
- A message a store-and-forward node is holding keeps the long 168-hour window, unchanged: such a
  message is legitimately acknowledged days later, and clamping it to 4 hours would strand it as
  "held" forever.
- Stale ledger entries under a reused id are evicted as the new acknowledgement is recorded, and
  the read path applies the same window — so entries written before this release are no longer
  displayed against a later message that reused the id.
- Inline `:ackNNN` acknowledgements are recorded with the answering station and the transport they
  arrived on. The event the app receives live is deliberately unchanged.
- Dependencies refreshed. `multidict` is held at 6.9.0: the 6.9.1 release ships wheels for Python
  3.11 only and no source distribution, so it cannot install on the node's Python 3.13.

### Frontend (webapp)

- Dependencies refreshed; no functional change.

### Upgrade notes

- Nothing to do. No schema migration, no system convergence, no contract version change.
- Acknowledgement attribution recorded **before** this release can still be wrong for a message id
  that was reused before the fix shipped, in the narrow case where the newer message never received
  an acknowledgement of its own — there is nothing newer to correct the display against. On the
  production node this affects three day-old messages. Everything from this release onward is
  correct, and the entries expire with the normal 8-day acknowledgement retention.

## v2.0.11 (2026-09-20)

Two reported bugs fixed — an unread badge that could never be cleared, and a plain link in a
group being hidden as an advert — plus push notifications for `@`-mentions and two ingest-path
performance fixes. Schema stays at 32 and `SYSTEM_EPOCH` at 5, so no migration and no bootstrap
convergence. **The push contract moves to v11**: see the upgrade notes.

### Highlights

- **A red `+1` that no amount of reading could clear.** If the newest message in a conversation
  was one the app hides — a spam-filtered category, or a blocked text — the server still counted
  it as unread, while the client never drew it. The read mark only advances over messages that
  are actually rendered, so nothing the operator could do would clear that badge. Group `20` on
  the production node sat at `+1` from 20:28 one evening with no way out. The server now applies
  the same "would the app show this?" test the app itself applies, so `unread` means "unread
  **and** visible to you". Message totals are unchanged on purpose — a hidden message still
  belongs to its conversation.
- **A bare link is no longer treated as an advert.** Classifier rule 42 labelled any message
  consisting of nothing but a URL as `node_advert`, which is a hidden category for most
  operators. That is how HB9VQQ's plain link in group `20` disappeared, while his link-plus-text
  message in the same thread scored a full 1.0. Shape alone is not evidence of an advert;
  repetition is, and that detection is untouched — decorated adverts (HTML markup, emoji plus
  URL) are still caught. A bare link keeps its `has_url` tag and its low information score, so it
  can still be filtered by score if you want it gone.
- **`@`-mentions now raise a push notification** wherever they appear — in a group, in a
  broadcast, not only in a direct message. Off by default; enable it in the notification
  settings.

### Backend (MCProxy)

- `unread` excludes messages the client suppresses, via a server-side mirror of the app's own
  spam-filter and blocked-text predicate. The two implementations are held to one shared,
  checksum-pinned corpus so they cannot drift apart silently.
- Classifier rule 42 now assigns `other` instead of `node_advert` for a URL-only message.
- **A seed-rule change now reaches messages already in the database.** Rule edits were applied to
  the rule table but never bumped the classifier version, so stored rows kept their old category
  indefinitely. Startup now bumps it when a rule actually changed, which triggers the one-time
  backfill — see the upgrade notes.
- `@`-mention push eligibility, independent of the destination (push contract v11).
- `ALL` and `TIME` are recognised as non-person destinations rather than being mistaken for
  direct-message partners.
- The bare APRS `ack%04i` frame is hidden from history and conversation summaries — it addresses
  a gateway, carries nothing a client can match, and was only ever noise on screen.
- Two event-loop fixes: mheard chart building moved off the loop, and an unattributed `loop_lag`
  record now explains its own missing attribution instead of looking like a bug.
- `DJ4XI-12` removed from the curated blocklist.

### Frontend (webapp)

- The three local unread counters — live arrivals, the optimistic recount when a conversation is
  marked read, and the sidebar fallback — now skip spam-filtered messages, matching the server.
  Conversation totals stay unfiltered, as on the server.
- Push notifications for `@`-mentions, with a settings toggle.
- `ALL` and `TIME` treated as conversation keys, not partners.
- A digit-less service alias (for example `WLNK-1`) can anchor a third-party pair key.
- The bare APRS ack is hidden in every chat branch, matching the backend.

### Upgrade notes

- **No migration.** Schema stays at 32, `SYSTEM_EPOCH` stays at 5.
- **First start runs a one-time classifier backfill.** Because rule 42 changed, the classifier
  version bumps and every stored message is re-categorised once, as a batched background job. On
  the production Pi Zero 2 W this took a few minutes for ~20 000 rows, with the service answering
  normally throughout. It runs once per version and is skipped on every later restart.
- **Messages that were hidden as `node_advert` because they are bare links will reappear** after
  that backfill. That is the fix, not a regression: they are ordinary chat and were never
  adverts.
- **Push contract v11 adds a `mentions` field to the subscription filter**, defaulting to
  `false`. A subscribe request replaces the stored filter wholesale, so a client that does not
  send the field leaves mentions off — existing subscriptions keep working unchanged and nobody
  needs to re-subscribe. Turn it on in the notification settings.
- **A badge that clears itself moments after a hidden message arrives is expected.** Live
  broadcasts do not carry classification, so a hidden message briefly counts on the client until
  it is drawn and read. The server's count is correct throughout.

## v2.0.10 (2026-09-19)

Stall-tracking follow-up, bootstrap network safety after the 2026-09-18 WiFi outage, and two
reported bugs fixed: stuck unread badges (#11) and the update banner that would not clear on
Safari. Schema stays at 32 and the push contract at v10, so no migration and no client
re-subscribe. **`SYSTEM_EPOCH` moves to 5** — see the upgrade notes.

### Highlights

- **The ingest stalls were fsync, not slow queries.** v2.0.8's first stall data showed
  `handler` rows at 0.5-1.25 s. The cause was never the query plans (every ingest-path query is
  an indexed search, under 1 ms on the live DB) but the WAL: closing the last connection to a
  WAL database checkpoints it and deletes it, costing a DB-file fsync on every write —
  **23.7 ms against 0.2 ms on a persistent connection**, measured on the Pi's ext4 root. Writes
  now go through one persistent connection.
- **A bootstrap run can no longer take the box off the network.** On 2026-09-18 the in-session
  `apt-get upgrade` replaced wpasupplicant with Raspberry Pi's build, whose SAE advertisement
  makes NetworkManager force WPA3 for every `wpa-psk` profile — which the Zero 2 W's
  brcmfmac43436 never completes against a WPA2/WPA3 transition-mode AP. The box was unreachable
  until it was recovered locally. wpasupplicant and network-manager are now held for the apt
  phase and reported as deferred, wpasupplicant is pinned to Debian's build, apt runs under
  `systemd-run` so a dropped SSH session cannot interrupt dpkg, the run is mirrored to
  `/var/lib/mcapp/bootstrap.log`, and the default route is verified before the run continues.
- **Messages from a station like `WLNK-1` stayed marked unread** no matter how often they were
  read (#11, HB9VQQ). Reported as cosmetic; it was permanent — the state could not clear itself.

### Backend (MCProxy)

- Persistent SQLite writer connection, SSE serialisation for the mheard register moved off the
  event loop, and `handler` stall sampling reduced to 1-in-500 now that the baseline exists.
- Bootstrap network safety, system epoch 5: `hold_network_packages` +
  `report_deferred_network_upgrades`, `configure_wpasupplicant_pin`, `run_apt_detached`,
  `start_bootstrap_log`, `verify_link_state`, and a persistent 16 MB journal on
  `/var/lib/mcapp/journal` — the box previously kept no on-disk log of its own outage.
- Extern-UDP text frames now carry `hw_id`, `lora_mod` and `max_hop` (firmware handover
  2026-09-16). Normalised at the ingress choke point; an older node omits them and the proxy
  stores NULL, so nothing needs a firmware update.
- `POST /api/read_cursor` normalises a bare sidebar key to its conversation key, and a one-shot
  startup pass repairs cursor rows a previous version wrote under the wrong key. The repair is
  inert on a healthy box — it rewrote 0 of mcapp.local's 144 rows.

### Frontend (webapp)

- A DM partner whose callsign has no digit once the SSID is stripped — a service or gateway
  alias such as Winlink's `WLNK-1` — was rejected by a plausibility check on the way back to the
  server key, so the read cursor was stored against a conversation that did not exist and the
  badge relit on every reload. Marking read then became a no-op forever, which is why it never
  cleared.
- The "Update available" banner could persist on Safari after the update had installed: the
  service worker now answers a build-id handshake instead of the page hashing `sw.js`, and a
  waiting worker is judged against the page's own build when the active one does not answer.

### Upgrade notes

- **`SYSTEM_EPOCH` 4 → 5.** The Update page's runner converges the newly deployed slot
  automatically; a box updated by an older runner is self-healed by the converge watchdog. To
  force it by hand: `sudo ~/bootstrap/mcapp.sh --converge`. The wpasupplicant pin is applied
  here, and any network-package upgrade it defers is printed with the command to run it
  deliberately, on a box you can reach physically.
- No schema migration (still 32) and no push-contract change (still v10) — existing web-push
  subscriptions keep working and no client needs to re-subscribe.
- The read-cursor repair runs once at first startup on the new version and marks itself done.
  If a conversation was stuck unread, it clears after that restart plus one reload.

## v2.0.9 (2026-09-18)

Hotfix for GitHub issue #10 (HB9VQQ): with v2.0.8 a McApp opened over **plain `http://`** could
not send messages ("Sending..." never resolved), the Bluetooth device scan found nothing, and the
Gateway Availability and Device Time cards showed `crypto.randomUUID is not a function`. No
backend change; the fix is in the webapp. Schema and push contract unchanged.

### Highlights

- **Every API call failed in an insecure context.** The v2.0.8 stall reporter minted its
  `X-Request-Id` / `X-Session-Id` with `crypto.randomUUID`, which browsers expose only over HTTPS
  or `localhost`. Over `http://mcapp.local` (the default for anyone who has not installed the
  Caddy certificate) the call threw before `fetch()` ran, so every request through the API wrapper
  and `/api/send` rejected as a network error. Incoming SSE traffic was unaffected, which is why it
  looked like a send-only problem. Reproduced on mcapp.local over port 80.
- **Fix:** `randomUuid()` prefers `crypto.randomUUID` and falls back to a v4 UUID built from
  `crypto.getRandomValues`, which insecure contexts do have. A regression test deletes
  `crypto.randomUUID` and fails on the v2.0.8 code with the reported error.

### Backend (MCProxy)

- No functional change. Dependencies were already current (idna 3.20, ruff 0.16.8).

### Frontend (webapp)

- `src/utils/uuid.ts` with the fallback; used by the stall reporter and the two outbox ids in the
  send queue (the only pre-2.0.8 use, offline path only).

### Upgrade notes

- No migration, no reboot. Reload the webapp past the service worker ("Update available") to get
  the fixed bundle.
- Not soaked as a dev pre-release: a one-file frontend hotfix promoted directly, by operator
  decision.

## v2.0.8 (2026-09-16)

Operations release. Every stall between the webapp and the API is now recorded with the data
needed to reproduce it, the first 14 hours of that data were turned into fixes, the Pi Zero's
memory budget was reclaimed from a CMA reservation, store-and-forward DM delivery states are
rendered, and the message detail popover stops inventing facts. Schema **v30 → v32**. Push
contract **v9 → v10**. System epoch **2 → 4** (boot memory settings and the Caddy memory
drop-in; the converge watchdog applies them, the boot settings need one reboot).

### Highlights

- **Stall tracking.** Server ASGI middleware, the webapp's fetch wrapper, the SSE answer path,
  every router handler, an event-loop lag watchdog and the thread-pool queue all record stalls
  into `stall_events`, correlated by `X-Request-Id`, with a 1-in-50 baseline sample.
  `GET /api/stalls` and `/api/stalls/summary` are the read surfaces;
  `scripts/replay_stall.py --id N` re-issues a recorded request. `loop_lag` rows carry the
  blocking stack. Thresholds live under `stalls` in `config.json`.
- **Ingest stalls fixed at the root.** The 0.5-1.25 s `store_message` stalls seen in the first
  data were not many DB calls (a message makes 2-6) but the WAL fsync every commit does on the
  SD card at `synchronous=FULL`: 15 ms typical, 1.7 s outliers, measured on the box. `db_write`
  runs at `synchronous=NORMAL` now (crash-safe in WAL mode; the last transactions can be lost on
  power loss). Under the fix: one ingest stall in 55 minutes where there were four per hour.
- **Weather route no longer blocks.** A stale cached result is served immediately and refreshed
  in one background thread; an unchanged GPS re-announcement from the node no longer throws the
  cache away; `timezonefinder` is warmed 30 s after startup instead of on the first request
  (3.9 s). The sperrliste refresh no longer builds its TLS trust store on the event loop
  (0.8 s every 15 min).
- **Memory footprint (backlog B4).** `gpu_mem=16`, the KMS overlay's CMA pool shrunk from
  256 MB to 64 MB, audio off, `MALLOC_ARENA_MAX=2` with a direct venv `ExecStart`, journald
  `RuntimeMaxUse=8M`, Caddy `GOMEMLIMIT=48MiB`, the `unattended-upgrades` shutdown hook
  disabled (its timers keep running). After the reboot: MemTotal 415 → 473 MB.
- **Store-and-forward DM status.** `0x03 failed` / `0x04 held` ack frames are ranked
  (`sent/node/gateway < held < failed < acked`) in the UPDATE's own WHERE clause, so
  out-of-order acks are race-proof, and the webapp renders held / failed. `:sto` text stays
  visible in history and push-silent.
- **ACK attribution corrected.** The inline `:ackNNN` match requires the ack's addressing and a
  one-hour window (168 h for a message already `held`); a bare counter match had marked an
  unrelated DM ✓✓ Delivered.
- **Message detail popover.** The firmware's `rssi=0/snr=0` "no RF reception" sentinel is no
  longer stored on `messages` rows nor rendered as a `Signal`; `Hardware` and `Firmware` are
  separate rows; the `MOD 8` token is gone; the live path merges the complementary UDP and BLE
  copies of one frame the way the database already did, so `Hardware` no longer appears only
  after a reload. A message that reaches the node only over Extern-UDP still has no hardware
  id: that needs a firmware change (handover written).

### Backend (MCProxy)

- Migration 31 (store-forward ledger) and 32 (`stall_events`).
- `StallMiddleware` is pure ASGI, outermost after CORS, passes `/events*`, `/update-stream`
  and `/health` through untouched; the recorder writes on its own thread and never uses the
  shared executor; the counting executor is installed before the first `to_thread`.
- Bootstrap: boot memory settings written idempotently under a marker pair in `config.txt`,
  `cmdline.txt` kept to one line, `reboot-required` marker set and cleared once live; Caddy
  memory limit as a systemd drop-in (the box runs the distro unit).
- Extern-UDP `{"type":"ack"}` datagrams are claimed before the non-chat log.
- Dependencies: uvicorn 0.53, urllib3 2.8, yarl 1.25; `ble_service/uv.lock` regenerated.

### Frontend (webapp)

- Stall reporter: every API call timed, stalls uploaded to `POST /api/stalls/client`; a
  hidden-tab SSE heartbeat timeout (iOS background suspension) is a `sample`, not `critical`.
- Store-and-forward delivery status rendering; message detail popover fixes and the
  live-duplicate merge (above); MapSearch model fix; `@lucide/vue` 1.45.
- `@lucide/vue` and transitive pins refreshed with `npm update`.

### Upgrade notes

- Migrations 31 and 32 run at first start; both are additive.
- The system epoch converge writes the boot memory settings and sets
  `/var/lib/mcapp/reboot-required`; **reboot the Pi once** after the update to get the CMA and
  `gpu_mem` change. Nothing breaks before the reboot.
- `synchronous=NORMAL` trades the durability of the last few transactions on power loss for
  the removal of a per-commit fsync. The database file cannot be corrupted by it.
- Soak: v2.0.8-dev.4 ran 55 minutes and dev.5 (the last two performance fixes) minutes on
  mcapp.local before this promotion — shorter than the usual soak, by operator decision.

## v2.0.7 (2026-09-11)

Small patch release: the APRS position parser now hands the free-text comment and the node name
to the frontend as separate fields instead of leaving them buried in the raw payload, and the
dependency set of both repos is refreshed. No schema change (stays at **v30**). Push contract
stays at **v9**. No frontend code changes.

### Highlights

- **Position beacons carry a comment and a node name.** An APRS position payload such as
  `!4814.73N\\01122.16E-#DM6CS-10/B=085/A=001621/...` holds two distinct pieces of free text
  between the symbol and the first telemetry token. They are split now: everything after the
  last `#` is the node's own name (`DM6CS-10` above), everything before it the operator's
  comment. Both keys are always present in the SSE frame — an empty string where the sender
  supplied nothing — so a client never has to probe for them. They are deliberately **not**
  persisted to `station_positions`: they describe the beacon, and the next beacon replaces them.

### Backend (MCProxy)

- `parse_aprs_position` returns `comment` and `name`; the comment region ends at the first
  `/X=` telemetry token. Both flow through `transform_pos` into the position SSE frame.
- `timezonefinder` 8.3.0 → 9.0.0 (with `timezonefinder-data` 1.2026.3 → 3.2026.3.post1). The
  single call site is `/api/timezone`; the `timezone_at(lat=, lng=)` contract is unchanged and
  was re-checked against live coordinates.
- `ble_service/uv.lock` regenerated; dependency specifiers unchanged.

### Frontend (webapp)

- No changes beyond the version bump. `npm update` moved no pins.

### Upgrade notes

- Nothing to do. No migration runs, no configuration changes, no client action required.
- The new `comment` / `name` keys are additive on the position frame; a client that ignores
  them is unaffected.

## v2.0.6 (2026-09-11)

Patch release in two parts: the BLE position parser is aligned with the firmware's published
APRS key contract (`MeshCom-Firmware docs/architecture/11-wire-format.md` §1.8), and the
update runner's rollback is replaced by explicit slot activation after the rollback path was
found to restore a stale database. No schema change (stays at **v30**). Push contract stays at
**v9**.

### Highlights

- **Neighbour counts from position beacons are stored again.** The firmware writes the MHeard
  count as `/N12`, without an `=`, and the extension parser only matched `key=value`, so every
  position frame lost it. It is parsed now, under the same field the MHeard register already
  uses.

- **Telemetry frames are telemetry, not chat.** The firmware sends `T#` telemetry as a text
  frame to group 100001 behind a 9-character padded callsign; the dispatcher only looked for
  `T#` on position frames, so every telemetry frame was stored as a chat message. It is routed
  to the telemetry path now, and the trailing digital-input bit string is kept.

- **Node QNH is stored.** It was parsed and dropped since the node-side QNH was unreliable;
  firmware 4.35s/t (item 174) gave the barometric reference a plausibility gate and a re-latch,
  so a plausible value (850..1100 hPa) is now stored in `telemetry.qnh` and
  `station_positions.qnh`. Wrong-unit values still store NULL and derive no QFE. Rows written
  before this release stay NULL.

- **Digital inputs, bus voltage and current are typed.** `/D=` (an 8-character MCP23017 bit
  string) was coerced to a float; `/U=` and `/I=` (INA226) landed untyped. They are `din`,
  `vbus` and `vcurrent` now; `/F=` (pressure altitude), `/V=` (sensor-block version) and `/Y=`
  stay in `extras` on purpose.

- **Slot activation replaces rollback, and never touches the database.** The runner's rollback
  overwrote the live `messages.db` with a snapshot taken when that slot was last left, which on
  mcapp.local was 4 days to 3 weeks old, and it never re-staged the webapp bundle or restarted
  `mcapp-ble`. The new `activate` mode swaps the symlink, stages the slot's webapp, restarts
  lighttpd, mcapp and mcapp-ble, and runs the health checks. The Update page shows an Activate
  button per populated slot; the confirm dialog names the exact slot and version.

- **No `--ackinfo` bubble after every reconnect.** The BLE service's automatic `--ackinfo on`
  was answered by the node and echoed into the live SSE stream; storage and push already dropped
  it, the broadcast did not. Only the exact auto-command echoes are dropped.

- **Own messages show who heard them.** A radio badge with the number of distinct RF stations
  that heard the message and a cloud once a gateway acked it, both live from `msg:status`.

- **WiFi TX power offers only what the firmware accepts.** 2..20 dBm; the "Max" option cited a
  handler that no longer exists and left the node at chip default while the UI said Max.
  Out-of-range stored values render as a disabled placeholder.

### Documentation

- `../reference/MeshCom-ACK.md`: hop mask 0x0F, status 0x02 peer ACK, 13-byte BLE ACK.
- `CLAUDE.md`, `hey_path.py`: the MHeard `SRC`/`GW`/`PP` keys were reverted upstream on
  2026-08-28; the parser stays, inert.
- `2026-09-11_1200-aprs-key-contract-adoption.md`: which of the 17 firmware keys MCProxy
  types, and why the rest stay in `extras`.

### Verification

ruff, ruff format, mypy --strict and the startup test runner clean; `ble_protocol` 212 cases
(16 new), `telemetry_reconcile` 62, `query` with six new QNH cases. Slot activation verified
live on mcapp.local under v2.0.6-dev.1.

## v2.0.5 (2026-09-10)

Patch release from a three-way audit of the BLE protocol against the firmware source and the
official mobile app. Fixes what the proxy was throwing away or mangling on the BLE link,
makes a duplicate transport copy enrich a message instead of being discarded, shows the
frame facts in the message popover, and refreshes dependencies. No schema change (stays at
**v30**). Push contract **v7 → v9**.

### Highlights

- **Messages received while the BLE link was down now carry their real time.** The node
  appends its own reception clock to every BLE frame and buffers up to 20 text frames while no
  phone is attached. The proxy discarded that clock and stamped arrival time, so after a BLE
  outage the whole backlog landed on the reconnect second, breaking ordering, unread cursors and
  the dedup window. The trailer is now decoded (big-endian, range-checked, arrival time as
  fallback) and used as the stored timestamp.

- **One message, one row, both halves.** The same inbound message reaches the proxy twice, as
  an Extern-UDP datagram and as the BLE frame, 40-170 ms apart, and the two copies carry
  complementary data: UDP has RSSI/SNR, BLE has hardware type, modulation, hop budget, flag
  bits and checksum result. The dedup gate kept the first copy and dropped the second whole, so
  every stored message lacked one half (one week on mcapp.local: 827 BLE-won rows without
  RSSI, 1230 UDP-won rows without hardware fields). The second copy now fills the winning row's
  empty columns and contributes its signal to the station record. Rows written before this
  release stay as they were.

- **No more phantom notifications after a reconnect.** Two classes of frame reached Web Push
  that no conversation view ever shows: the firmware's replies to `--` commands (`--ackinfo
on` after every reconnect, `--wrong command` for a typo) and catch-up replays flagged by the
  node's `app_offline` bit. Both are excluded now, in the shared push contract, so mc-chat and
  the browser's foreground sound behave the same.

- **Two chat messages sent quickly no longer lose the first.** The firmware drains its BLE
  receive queue into a single buffer once per main-loop pass, so two text writes in one pass
  keep only the last, silently. The BLE service now spaces consecutive text writes by 300 ms.
  Binary config frames are not delayed.

- **A failed BLE send is reported like a failed UDP send.** The bubble no longer stays on
  "Sending..." forever when the link is down or the BLE service refuses the frame.

- **The message popover shows the frame.** Path (via server, mesh, track, replayed offline),
  max hops, hardware type, modulation, firmware and signal, each only when the frame carried
  it. The path flags are decoded from a field history rows already have, so old messages show
  them too.

### Backend (MCProxy)

- **[fix]** BLE frame trailer decoded as the node's reception timestamp (`node_rx_ts_ms`);
  footer struct reduced to its eight real fields, FCS coverage unchanged.
- **[fix]** Byte-5 flag bits decoded as `msg_server`, `msg_track`, `app_offline`, `mesh`
  alongside the unchanged `mesh_info`; ACK frames untouched.
- **[fix]** Duplicate transport copies enrich the stored row (NULL columns only, never an
  overwrite) and feed their signal to `signal_log`; the losing concurrent copy re-checks for
  the winner's row for at most 200 ms.
- **[fix]** Web Push excludes command replies from the `response` pseudo-callsign (contract
  v8) and frames with `app_offline` true (contract v9). Contract subtree synced from mc-chat,
  corpus hash re-pinned.
- **[fix]** `0xA0` text writes to the node are spaced by `A0_MIN_GAP_S = 0.3`; marker reset
  on connect and disconnect.
- **[fix]** Command replies over the 140-byte chunk budget are split on encoded length, never
  by character count; a multi-byte weather reply could exceed the firmware's 160-byte limit
  and vanish without feedback.
- **[fix]** `_send_via_ble` publishes the error toast and the per-message `send_failed` status
  on a `False` return, an exception, or a missing client.
- **[fix]** Inbound text that is not valid UTF-8 is re-read as CP1252 instead of dropping the
  character; one charset filter (Unicode category blacklist) on both transports.
- **[docs]** `2026-09-10_1900-ble-protocol-parity-audit.md`: the full audit with every
  finding, its evidence in all three code bases, and the ones that did not survive
  verification. CLAUDE.md corrected: the MHeard `SRC`/`GW`/`PP` fields were reverted upstream
  on 2026-08-28; the parser is retained and inert.
- **[chore]** Dependencies: multidict 6.8.0, numpy 2.5.3, ruff 0.16.7, websockets 17.1
  (standalone BLE service lock).

### Frontend (webapp)

- **[feat]** Message detail popover: Path, Max hops, Hardware, Signal rows. `processMessage`
  now copies firmware, RSSI, SNR and `app_offline` onto chat messages.
- **[fix]** Push contract re-synced to v9; the foreground-sound predicate mirrors the command
  reply and `app_offline` exclusions.
- **[chore]** npm update (45 packages). `@lucide/vue` pinned at 1.41.0: 1.44.0 ships type
  declarations that make every icon reference an unsafe-assignment lint error.

### Upgrade notes

- No schema migration. The enrichment only affects rows written from this release on.
- BLE-only boxes: chat rows now get the node's timestamp instead of arrival time. A node
  whose clock is unsynced (before the proxy's time sync after a reboot) falls back to arrival
  time; the accepted range is 2024-02-01 to 60 s in the future.
- Accepted as-is: the webapp's `--` command pass-through to the node remains unbounded (audit
  item TX-01).

## v2.0.4 (2026-09-06)

Patch release. Replaces the unread-badge bookkeeping with **server-side read cursors**, so the
sidebar badges and the PWA app-icon badge finally agree across devices and stop drifting, and
closes an **ingest race** that had been storing most mesh messages twice. Also refreshes
dependencies. Schema **v29 → v30**.

### Highlights

- **Unread badges are now a server fact, not a per-browser guess.** Until now each client
  remembered "the conversation had N messages when I last looked" and showed the difference. That
  number broke every time the total shrank (retention, the blocklist, the webapp's 2000-row cap)
  and was stale on every device except the one that did the reading, so badges lit up on a phone
  for messages already read on the desktop. The proxy now stores one **read cursor** per
  conversation (the timestamp of the newest message the operator has seen), counts unread against
  it, and broadcasts every change to all connected clients. Writes are monotonic (a second device
  or a delayed retry can never move the mark backwards), and own traffic is excluded by base
  callsign, so a message sent from another of your nodes does not light a badge here.

- **Badges clear when you actually see the messages.** The old scheme marked a conversation read
  only when you switched to it, so in "All / No Filter" mode nothing was ever marked and the counts
  grew while the messages sat on screen. The webapp now marks read when a message bubble is
  rendered in a visible tab, in every filter mode.

- **The same message was landing twice, about 100 ms apart.** One frame reaches the proxy as a UDP
  datagram and again as the BLE copy, as two separate router tasks 40-170 ms apart. The dedup gate
  was a check-then-insert with the classifier and the SQLite write between the two awaits, so the
  second copy's lookup ran before the first copy's insert had landed: **984 duplicate pairs in one
  week** on mcapp.local, none slower than 172 ms. The claim is now taken in memory, synchronously,
  before the first await. Rows written before this release still hold the pairs, and the unread
  query is written to tolerate them (see below).

### Backend (MCProxy)

- **[feat]** Read cursors (schema **v30**): new `read_cursors` table keyed by `conversation_key`
  with MAX-semantics upsert, a one-shot seed from the legacy `read_counts` at first start, and a
  per-conversation summary (`count`, `last_ts`, `unread`) that excludes own traffic by base
  callsign. Wire: `proxy:conversations` and `proxy:read_cursors` in the connect burst,
  `GET /api/read_cursors`, and `POST /api/read_cursor`, which answers `{ts, unread}` and broadcasts
  `proxy:read_cursor {key, ts, unread}` to every client.
- **[fix]** Unread is counted per **distinct message**, judged by its earliest stored copy. A
  per-row count left the later transport sibling "newer than the cursor" forever: in v2.0.4-dev.1
  every conversation whose newest message arrived over two transports sat at **+1** with nothing a
  client could do.
- **[fix]** Ingest dedup claims `(sender, msg_id)` in memory before the first await; the DB lookup
  stays as the restart backstop. New `ingest_dedup` suite replays the concurrent pair and fails on
  the old gate.
- **[fix]** Marking the spam group (9999) read now actually clears its badge; deleting the Time
  chat removes only the `Time` cursor, not the broadcast one; seeding with an empty callsign no
  longer sets the one-shot marker.
- **[chore]** Regenerated standalone `ble_service` lock.

### Frontend (webapp)

- **[feat]** Sidebar and app-icon badges driven by the server read cursors: snapshot on connect,
  live `proxy:read_cursor` echo carrying the server's fresh unread count, and a debounced
  `POST /api/read_cursor`. Conversations are marked read on render in a visible tab
  (IntersectionObserver), in every filter mode, which also removes the badge flash on reload.
- **[fix]** Cursors that are locally ahead of the server snapshot are re-POSTed on connect, so a
  debounced write lost to a reconnect or reload no longer leaves a badge stuck. A stale echo (older
  than the local cursor) is ignored; deleting a conversation cancels its pending POST; the read
  marker drops non-finite timestamps and re-observes a bubble whose conversation key was patched
  in place.
- **[chore]** Dependency refresh (`npm update`).

### Upgrade notes

- Schema migrates automatically on first start (v29 → v30); no manual step. The legacy
  `read_counts` are seeded into cursors once and are still emitted and served for this release
  only and are scheduled for removal afterwards.
- Existing duplicate message rows from before this release are not scrubbed. The unread query
  tolerates them; the message list already deduplicated them client-side.
- No firmware change required.

## v2.0.3 (2026-09-06)

Patch release. Adds **ACK attribution**: the chat view can now show _who_ acknowledged a message,
not just that it was acknowledged. Also opens UDP/443 for HTTP/3 so LAN clients stop falling back
to TCP, and updates dependencies. Schema **v28 → v29**.

**Requires firmware
[v4.35s.09.06](https://github.com/DK5EN/MeshCom-Firmware/releases/tag/v4.35s.09.06) or later** on
the node to see attributed acks — older firmware keeps working exactly as before, it just answers
"wrong command" to the new `--ackinfo` request (harmless) and the app falls back to its old,
unattributed wording.

### Highlights

- **Who acknowledged a message is now visible, not just that it was.** Until now a double
  check-mark meant only "some ACK arrived" — the firmware's binary node/gateway ACK and a peer's
  inline `:ackNNN` reply were both folded into one flag. The proxy now attributes each ACK to the
  station that sent it (node, gateway, or peer) whenever the frame carries that information, and
  the webapp shows it two ways: the check-mark tooltip names the strongest attribution, and the
  message's details popover lists every ACK received.

  Two examples from the field: a directed message acknowledged by the addressee (peer ACK, with a
  second, unattributed ACK from a station whose reply lacked the callsign appendix), and a group
  message showing both the gateway that relayed it and a station that merely heard it.

- **Fully backwards compatible.** Attribution is additive — it only appears on frames that carry
  it. A node running older firmware answers "wrong command" to the new post-connect `--ackinfo`
  request and otherwise behaves exactly as before; the webapp's older, unattributed ack wording is
  unchanged for those stations.

### Backend (MCProxy)

- **[feat]** ACK attribution (schema **v29**): `message_acks` ledger keyed by
  `(msg_id, kind, from_call)`, `''` for an unattributed row so repeated frames collapse. Node/
  gateway ACKs are parsed from a length-prefixed callsign appendix on the BLE ACK frame (byte 7 =
  length, `0` = legacy — a bad appendix drops only the appendix, never the ACK); the proposed
  extUDP `{"type": "ack"}` datagram is now recognised (it has no `msg` key and used to vanish into
  the DEBUG-only non-chat log). New `GET /api/messages/{msg_id}/acks` endpoint backs the webapp's
  details popover. `ble_service` requests attribution with `--ackinfo on`, sent once per connection
  as a volatile node flag (reset on disconnect).
- **[fix]** Opened `udp/443` for Caddy's HTTP/3 (QUIC) and bumped `SYSTEM_EPOCH` to **2** so
  already-installed boxes converge to the new firewall rule. LAN clients speaking HTTP/3 were being
  silently dropped and falling back to TCP.
- **[chore]** Dependency refresh (anyio, sse-starlette, ruff) and a regenerated standalone
  `ble_service` lock.

### Frontend (webapp)

- **[feat]** ACK attribution UI: the check-mark tooltip names the strongest attributed station
  (peer > gateway > node), and the message details popover lists every ack, fetching the backend
  ledger lazily on first open. Wording for old-firmware traffic (nothing attributed) is unchanged.
- **[fix]** The popover no longer double-lists an unattributed gateway ack — the backend serialises
  it as `null`, the live `msg:status` path as `undefined`, and the two were rendering as separate
  entries. Now merged, and labelled "Other GW ACKed" to describe what it actually is: another
  gateway's 12-byte LoRa ACK without the hash appendix.

### Upgrade notes

- Schema migrates automatically on first start (v28 → v29); no manual step.
- `SYSTEM_EPOCH` 1 → 2: an already-installed box picks up the UDP/443 firewall rule on its next
  `--converge` pass (every update-runner cycle already does this).
- To see attributed acks in the field, update the node's firmware to
  [v4.35s.09.06](https://github.com/DK5EN/MeshCom-Firmware/releases/tag/v4.35s.09.06) or later.
  Nothing needs to change on older firmware — it is simply not attributed.

## v2.0.2 (2026-09-01)

Patch release. Three field-reported defects and their causes: the **Gateway Availability** card had
been reading **0.0 % for six days** while the link was perfectly healthy, a blocked callsign
**survived every reload**, and the dark map had started serving watermarked tiles. Alongside them,
the firmware's new **MHeard originator fields** are adopted so a relayed beacon is attributed to the
station that actually sent it. 32 backend commits and 23 frontend commits since v2.0.1. Schema
**v25 → v28**.

### Highlights

- **Gateway Availability was measuring the wrong thing, and said so loudly.** The `{CET}` beacon
  cadence is set by the MeshCom server, not by our node, and OE1KBC halved it — **303 s until
  2026-08-22, 606.5 s since** (measured over 12 consecutive intervals, all 10.11 min). The gap
  tolerance was 6 min, i.e. _below_ the new cadence, so every healthy cycle was recorded as an
  outage: 210 contiguous gap segments, 0.0 % uptime, and a footer reading "No time sync" for ~45 %
  of every cycle. All four thresholds are retuned together and a migration repairs the ledger.
- **The blocklist is now retroactive.** It was an ingest-only gate, so every message a station had
  deposited _before_ it was blocked stayed in the database and was replayed on every reload. Three
  independent gaps, each sufficient on its own, are closed — one of them in the SSE burst _ordering_.
  Refresh is also 24 h → **15 min**, so an addition to `sperrliste.json` reaches the fleet the same
  quarter-hour instead of the next day.
- **A relayed MHeard beacon is now attributed to whoever sent it.** Roughly **two thirds** of HEY
  observations are relayed, so the station whose signal we measured is usually _not_ the station that
  originated the beacon. The firmware now tells us both; we now record both, without letting either
  one's data land on the other's row.
- **The dark basemap needs an API key as of 2026-09**, and CARTO signals its absence by serving a
  watermark inside a normal **HTTP 200** — so nothing in the app, the build or the smoke test can
  detect it. Gated behind a build-time key, and every map style now carries the attribution its
  licence requires.

### Backend (MCProxy)

**Gateway uptime**

- **[fix]** `GAP_TOLERANCE_MS` 6 → **12 min**, `SILENT_MS` 6 → **12 min**, `OFF_MS` 15 → **30 min**
  (~3 cadences). All three derived from the new 606.5 s cadence, keeping the same 1.19x margin the
  old value had over 303 s. The webapp's `WATCHDOG_TIMEOUT_MS` is retuned to match — the four move
  together or not at all.
- **[fix]** Migration **v28** repairs the ledger, because `GAP_TOLERANCE_MS` is the one threshold
  baked into stored rows and raising it fixes nothing already written. It is bounded on both sides on
  purpose: it deletes the **210** gaps ≤ 12 min recorded from 2026-08-27 07:45:59 (where the segments
  become contiguous), and deliberately **keeps the 37 earlier ones** — the cadence still alternated
  before that point, so a 10-min gap there may be a real two-cycle outage.

**MHeard register (firmware 4.35p.08.28)**

- **[feat]** `SRC`, `GW` and `PP` adopted from the BLE `TYP: "MH"` register. `CALL` is the **last
  hop** and keeps `src` and the signal write; `SRC` is the **originator** and gets a signal-free
  `"heard"` upsert carrying only `last_seen` and `gw`. It deliberately receives no `rssi`/`snr` and
  no `hw_id`/`lora_mod`/`mesh` — all five describe the transmission we heard, which came from `CALL`.
- **[fix]** `GW` is gated on the payload type (`PLT == 0x40`, a HEY frame) and emits nothing
  otherwise. It derives from the beacon's destination path, which is only a gateway claim on a HEY;
  on a text or ACK frame the firmware still emits `GW: 0`, and that zero was overwriting a genuine
  gateway flag — observed on air as `DF2SI-12` reading GW 1 and GW 0 minutes apart. Migration **v27**
  nulls the zeros stored under the old rule, since a wrong `0` and a real one are indistinguishable
  after the fact.
- **[fix]** `MOD` is a **packed byte**, not a number: low nibble modulation, high nibble country
  index. Storing it raw made every non-EU node's modulation wrong (country 8 → `0x83` → 131). Masked
  to its low nibble on both arrival paths; migration **v27** masks what was stored.
- **[fix]** The firmware sentinels `NCNT: 0` and `DIST: -1` are normalised to _unknown_ rather than
  passed through as measurements — they were rendering as a neighbour count of 0 beside a live RSSI,
  and **-1 km** for every first-seen station.
- **[fix]** A placeholder callsign is no longer recorded as a station. `XX0XXX-00` is the firmware's
  factory default and a valid callsign _shape_, so nothing upstream rejects it — and **every**
  unconfigured node in the field shares that one row, making its `rssi`/`last_seen`/`gw` a mixture of
  all of them. The guard sits at the storage chokepoint where all three update types and all three
  transports converge; migration **v26** scrubs `station_positions`, `signal_log` and
  `signal_buckets`.

**Ingest and resilience**

- **[fix]** A truncated BLE register frame is **salvaged** instead of dropped. The firmware clamps a
  `D{` frame at 244 usable chars of JSON and cuts **mid-value**, so what arrives is unparseable
  rather than merely short — on mcapp.local that took the node-identity register down **55 consecutive
  times over 9 hours** (2026-08-27 22:29 → 08-28 07:50) while logging the same unactionable warning
  every 10 minutes. The frame is now trimmed back to the last **complete** member and re-parsed;
  never a coerced partial value. Upstream fixed the firmware trigger, but a node with all six group-call
  slots filled still overflows, so the salvage stays load-bearing.
- **[fix]** UDP ingress keeps the whole emoji glue class, not just U+FE0F. U+200D ZERO WIDTH JOINER
  is category `Cf` and matched no rule, so it was stripped from every Extern-UDP datagram — the same
  outgoing message was stored intact via BLE and split into two graphemes (`🙋 ♂`) via UDP. U+200D,
  U+FE0E, U+FE0F, U+20E3 and the tag range are whitelisted; the whitelist stays a whitelist
  (U+200B is still dropped).

**Blocklist**

- **[fix]** `MessageRouter.filter_history_row` is applied on the way **out** of storage, threaded
  through `get_smart_initial_with_summary` and `get_messages_page`. The summary counts use the same
  predicate, or the sidebar keeps advertising a conversation whose messages were just filtered away;
  `has_more` deliberately stays keyed on the **raw** row count, or a page that filters to empty reads
  as "start of history" and the client stops paging backwards.
- **[fix]** `blocked_callsigns` is emitted **before** `smart_initial` in the SSE connect burst. The
  webapp applies the set at one ingest chokepoint, so history delivered ahead of it was admitted
  against an empty list — which is why a blocked station survived every reload with a correct list on
  both ends.
- **[fix]** Refresh 24 h → **15 min** with an `If-None-Match` conditional GET (an unchanged list
  costs a 304), and the curated portion is **replaced** rather than unioned, so an upstream removal
  un-blocks without a restart. An entry a local admin also kickbanned is protected from that removal.
  The ETag is stored only for a payload that validated — caching the tag of a malformed list would
  pin the node to its last good list forever.
- **[chore]** `DJ4XI-12` added to `sperrliste.json`.

**Deploy and ops**

- **[fix]** The webapp deploy **replaces** the served tree instead of layering onto it. Both paths ran
  an overlay copy, and Vite emits content-hashed filenames, so nothing was ever overwritten and every
  release left its whole predecessor behind: measured right after v2.0.1, **868 files served where the
  release contains 70 — 26 MB, 721 of them in `assets/`**. The new build is staged beside the serve
  directory and swapped in with two renames, so it is never observed half-written and a failure leaves
  the live tree untouched. Also removes the **133 macOS AppleDouble `._*` sidecars** that had reached
  the box — `release.sh` was manufacturing them during the build, and both `tar` invocations now run
  under `COPYFILE_DISABLE=1`.
- **[fix]** `release.sh` now bumps **and pushes** both repos. It pushed MCProxy only, leaving the
  webapp's merge-back committed and unpushed — which put its `origin/main` one commit ahead of
  `origin/development`, exactly the diverged state the next release aborts on. The failure therefore
  surfaced one release later naming the wrong repo; it is what blocked the v2.0.1 cut.
  `scripts/release_prep_tests.py` pins it against the **remotes**, because a working-tree assertion
  would have passed while the bug was live.
- **[fix]** Caddy can install its local CA root into the OS trust store: a sudoers drop-in, plus a
  systemd drop-in relaxing the package unit's `ProtectSystem=full`, which made `/usr` and `/etc`
  read-only inside the service's mount namespace even for root.
- **[fix]** The `lighttpd-mod-openssl` kTLS module-load error is suppressed. The RPi kernel has no
  `tls` module, so `systemd-modules-load` logged a failure on every boot; kTLS is a performance
  optimisation and mod_openssl is correct without it.
- **[feat]** TCP **19532** opened LAN-only (same source supernets as SSH) for the
  `systemd-journal-upload` → `journal-remote` transport used by Pi↔Pi log evidence, with a converge
  gate so existing installs pick it up.
- **[chore]** Dependencies refreshed. The standalone `ble_service/uv.lock` — used when the BLE service
  is deployed independently — had drifted behind its own pyproject (still recording version 2.0.0 and
  `uvicorn>=0.52.3`), because Dependabot edits the pyproject and never regenerates that lock.

### Frontend (webapp)

- **[fix]** The CARTO dark basemap is gated behind a build-time `VITE_CARTO_KEY`. CARTO made a key
  mandatory on its raster basemaps in 2026-09 and answers a keyless request with **HTTP 200 and an
  "API KEY REQUIRED" watermark painted into the PNG** — so `isRoutineTileError` never sees it, the
  service worker's `CacheFirst` route caches it as a valid tile for 30 days, and no fallback can hang
  off a signal that does not exist. `.env` is gitignored with `.env.example` as the template; **any
  build destined for a Pi must run with `.env` present.**
- **[fix]** Every map style now declares its `attribution`. Light (OSM) and satellite (Esri) had none,
  and MapLibre renders only what the active style's sources declare — so both were shipping an
  uncredited map. CARTO's free tier is granted in exchange for visible CARTO+OSM credit.
- **[fix]** The blocklist gates **offline-cache hydration**, which was the one door into the store
  that bypassed the ingest gate entirely and put the whole cached backlog back on every PWA start.
  `purgeBlockedCallsigns()` now also sweeps memory, positions and the IndexedDB mirror on every
  `proxy:blocked_callsigns` snapshot, so nothing hydrates back on the next boot. All three sites share
  one `blocklistVerdict()` so they cannot drift.
- **[fix]** `WATCHDOG_TIMEOUT_MS` 5.5 → **12 min**, mirroring the backend. Its spec now computes the
  expected age from the constant instead of a hand-derived literal, so the next retune cannot break a
  test whose point is that the dot and the age agree.
- **[feat]** Node Identity shows the firmware build stamp (`FWDATE`), so sub-releases are
  distinguishable — `FWVER` carries only "4.35 p" and is held stable on purpose. Formatted with pure
  string arithmetic, never through `Date`: a build stamp has no timezone, and constructing a date from
  it can shift the displayed day across a UTC boundary.
- **[revert]** The MHeard **link-chain UI is withdrawn**. `PP` carries no callsigns, so the strongest
  claim the UI could make was "link 3 of 5 is the weakest" with no way to name the two stations that
  link connects. The parsing was never wrong; the question was — an operator needs to know _which
  nodes_ and their signal reports. The live-frames debug panel goes with it. The backend still parses
  and emits the chain for the live view.
- **[fix]** The certificate-install panel derives its example URLs from the live hostname instead of
  a hardcoded `mcapp.local` — on a box named anything else every example pointed at a host its owner
  could not resolve, on top of the trust failure they came to the page to fix. The macOS section
  gains the symptom up front ("the app only works via its IP address" _is_ a certificate problem), a
  terminal alternative to the Keychain GUI, and the required cold browser restart.
- **[fix]** The Update page's architecture diagram labels the stable and dev branches `v2.x.x`.
- **[chore]** `.prettierignore` covers every `.json` under `src/`, not just `*_vectors.json` — the
  shared `dedup_contract.json` and `push_contract.json` were byte-sensitive and exposed.

### Upgrade notes

- **Schema v25 → v28**, applied automatically on first start. Three migrations touch existing data:
  **v26** removes placeholder-callsign rows from `station_positions`, `signal_log` and
  `signal_buckets`; **v27** nulls `station_positions.gw` where it is `0` (re-learned from the next HEY
  beacon) and masks `lora_mod` to its low nibble; **v28** deletes the 210 spurious uptime gap segments.
  All three are one-way — take a copy of `/var/lib/mcapp/messages.db` first if that matters to you.
- **The Gateway Availability card will look different, and that is the fix.** Uptime for the six days
  before this release was being recorded against a tolerance below the beacon cadence; v28 removes
  those rows, so the 24 h and 7 d figures will jump from near zero to their real values.
- **The `{CET}` cadence is an upstream value and has already changed once.** If the card ever reads
  near-zero uptime while beacons are visibly arriving, re-measure the cadence before suspecting the
  link — `GAP_TOLERANCE_MS` sitting under it is the cause, and it is the only threshold baked into
  stored history.
- **A `sperrliste.json` entry now takes effect retroactively and within 15 minutes.** Messages a
  newly-blocked station sent before the block will disappear from history on the next load. Nothing
  is deleted from the database; the filter is applied on read.
- **Building the webapp requires `webapp/.env` with `VITE_CARTO_KEY`.** Without it the dark basemap
  ships a watermark on every tile and nothing will tell you — check `/webapp/positions` in dark mode
  by eye after deploying. Light and satellite need no key.
- The MHeard link-chain UI is gone. If you were reading the hop ladder, that surface no longer
  exists; station attribution replaces it.

## v2.0.1 (2026-08-22)

Patch release. Adds **Gateway Availability** — a measured record of whether the node's uplink to
the MeshCom server is actually carrying the `{CET}` time beacon — plus two hardening fixes and an
ops health-check routine. 13 backend commits and 4 frontend commits since v2.0.0.

### Highlights

- **Gateway Availability** — the proxy now keeps a persistent ledger of the `{CET}` uplink beacon
  and charts it in Settings and in the admin panel. It answers a question no other surface could:
  the mesh can be busy with RF traffic while the node's link to the MeshCom server is silently
  down, and until now nothing distinguished the two.
- **Uptime and coverage are separate claims.** A stretch where the proxy was running but heard no
  beacon counts against _uptime_; a stretch where the proxy was not running counts only against
  _coverage_. A deploy restart can therefore never masquerade as a link outage.

### Backend (MCProxy)

- **[feat]** Gateway-uptime ledger (schema **v25**): `link_uptime_state` and `link_uptime_segments`,
  with `gap` (proxy up, no beacon) and `dark` (proxy not watching) kept strictly distinct, plus
  retention.
- **[feat]** Ingest hook, 30 s heartbeat, startup reconciliation and `GET /api/uptime?range=24h|7d`
  returning state, `uptime_pct`, `coverage_pct`, longest outage and the segment list.
  - The recorder sits **before** `_should_filter_message`, because `{CET}` is dropped at ingest and
    never persisted — a hook placed after it would never fire.
  - The uplink gate is **hop count 0**, not "no via": the same beacon arrives over `udp`,
    `ble_remote` (where `via == src`) and as a foreign gateway's multi-hop relay, and only the
    first two are ours. A BLE-only box would otherwise report permanent downtime.
  - `GAP_TOLERANCE_MS` is **6 min** against a measured **303 s** beacon cadence. A tolerance at or
    below the cadence marks a perfect link as silent — a link that never dropped a frame would have
    reported roughly 60 % uptime.
- **[fix]** `uptime_pct` no longer reports **100 %** on a ledger that has never heard a beacon.
  With no beacon to anchor the live tail on, the silence is now measured from `first_observed_ms`
  and split on the same tolerance: `dark` and `null` inside it, `gap` and `0.0` past it.
- **[fix]** `/etc/mcapp/config.json` and its `.bak` copies are written **`0600`** explicitly. The
  file holds `BLE_API_KEY` in clear, and the mode previously depended on which of the two writers
  ran last — `migrate_config()` inherited `mktemp`'s `0600` while `write_config()` set `0640`.
  Existing installs keep their current mode until `--reconfigure` is run.
- **[chore]** `uv.lock` workspace member versions synced to 2.0.1.

### Frontend (webapp)

- **[feat]** Gateway Availability card in Settings — 24 h / 7 d availability with a segmented
  timeline, rendering "No data yet" rather than a number while the ledger is still `unknown`.
- **[feat]** Admin panel gains gateway availability, fleet activity and fleet composition cards,
  backed by a typed admin-history store over the mc-chat availability/activity/fleet API.
- **[docs]** `protocol.md` §5.4a documents the three mc-chat admin-history endpoints.

### Ops

- **[docs]** `ai-ops` skill — a repeatable production check for `mcapp.local` covering services and
  restart history, the active slot, database and schema, live data flow, log triage, host headroom
  and secret hygiene, together with the traps that make each phase lie if skipped.
- **[docs]** `doc/ops-mcapp-health-log.md` — an append-only health log with per-hour rate baselines,
  so successive runs are comparable instead of being read against raw counters at different uptimes.

### Field notes

The feature was measured in production before this release was cut. The beacon cadence is **303 s**,
confirmed three times independently. The first real `gap` recorded was 606 s — exactly two cadences,
i.e. **one lost beacon**, with the next arriving exactly on schedule; RF traffic continued
uninterrupted throughout, so the loss was on the node-to-server uplink and not in the mesh.

Two consequences worth knowing before reading the chart:

- **The metric's resolution is one cadence.** A single lost frame costs about 1 % of a 24 h window.
  99 % is not a degraded link.
- Nothing shorter than ~6 min is visible at all, and an outage reads as its true length plus one
  cadence.

### Upgrade notes

- The schema migration to v25 runs automatically on first start. No user action needed.
- The ledger starts empty: availability reads `unknown` and the card shows "No data yet" until the
  first beacon lands, normally within ~5 min.
- After this release the development line continues as `v2.0.2-dev.N`.

## v2.0.0 (2026-08-21)

Major release — 765 commits across both repos since v1.6.13 (229 backend, 536 frontend). McApp
gains Link Check, Web Push, hashtag channels, an admin module with a backend-authoritative
blocklist, and self-converging deployments — on top of a byte-level protocol-correctness audit
against MeshCom firmware ground truth and a strict-typing and test-coverage overhaul.

### Highlights

- **Link Check** — probe whether a station answers on direct RF via the firmware's
  `{ping}`/`{pong}` exchange, driven entirely from McApp over Extern-UDP (the official app cannot
  do this). Reports reachability and the reply's RSSI/SNR — deliberately not a round-trip time.
- **Web Push** — notifications to browser and iOS-PWA clients, sharing one wire contract (v7) with
  mc-chat so both backends behave identically.
- **Hashtag channels** — `#TAG` destinations (MeshCom FW 4.36) are routed as channels instead of
  being misclassified as DMs and split on the first hyphen.
- **Admin module & blocklist** — gated admin view with feed health; kickbans persisted
  server-side, sperrliste fetched with 24 h refresh, pushed to clients over SSE.
- **Self-converging deployments** — versioned system epoch, slot-based updates driven from the
  webapp's Update page, and piped installs pinned to one resolved release tag.

### Frontend (webapp)

- **[feat]** Link Check button per station with a progress modal; copy reports "response time" in
  whole seconds and attributes RSSI/SNR to the target only for direct (`hops === 0`) replies.
- **[feat]** Chat: optimistic send with pending/failed bubbles; send gates on BLE state, not just
  SSE; full-route display for personal destinations; filter/delete actions reachable on mobile.
- **[fix]** Delivered checkmarks now mean the addressee answered — a node/gateway ack no longer
  renders as peer delivery.
- **[fix]** Destination-aware message byte cap (`min(150, 159 - 3 - utf8Bytes(dst))`) and a
  destination sanitizer mirroring the server grammar, so the UI can never compose a message the
  node would silently drop.
- **[feat]** APRS overlay symbols (render + picker), station resolution by full callsign, and a 3 h
  recency window for the positions view.
- **[feat]** mHeard sidebar-owned reorder, mobile drawer mode, connection status chip, drag-handle
  hints, keyboard-focusable cards, global focus-visible ring.
- **[feat]** Android: real notification count, its own status-bar glyph, unread count on the app
  icon.
- **[fix]** Push settings hardening: the settings card can no longer wipe the server-side group
  filter, push status is committed from `getSubscription()` instead of a network round trip, and
  settings are never persisted before they were hydrated.
- **[feat]** WX view charts the BME680 gas resistance; a cleared telemetry EQNS coefficient
  restores its own default instead of 0.

### Backend (MCProxy)

- **[feat]** Link Check session engine: `POST/DELETE/GET /api/linkcheck*`, `proxy:linkcheck_*` SSE
  events, server-side caps (≤5 attempts, one session per target, ≤3 concurrent, 60 s cooldown) —
  every attempt is ~4 keyings under the operator's licence.
- **[feat]** Web Push delivery: pure match/eligibility semantics, 5 s coalescing, dedup,
  non-blocking dispatch (mesh ingest never awaits delivery), VAPID key persistence with correct
  key format and `sub` handling. Contract v6 fixes the subscribe-filter wipe class; v7 strips the
  firmware ack-request suffix from payload text after all gates pass.
- **[feat]** UDP 2.0 signal integration: firmware RSSI/SNR routed into the signal architecture
  with correct last-hop attribution, real-time SSE surfacing and historical backfill.
- **[refactor]** Telemetry reconciliation core: duplicate telemetry pairs deduplicated through a
  pure reconcile function; `/O= /G= /C=` mapped to their real columns; dropped station pressure
  recovered on both ingest paths.
- **[feat]** Blocklist owned by the proxy: admin kickbans persisted (schema v20), sperrliste fetch
  with retry + 24 h refresh, `proxy:blocked_callsigns` over SSE, enforced on the push path too.
- **[fix]** Hashtag destinations classified by a dedicated `dst_kind()` predicate — case-insensitive,
  not length-bounded — pinned by a 32-vector corpus shared with mc-chat and the webapp.

### Protocol and wire-format correctness

Result of a byte-level audit of the BLE (Nordic UART) and Extern-UDP interfaces against MeshCom
firmware source as ground truth:

- **[fix]** `/api/send` enforces the firmware's real limits at the API boundary: destination 1–9
  chars with braces forbidden, byte-counted frame caps (BLE `{dst}text` ≤ 160; UDP msg ≤ 150 and
  `:{dst}msg` ≤ 159). What used to be a silent drop in the node is now a 422 with a reason.
- **[fix]** ACK taxonomy cleaned up: the firmware's binary ack (node/gateway took the frame) and
  the addressee's inline reply are distinct events; BLE ack level 0x02 now publishes as peer
  delivery.
- **[fix]** Undecodable BLE notifications are dropped with a WARNING and counted instead of being
  stored as garbage rows; truncated register frames (firmware's 245-byte producer clamp) are no
  longer forwarded.
- **[feat]** Per-frame FCS validity is stored (`messages.fcs_ok`, schema v24) for field analysis;
  mismatches log at WARNING.
- **[fix]** `set_callsign` carries the mandatory length byte; save-and-reboot uses the real binary
  endpoint instead of an ASCII command the firmware prefix-matched to plain save.
- **[fix]** `{ping}`/`{pong}` protocol frames are suppressed from chat while their RSSI/SNR still
  reaches the signal log; a non-string `msg` on UDP port 1799 can no longer drop a whole frame.

### Stability and self-healing

- **[fix]** BLE register hydration is level-triggered: a completeness reconciler re-sweeps until
  the required registers are cached, ble_service keeps a register cache that mcapp replays on
  reconnect, a hello settle delay fixes the lost post-hello burst, and redundant RF sweeps are
  skipped when the replay already filled the cache.
- **[feat]** Stale-bond recovery and `ensure_connected` with implicit pairing keep the BLE link
  usable without manual re-pairing.
- **[feat]** System epoch: system-level machine state (packages, firewall, web front door) is
  versioned; updates converge the new slot automatically and a watchdog self-heals boxes updated
  by a pre-epoch runner.
- **[fix]** Bootstrap pinning: piped installs pin libs, templates and app to one resolved release
  tag; `--ref` allows bootstrap-only overrides; a skew guard aborts on mismatched pairs.
- **[fix]** SQLite lifecycle: every connection is closed explicitly, bare connects get busy
  timeouts, migrations are guarded; `ctcping` background tasks are cancelled at shutdown.

### Quality and tooling

- **[chore]** `mypy --strict` at zero across both source roots; unified strict ruff config;
  type-aware strict ESLint with every `any` cast eliminated. All enforced by CI.
- **[test]** 19 backend suites behind one hermetic, fully offline, exit-code-gated runner; Vitest
  infrastructure on the frontend (2955 tests); cross-repo behaviour pinned by shared,
  sha256-pinned vector corpora (conversation keys, group/hashtag destinations, blocklist
  decisions, push contract, command contract).
- **[refactor]** Storage god-class split into mixins, SSE handler split into APIRouter modules,
  frontend composables extracted — the outcome of a 7-wave backend and 9-wave frontend
  refactoring campaign.
- **[chore]** Release pipeline hardening: tags pushed and verified before the GitHub release
  exists, slot deploys verified against the active slot, update runner streams progress over SSE.

### Upgrade notes

- Schema migrations run automatically on first start (any version → v24). No user action needed.
- Building the webapp requires Node ≥ 26; the backend stays on Python ≥ 3.11.
- After this release the development line continues as `v2.0.1-dev.N`.

## v1.6.13 (2026-06-20)

Maintenance release: reduces journal log noise and rolls up dependency updates. No functional changes.

### Backend (MCProxy)

- **[perf]** High-frequency INFO log lines for UDP telemetry, ACK receipt, and UDP send are demoted to DEBUG. All three are confirmed to land in the database (`telemetry` table, `messages.send_success`, and echo-back ingest respectively), so logging them at INFO produced constant journald noise with no diagnostic value. Error and warning paths are untouched.
- **[chore]** `uv lock --upgrade` dependency sweeps.

### Frontend (webapp)

- **[chore]** `npm update` — minor and patch dependency bumps (vue, vue-tsc, vite-plugin-vue, typescript-eslint, transitive patches).
