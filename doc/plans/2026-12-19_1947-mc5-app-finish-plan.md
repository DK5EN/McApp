# MeshCom 5 in McApp: voice recorder and contract fixes

Finishes the McApp part of MC5-APP-01. Contract: `MeshCom-mc5fmt/docs/mc5-app-api.md` (draft 2, 2026-12-19). Built on the local
branches `mc5-app` in `MCProxy-mc5` and `webapp-mc5`. Status: plan, reviewed by an
independent critic (2026-12-19), approved by the operator 2026-12-19.

## Status (resume here)

Trees: `../MCProxy-mc5`, `../webapp-mc5` (both `mc5-app`), `../mc-chat` (`development`). All three repositories are pushed; `v2.2.4-dev.1` runs on mcapp.local since 2026-12-19 21:47.

| Wave    | State                                                                                                                                                                                                                                                                         |
| ------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 0, 5    | Done: MCProxy `9d4001a`, `886783f`, `c885f82`; webapp `48444d7`, `6db8921`; mc-chat `86b4aae`                                                                                                                                                                                 |
| 3       | Done: MCProxy `a48b365`, `9810aa3`, merged into local `development` (`7621a64`). Full suite green, 68 of 68 end to end                                                                                                                                                        |
| 1, 2, 4 | Done: webapp `bec0bb8`, merged (`bb34c9d`)                                                                                                                                                                                                                                    |
| 6       | Done: gate of both repos green, dev release, deployed, schema v50, no warnings. The node of mcapp.local (4.41a, 2026-12-18) has no MeshCom 5, so the functions stay hidden there. Open: recording on a phone, needs a node with the MeshCom 5 firmware                        |
| 7       | Radio test passed 2026-12-19 (firmware session, McApp `a48b365`, firmware `92b2b13b`): texts, signatures, image, voice, also with 20 % deaf time. Not on air: lost piece between McApp and node, short link drop. `9810aa3` came after it. Switch for production: backlog B34 |

Decided on the way:

- Only `SENT` proves that a text went out. The echo never does, because a node can replay old own texts after a reconnect.
- One unanswered text at a time, higher priority first, no repeat after 50 s.
- `SEND_TEXT` pieces carry a number (1, 3, 4 for three pieces). A McApp before wave 3 must not send long texts to a node with the new firmware. Tell the firmware session the commit.
- The web app repository is private, so the Codec2 source and licences ship with the app under `licences/codec2/`.
- Deferred to the backlog: an EMCOM text that contains `:ack<digit>` or `:sto<digit>` stays hidden by the acknowledgement filter.
- Recording checked in a test browser with a simulated microphone (6.0 s, 900 bytes, decoded and compared). Open: a real phone.

## Operator decisions (2026-12-19)

1. This session takes over the McApp backend and web app. "Campaign-impl-1217" keeps firmware and bench.
2. EMCOM passes the spam filter and blocked texts. A blocked station stays blocked, also for images, voice and files.
3. MeshCom 5 functions work wherever McApp is reachable, keys and signing included. Accepted exception, extends ADR-0024.
4. Merge into `development` when finished against the simulated node. No production release with MeshCom 5 on before the radio test passed.
5. The test with a real node waits for the MC5 firmware.
6. Codec2 speech recorder in the browser, first in the order.

## Findings to fix

