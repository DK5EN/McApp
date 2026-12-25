# Join the parts of a long message (display only)

Campaign doc and resume point. After a compaction re-read `~/.claude/skills/orchestrate-waves/SKILL.md`
and its reference for the next step. Request: operator handover "show the parts of a long message as one
message", 2026-12-25.

Start: MCProxy `d87640b`, webapp `d1fce1f`, both trees clean, branch `development`. No push, no release,
no deploy without an explicit go.

## Decisions

- **The join sits in `partitionMessagesByDst`** (webapp `stores/messages/predicates.ts`): after the
  "does it belong to this view" guards, before the hide rules. Search, copy, block, hide, scroll window,
  scroll memory and the summary then see one message without own code.
- **Hide rules judge the whole text**: all topics together, best info score, `human` if one part is.
- **Unread is corrected in the webapp** (`computeAllDstData`). The servers count every part; the webapp
  subtracts the surplus of the parts it has loaded. Works for MCProxy and mc-chat.
- **15 minutes for groups and personal messages alike**, as in the firmware.
- **An own text with a missing part is neither sent nor delivered**; a failed part still wins.
- **The last row of a conversation marks read up to a late part further up** (`useLateParts.ts`), else a
  late part leaves a badge nobody can clear. The grown bubble itself does not. A bubble
  taller than the screen counts as read once it fills half of it.
- **A single part stays as sent** (`(1/2) ...`) when it is personal without a `{NNN` counter (store node
  case), when its partner may be on an older page, or when the partner is there with a counter that does
  not follow on. An uncertain gap inside a joined text shows `…`.
- **Signature mark: the worst part wins**, so a wrong key in part 2 is never hidden by part 1.
- Backend: `echo_id` is filled from the duplicate copy AND sent to clients; it was never on the wire.
- mc-chat needs no change (8-digit hex `msg_id`, `{NNN` stays in the text; checked 2026-12-25).

## Wave 1 (parallel, disjoint files)

| Task                | Files                                                                                                                                                                                                     | Agent              |
| ------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------ |
| Pure module, types  | webapp `utils/longText.ts`, `types/message.ts`                                                                                                                                                            | orchestrator, done |
| A backend `echo_id` | `storage/ingest.py`, new `storage/echo_id_fill_tests.py`, `scripts/run_startup_tests.py`                                                                                                                  | Sonnet medium      |
| B module tests      | webapp `utils/__tests__/longText.spec.ts`                                                                                                                                                                 | Sonnet medium      |
| C chat view         | webapp `ChatBubble`, `ChatContainer`, `Mc5ProofMark`, new `ChatLongTextParts`, `useMessageAcks`, `usePendingBubbles`, `useLongTextGrowth`, `useReadMarker`, their specs                                   | Sonnet medium      |
| D store             | webapp `stores/messages.ts`, new `stores/messages/enrich.ts`, `predicates.ts`, `sidebar.ts`, new `stores/messages/longTextUnread.ts`, `useHiddenMessages.ts`, `services/messageProcessor.ts`, their specs | Sonnet medium      |

## Gate

Cheap checks, Opus advisor, mutation of the sharpest tests, `./scripts/gate.sh`, browser check at phone and
desktop width with the real example, commit per repository.

## Status

Wave 1 and the rework of the advisor list are done. Browser check: webapp `e2e/long-text.spec.ts` (real
example, late part, read mark; phone and desktop). Not released, not deployed.

## Left out on purpose

- Push notifications stay per part.
- The total count in the sidebar stays per stored message.
- The unread correction covers only the parts loaded in the browser.
- Parts from an old store node over Bluetooth only cannot be matched.
