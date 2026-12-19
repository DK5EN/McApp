"""De-spam of the BLE register reconciler's "missing TYPs" WARNING (pure move out of main.py)."""

from dataclasses import dataclass

from .logging_setup import get_logger

# Steady cadence of the register-completeness reconciler
# (see MessageRouter.arm_ble_register_reconciler).
BLE_RECONCILE_STEADY_INTERVAL_S = 600.0

# Consecutive identical steady-cadence "missing TYPs" observations before the
# reconciler's de-spam state machine (see _log_missing_registers_despammed)
# escalates from a repeating WARNING to exactly ONE escalation WARNING and
# then goes quiet (DEBUG only) for as long as the set stays unchanged. In
# wall-clock terms that is BLE_RECONCILE_ESCALATION_THRESHOLD *
# BLE_RECONCILE_STEADY_INTERVAL_S = 6 * 600s = 1 hour: long enough that this
# is clearly not a hydration sweep still catching up or a replay still
# landing, short enough that whoever is on shift when it starts still sees
# it. THE MOTIVATING CASE: a firmware bug made one register permanently
# unparseable and the un-de-spammed reconciler logged the identical
# unactionable "missing TYPs ['I']" WARNING every 10 minutes for over 9 hours
# (55 times) with nothing pointing at the real cause, which was visible only
# in a different systemd unit's journal (ble_service dropping the frame as
# truncated) -- see _log_missing_registers_despammed for where that pointer
# now lives.
BLE_RECONCILE_ESCALATION_THRESHOLD = 6

logger = get_logger("mcapp.main")  # the log source these lines always had


@dataclass
class _ReconcileCheckResult:
    """Outcome of one `MessageRouter._reconcile_check_once` call.

    `missing` carries the still-incomplete register set back to
    `_run_ble_register_reconciler`'s de-spam state machine ONLY when this
    check landed at steady cadence with the link CONNECTED and registers
    still missing -- the one case that state machine needs to see. Every
    other outcome (no client, link not CONNECTED/CONNECTING, cache complete,
    link stuck CONNECTING, or a check that has not yet reached steady
    cadence) carries None: there is nothing to de-spam, either because the
    condition already resolved a different way or because silence at this
    cadence step was always the correct behaviour, unchanged from before this
    de-spam mechanism existed.
    """

    keep_looping: bool
    missing: frozenset[str] | None = None


@dataclass
class _ReconcileMissingRegistersDespam:
    """De-spam state for the "missing TYPs" steady-cadence WARNING, scoped to
    ONE `_run_ble_register_reconciler` run -- a fresh call always constructs
    a fresh instance, so re-arming the reconciler (`arm_ble_register_reconciler`)
    always re-arms the WARNING too, exactly as if the condition were new.

    `last_missing` is the most recently observed missing set at steady
    cadence. `repeat_count` counts consecutive steady-cadence observations of
    THAT set, starting at 1 on the observation that logged the initial
    WARNING. `escalated` latches once the single escalation WARNING has fired
    for the current set, so nothing above DEBUG logs again until the set
    changes (which resets all three fields, see
    `_log_missing_registers_despammed`).
    """

    last_missing: frozenset[str] | None = None
    repeat_count: int = 0
    escalated: bool = False


def _log_missing_registers_despammed(
    reason: str, missing: frozenset[str], state: _ReconcileMissingRegistersDespam
) -> None:
    """Log one steady-cadence "missing TYPs" observation at the right level,
    mutating `state` in place. Free function (not a MessageRouter method)
    because it needs no instance state beyond what `_run_ble_register_reconciler`
    already tracks locally and passes in -- see that method's docstring for
    why the state itself lives there and not on the router.

    A NEW or CHANGED missing set always logs WARNING immediately (an operator
    must still see the first occurrence of any given failure mode promptly,
    same as before this de-spam mechanism existed) and resets the run to
    repeat_count=1, escalated=False. An UNCHANGED set logs DEBUG on every
    repeat until repeat_count reaches BLE_RECONCILE_ESCALATION_THRESHOLD, at
    which point it logs exactly ONE escalation WARNING naming the likely
    cause -- the register is most likely being received by ble_service and
    then discarded as unparseable, not lost on the wire, per the incident
    BLE_RECONCILE_ESCALATION_THRESHOLD's docstring records -- and points at
    `journalctl -u mcapp-ble.service` for the "Dropped BLE register update"
    line that names it. After that it latches to DEBUG for as long as the set
    stays unchanged, so the operator who already saw the escalation is never
    shown it again for a condition that has not changed.
    """
    if missing != state.last_missing:
        state.last_missing = missing
        state.repeat_count = 1
        state.escalated = False
        logger.warning(
            "BLE register cache incomplete, missing TYPs %s (%s)", sorted(missing), reason
        )
        return

    state.repeat_count += 1

    if state.escalated:
        logger.debug(
            "BLE register reconciler (%s): missing TYPs %s still unchanged since "
            "escalation (observation %d)",
            reason,
            sorted(missing),
            state.repeat_count,
        )
        return

    if state.repeat_count < BLE_RECONCILE_ESCALATION_THRESHOLD:
        logger.debug(
            "BLE register reconciler (%s): missing TYPs %s unchanged "
            "(%d/%d steady-cadence observations before escalation)",
            reason,
            sorted(missing),
            state.repeat_count,
            BLE_RECONCILE_ESCALATION_THRESHOLD,
        )
        return

    state.escalated = True
    persisted_minutes = state.repeat_count * BLE_RECONCILE_STEADY_INTERVAL_S / 60.0
    logger.warning(
        "BLE register cache still missing TYPs %s after %d consecutive steady-cadence "
        "checks (~%.0f min, %s) -- this register is most likely being RECEIVED by "
        "ble_service and then discarded as unparseable, not lost on the wire; check "
        "`journalctl -u mcapp-ble.service` for a 'Dropped BLE register update' entry. "
        "This will keep being retried but will not warn again unless the missing set "
        "changes.",
        sorted(missing),
        state.repeat_count,
        persisted_minutes,
        reason,
    )