| #   | Finding                                                                                                                                                         | Evidence                                                                         |
| --- | --------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------- |
| F1  | `ERROR` for `SEND_TEXT` ignored, failed `SENT` only logged, no timeout: an EMCOM text is lost without notice. The input is cleared before the POST has answered | `mc5/service.py` `on_node_bytes`, `_on_sent`; `ChatInput.vue` after `takeOver()` |
| F2  | Message hash is built from the cleaned text (`.strip()`, control characters, CP1252): wrong for every long text cut at a space                                  | `ble_protocol.py:312`; firmware `long_text.h`                                    |
| F3  | EMCOM texts can be hidden by spam filter, blocked texts and the `:ack` / `:sto` text filters                                                                    | `storage/suppression.py`, `storage/query.py`, webapp `predicates.ts`             |
| F4  | `TX_START` with `ERROR` reason 2 ends the transfer; the contract says try the same again                                                                        | `mc5/transfer.py` `_on_error`                                                    |
| F5  | Blocklist not applied to MeshCom 5: offers, stored objects, transfer rows                                                                                       | no check in `mc5/`                                                               |
| F6  | Routes are LAN-only (decision 3); bodies are parsed without a content type check                                                                                | `sse_routes/mc5.py` `_guard`, `_json_body`                                       |
| F7  | Duration estimate uses 300 s for 25,000 bytes, measured 455 s direct                                                                                            | webapp `utils/mc5.ts` `SECONDS_PER_BYTE`                                         |
| F8  | Bodies of `/api/mc5/transfers` can land in stall records, on both sides                                                                                         | `stall_middleware.py`, webapp `stallRedaction.ts`                                |
| F9  | Parts of a long text are never joined when the message counter wraps from 999 to 0: code counts modulo 1024, firmware modulo 1000. Run and confirmed            | `mc5/service_text.py` `COUNTER_MASK`; `long_text.h` `ltGroupKey`                 |
| F10 | A key or proof the node dropped later (reasons 6, 9) is only logged; the contract says offer to send it again                                                   | `service_keys.py` `_on_key_error`, `service_proofs.py` `_on_proof_error`         |

## Recorder design

- **Codec:** `drowe67/codec2` (LGPL 2.1), one pinned commit, built with Emscripten in Docker by a script in the repo. Only mode 1200.
  Checked in: `.wasm`, loader, licence text, source commit and build command. The codec is an own file, loaded on first use.
- **Wire format 16:** raw frames, no `.c2` header, 8 kHz mono, 6 bytes per 40 ms. 60 s = 9,000 bytes. Proposed to the contract owner.
- **Capture:** `getUserMedia` (HTTPS or localhost only), AudioWorklet, own low-pass resampler from the device rate to 8 kHz.
  The microphone is released on stop, cancel, close and page hide.
- **Dialog:** tap to start and stop, level, countdown, stop at 60 s or at the voice limit of the node, playback of the decoded Codec2
  result, record again, send. Without HTTPS or permission: a plain explanation, no dead button.
- **Playback:** decode in the browser, play button in the object bubble, also over plain HTTP. Untrusted input: size at most the limit,
  a multiple of 6, kind voice and format 16 only; anything else stays a download.
- **Files:** the codec goes into the offline cache by its exact name (the large AI files in the same folder must not). The worklet is loaded in a way
  that the production build compiles (`?worker&url` or plain JavaScript) and is checked in the built app behind a real Caddy.
- **iPhone:** audio starts inside the tap, any device rate is accepted, an interruption ends the recording and keeps it.
- **Licence:** source archive of the pinned commit in the repository; licence text and notice in the built app and visible in its About page.
- **Entry:** in the MC5 menu next to Image and File. `ChatInput.vue` is at 600 lines (the limit) and is not touched.

## Waves

| Wave | Content                                                                                                                                                                                                                                                | Agents                 | Starts after                                |
| ---- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ---------------------- | ------------------------------------------- |
| 0    | Handover commit checked; `development` merged into both `mc5-app` branches (conflicts in `main.py`, the size baseline and `ChatInput.vue`); both gates green                                                                                           | orchestrator           | answer of the other session; webapp at once |
| 1    | 1a codec build and wrapper. 1b capture, resampler, player (codec behind an interface)                                                                                                                                                                  | 2 implementers         | wave 0 webapp                               |
| 2    | Voice dialog, menu entry, play button, F7                                                                                                                                                                                                              | 1 implementer          | wave 1                                      |
| 3    | Backend. 3a: F1, F2, F9, F10. 3b: F4, F5. 3c: F6, F8, ADR-0026                                                                                                                                                                                         | 3 implementers         | wave 0 backend                              |
| 4    | Web app: not-sent texts with "Send again" in every conversation, dropped key or proof, node busy shown as waiting, F8                                                                                                                                  | 1 implementer          | waves 2, 3                                  |
| 5    | F3: first mc-chat (corpus version 6, Python and SQL form), then subtree pull, then MCProxy and web app                                                                                                                                                 | 1 implementer, then 2  | wave 0, any time                            |
| 6    | Done: gate of both repos green, dev release, deployed, schema v50, no warnings. The node of mcapp.local (4.41a, 2026-12-18) has no MeshCom 5, so the functions stay hidden there. Open: recording on a phone, needs a node with the MeshCom 5 firmware |
| 7    | Radio test with two real nodes: voice, image, file, EMCOM, signature between McApp and the phone app; then production                                                                                                                                  | orchestrator, operator | MC5 firmware ready                          |

