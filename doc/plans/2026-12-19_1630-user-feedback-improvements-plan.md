# User feedback improvements: campaign plan

Source: `~/Desktop/McApp-improvements-2026-12-19.md`. Base: MCProxy `c5c0ce7`, webapp `917040a`, both clean.
Status: DONE 2026-12-19. Shipped as dev pre-release v2.2.3-dev.2, live on mcapp.local and checked there read-only at 390 and 1280 px. Open items: backlog B32. The installer check reaches new users with the next production release.

## Operator decisions (2026-12-19)

- Scope: items 2, 3, 4, 5, 7 and the offline half of 6. Item 1 waits for the firmware (INET-FLAG-01). Advance map download goes to the backlog.
- "Show all" ends when the conversation is left or the app reloads. Nothing is stored.
- Quote form: `@CALL "first words.." ` in groups, `"first words.." ` in direct messages.
- Finish line: commits on `development`, push, dev pre-release, install on mcapp.local, browser check there. No production release.

## Wave 1: five writers, disjoint files

| Id  | Item | Exclusive files (webapp unless noted)                                                                                                                                                                |
| --- | ---- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| A   | 2    | `stores/messages/predicates.ts`, new `composables/useHiddenMessages.ts`, new `components/chat/HiddenMessagesBar.vue`, `components/chat/ChatContainer.vue`, new specs for these                       |
| B   | 4, 5 | `components/chat/ChatBubble.vue`, new `components/chat/ChatBubbleMenu.vue`, `composables/useComposerPrefill.ts`, new `utils/quoteText.ts`, `components/chat/ChatInput.vue`, reply/prefill/copy specs |
| C   | 3    | `views/HelpView.vue`, `data/helpContent.ts`, new `data/gettingStarted.ts`, new `components/help/HelpGettingStarted.vue`, `types/help.ts`, new specs                                                  |
| D   | 6    | `components/positions/PositionsMap.vue`, `PositionListPanel.vue`, new `MapOfflineNotice.vue`, new `utils/bearing.ts`, `composables/useMapLibre.ts`, their specs                                      |
| E   | 7    | MCProxy: `README.md`, `bootstrap/mcapp.sh`, new `scripts/bootstrap_arch_tests.py`, `scripts/run_startup_tests.py`                                                                                    |

Orchestrator only: this plan, `doc/backlog.md`, both `CLAUDE.md`, size baselines, all git.
Not touched: `stores/messages.ts` (pinned), `sendQueueStore.ts`, `sw.ts`, vendored subtrees, vector corpora.

### Design rules

- A: one pass returns visible list plus hidden count; `filterMessagesByDst` keeps its signature and result. Only blocked texts and classifier verdicts count; protocol frames, duplicates and other conversations do not. Conversation summary and unread counts keep ignoring hidden messages. Bar: "N messages hidden" + "Show all" / "Hide again", counts loaded messages, resets on conversation change.
- B: menu moves out of `ChatBubble.vue` first. Direct-message reply goes to the SENDER's full call, only for messages addressed to the own base call. Quote: at most 20 UTF-8 bytes of text, cut on grapheme borders, line breaks to spaces, inner `"` to `'`, a leading `@CALL` or older quote removed first, `..` only when cut. "Send again" on all own messages except `!` commands (the composer turns these into the command palette); ack suffix stripped; with a non-empty draft it changes nothing and shows a toast. Nothing is ever sent automatically.
- C: English, McApp symbols read from the real components, both backends, no legal information, EMCOMM its own section, search finds entries. Source: FAQ and section 4 of `~/Desktop/MeshCom-Kritik-und-Antworten-2026-12-19.html`.
- D: notice on the map when offline or tiles fail; list shows distance and bearing (`12 km NE`); markers and list work without tiles. No tile download code.
- E: refuse a 32-bit userland (`dpkg --print-architecture`, not `uname -m`: a 32-bit OS can run a 64-bit kernel) on a FRESH install before anything changes. An existing 32-bit install only gets a warning, so updates do not break running boxes. README table "Will it run on my Pi?".

### Rules added after the plan review

- Pinned files may not grow. Extract first: `ChatContainer.vue` (jump pill or divider logic), `ChatInput.vue` (prefill watcher into `useComposerPrefill.ts`), `PositionListPanel.vue` (distance/bearing helper), `PositionsMap.vue` (locator code), `mcapp.sh` (trim along a function border). New files for this belong to the same row.
- A: the composable calls `predicates.ts` directly with the inputs of `getFilteredMessagesFor`, promoted and demoted hashes included. "Show all" raises `displayCount` by N up to `RENDER_WINDOW`. Both toggles keep the reading position (re-pin to the nearest row that stays visible). If everything is hidden: "All N messages are hidden by your filters", no setup checklist. The "new messages" divider counts only normally visible rows. During a search N counts hidden matches.
- B: with a non-empty draft and a different destination, Reply and Reply with quote change nothing and show a toast, like Send again. The menu entry depends on a reply destination, not on a non-empty prefill. No quote entry when nothing is left to quote. Send again never translates again.
- C: new entries count in the search result and its empty state, and stay out of `commandSections` (the command palette reads it). Labels fixed for all briefs: "N messages hidden", "Show all", "Hide again", "Reply", "Reply with quote", "Send again".
- D: the loading cover lifts when offline, on real tile failure, or after a short timeout. Only network errors and 5xx count as failure, several are needed, a loaded tile clears it; aborted requests and a single 404 do not count. No bearing without an own position or at 0 km.
- E: the check sits in `mcapp.sh` after `require_root` and before the log starts, because libs load later and an old `--tag` would lack a new lib function. Refuse `armhf`, `armel`, `i386`; a missing `dpkg` passes. Fresh means no config file. Real run in a throwaway container with a fake `dpkg`, never with sudo on the Mac.
- Writers run only their own specs, eslint and prettier on own files, and the size check. Typecheck, full suites, build and e2e belong to the orchestrator, one at a time.
- Browser checks use Playwright with the mocked backend and blocked tile hosts. On mcapp.local: use an already read chat, do not change the stored filters, send nothing on air.
- Release: commit this plan, fetch tags, check for automatic commits before the push. The installer check reaches new users only with the next production release, because the documented command uses `main`.
- Items 4 and 5 share files and get one commit.

### Acceptance checks on the real surface

| Id  | Check                                                                                                                                           |
| --- | ----------------------------------------------------------------------------------------------------------------------------------------------- |
| A   | Browser 390 and 1280 px: hide beacons, bar shows N, Show all adds N to the filtered list (fixture below the render cap), switching chats resets |
| B   | Browser: reply in DM sets the sender as destination; quote counted; Send again fills, sends nothing                                             |
| C   | Browser 390 px: no sideways scroll, search "cloud" finds the symbol entry                                                                       |
| D   | Browser with tile hosts blocked: notice visible, stations, distance and bearing usable                                                          |
| E   | Real `mcapp.sh` with faked `dpkg` armhf: non-zero exit, one clear sentence, no file written                                                     |

## Gate and release

Size, format, lint, typecheck, targeted tests; Opus advisor per repo diff; red/green proof of the key tests by the orchestrator; `scripts/gate.sh`; `test:e2e`; browser checks; one commit per item (4 and 5 together).
Then push both repos, `/dev-release`, install on mcapp.local, repeat the browser checks on https://mcapp.local without sending anything on air.

Agents: five `implementer` (Sonnet 5.5, medium), one advisor (Opus 5.5, medium), rework Sonnet 5.5 high. At most one full vitest run at a time.