Implementers are Sonnet medium. Every wave has an advisor (Opus medium) before its commit; rework goes to a fresh Sonnet high.

## File ownership

| Task | Exclusive files                                                                                                                                                                                                                                                  |
| ---- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1a   | webapp `vendor/codec2/**`, `scripts/build-codec2.sh`, `src/audio/codec2.ts` and its spec                                                                                                                                                                         |
| 1b   | webapp `src/audio/capture*`, `resample.ts`, `player.ts` and their specs                                                                                                                                                                                          |
| 2    | webapp `components/mc5/Mc5VoiceDialog.vue`, `Mc5VoicePlayer.vue`, `Mc5Menu.vue`, `Mc5ObjectBubble.vue`, `utils/mc5.ts`, `composables/useMc5Api.ts`, their specs                                                                                                  |
| 3a   | MCProxy `mc5/service_text.py`, `service_proofs.py`, `service_keys.py`, new `mc5/raw_text.py` and `mc5/service_send.py`, `ble_client_mc5.py`, new suite `mc5_send_tests.py`                                                                                       |
| 3b   | MCProxy `mc5/transfer.py`, `mc5/store.py`, `mc5_transfer_tests.py`, `mc5_store_tests.py`                                                                                                                                                                         |
| 3c   | MCProxy `sse_routes/mc5.py`, `stall_middleware.py`, `mc5_routes_tests.py`, `doc/adr/ADR-0026-*`                                                                                                                                                                  |
| 4    | webapp `useMc5Compose.ts`, `stores/mc5.ts`, `types/mc5.ts`, `events/eventTypes.ts`, `Mc5TransferRow.vue`, `Mc5ChatExtras.vue`, `Mc5KeysCard.vue`, `services/stallRedaction.ts`, their specs                                                                      |
| 5    | mc-chat `contract/suppression_vectors.json`, `meshcom_mock/suppression.py`, `tests/test_suppression.py`; MCProxy `storage/suppression.py`, `storage/query.py`, `storage/suppression_tests.py`; webapp `predicates.ts`, corpus copy, `suppression.parity.spec.ts` |
| orch | `mc5/service.py`, `mc5/wiring.py`, `main.py`, `run_startup_tests.py`, `ChatInput.vue` (merge and one call), `vite.config.js`, `eslint.config.js`, size baselines, `doc/mc5.md`, `CLAUDE.md`, backlog, all git                                                    |

Files at their size limit and not to be grown: `ble_protocol.py`, `ble_client_remote.py`, `main.py`, `sse_handler.py`, `scripts/release.sh`, `ChatInput.vue`.

## Interfaces fixed before dispatch

- `codec2.ts`: `loadCodec2(): Promise<Codec2>`; `Codec2 { encode(pcm: Int16Array): Uint8Array; decode(data: Uint8Array): Int16Array }`, 320 samples
  and 6 bytes per frame, last frame filled with silence, fresh codec state per call.
- **F1:** event `mc5:text` `{id, state: "waiting" | "sent" | "not_sent" | "not_confirmed", reason, dst, text, priority, sign}`; `id` stays unique over a backend
  restart. `GET /api/mc5/state` carries the open and failed ones, so a reload keeps them. `not_sent` only after an `ERROR`; silence gives
  `not_confirmed`, and a late `SENT` or echo turns it into `sent`. "Send again" of an unconfirmed text asks first, because it could go out twice.
  A failed POST keeps text, destination, priority and signature choice. The time limit comes from the contract owner.
- **F2:** the raw `0x40` frame reaches the MeshCom 5 service on its own way with id, sender and destination of the same frame, decoded strictly, never
  through the shared message dict, and replaces the `ble_notification` subscription. Stored and shown text stays as today.
- **F4:** same transfer number, again every 10 s, at most 10 minutes, state "waiting", can be cancelled; separate from the counter for a silent node.
- **F5:** `is_blocked(sender)` injected in `wiring.py`, same rule as `is_callsign_blocked`. An offer is answered with `CANCEL` and shows nothing. Objects of a
  station blocked later are hidden in list, content and events, not deleted; a running transfer is cancelled. Its keys and proofs are ignored.
- **F6:** the LAN guard goes. POST needs `Content-Type: application/json` (415 otherwise); DELETE always causes a preflight and needs nothing.
  ADR-0026 names what stays open: anyone who reaches McApp, and DNS rebinding, can sign and can replace or confirm keys.
- **F3:** the EMCOM marker is tested first, before blocked texts. The blocklist stays in front of it.
- **Release switch:** MeshCom 5 is on when `mc5/preview.json` exists or `MC5_RADIO_TESTED` is true. Development builds ship every `.json`, production builds
  ship only three named ones, so production has it off by itself and a hotfix release is never held up. A packaging test pins both.

## Shared resources

Docker build: 1a only. Demo stack (port 2981, 5197, 18081): orchestrator only. Writers run their own spec files; full gates at the wave gate.

## Acceptance, one real check per wave

| Wave | Check                                                                                                                                                                                                                                                  |
| ---- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 1    | Encoder and decoder against a native build of the same commit: same frame count, at least 99 % equal bits, same result for two runs in a row; resampler: 1 kHz tone kept, 6 kHz tone down by at least 40 dB                                            |
| 2    | Built app behind a real Caddy, Chrome with a fake microphone file: record, listen, send; the simulated node gets the bytes; play in the second browser. 390 px and desktop. No HTTPS: explanation                                                      |
| 3    | Each fix red before, green after. F2 and F9: text over two parts cut at a space, also over counter 999 to 0, hash equals an independent calculation. Cross-origin POST refused, proxy name accepted                                                    |
| 4    | Simulated node refuses, stays silent, answers late, for `*`, a group and one station: the text shows its right state, survives a reload and can be sent again                                                                                          |
| 5    | An `[EMCOM] ` text from a hidden topic is visible and counted as unread; from a blocked station it is not                                                                                                                                              |
| 6    | Done: gate of both repos green, dev release, deployed, schema v50, no warnings. The node of mcapp.local (4.41a, 2026-12-18) has no MeshCom 5, so the functions stay hidden there. Open: recording on a phone, needs a node with the MeshCom 5 firmware |
| 7    | Voice of 60 s direct and over one relay, digest right; McApp and phone app each confirm the signature of the other                                                                                                                                     |

## Permissions needed

Commits on `mc5-app` (both repositories) and on `development` in mc-chat; `git subtree pull` of the contract from mc-chat into MCProxy (wave 5);
in wave 6: merge into `development`, push of the three repositories, dev release with deployment to mcapp.local. Nothing transmits before wave 7.
The push of mc-chat also publishes its waiting commit `4b5f3aa` (message archive). mc-chat on rpizero is not deployed by this plan; until then its
unread count can differ for EMCOM texts.

## Open with the contract owner

Voice layout, time limit for a missing `SENT`, how an app refuses an offer, the grouping rule for parts (modulo 1000).

## Risks

- **EMCOM marker as a spam door:** anyone can write `[EMCOM] ` in front of a text and passes the filters. Then only blocking the station helps.
- **Development builds ask the node once** for MeshCom 5 (`QUERY`). Old firmware ignores it.
- **iPhone:** Safari stops the microphone when the app goes to the background. The recording up to then is kept. Needs a check by the operator.
- **Voice quality:** Codec2 1200 is made for speech at 8 kHz; noise makes it hard to understand. That is why the dialog plays the coded result.
- **API changes after the bench:** wave 7 can bring rework.
