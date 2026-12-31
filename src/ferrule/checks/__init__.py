"""The checks: each one a function that reads the resolved model and returns findings.

`CHECKS` lists the checks, in the order their findings are reported for one
line. `ADVICE` lists those that run only when the build has no error. A
check reads the Model only, so a test can run one alone:

    findings = two_sources(resolve(project, collect(project), lock))

Two checks are exceptions. `data_file` reads the data files of ferrule.data
and returns the same findings for every model. `ends_meet` is not in
`CHECKS`. `run_checks` runs it after them, because it leaves out the rows
that they report.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from ferrule.checks.capacity import capacity
from ferrule.checks.channels import channels
from ferrule.checks.connectors import cable_crowded, cable_open, connectors
from ferrule.checks.contactors import contactors_both_on, kept_live, motor_lines, output_fed
from ferrule.checks.contacts import contacts_unused
from ferrule.checks.data import data_file
from ferrule.checks.details import two_details
from ferrule.checks.devices import device_rules, stack_depth, unguarded
from ferrule.checks.headers import branch_twice, or_always_closed, or_jumpered
from ferrule.checks.inrush import coil_inrush
from ferrule.checks.lock import lock_chains, lock_layout, lock_terminals
from ferrule.checks.motors import contactor_hp, motor_phases, overload_range
from ferrule.checks.names import (
    lock_contradicts,
    lock_renumbered,
    lock_stale,
    name_two_points,
    number_no_wire,
    number_on_rail,
    two_names,
)
from ferrule.checks.nesting import not_tapped
from ferrule.checks.pins import (
    chained,
    contact_twice,
    device_unused,
    link_left_out,
    mount_location,
    not_started,
    outputs_both_on,
    paths_meet,
    rows_joined,
    screw_full,
    spare_connected,
    spare_notes,
    unconnected_pins,
)
from ferrule.checks.points import (
    both_grounded,
    bypassed,
    conflicting_pins,
    earth_bonds,
    earth_on_supply,
    fed_by_itself,
    joined_apart,
    on_earth_rail,
    pin_fed_twice,
    rets_apart,
    shared_minus,
    two_sources,
)
from ferrule.checks.polarity import polarity, source_reversed
from ferrule.checks.protection import protection_current, wire_gauge
from ferrule.checks.rated import rated_current
from ferrule.checks.ratings import part_twice, rating_differs
from ferrule.checks.references import reference_supply
from ferrule.checks.repeats import ends_meet, row_twice
from ferrule.checks.sheets import sheet_clash, symbol_unknown
from ferrule.checks.shorts import short_when_closed
from ferrule.checks.signals import signal_mismatch
from ferrule.checks.strips import (
    bar_cut,
    screw_not_fed,
    spare_wired,
    strip_tag,
    strip_too_small,
    terminal_full,
    terminal_not_fed,
    terminal_not_started,
)
from ferrule.checks.supplies import same_supply, supplies_apart
from ferrule.checks.unrated import rating_missing
from ferrule.checks.volts import lines_not_ac, tolerance_unlisted, volts_mismatch, volts_missing
from ferrule.checks.windows import sensor_current, unconnected_windows, window_jumper
from ferrule.findings import Finding
from ferrule.model import Model

Check = Callable[[Model], list[Finding]]

CHECKS: tuple[Check, ...] = (
    data_file,
    sheet_clash,
    mount_location,
    connectors,
    cable_open,
    cable_crowded,
    device_rules,
    stack_depth,
    channels,
    contact_twice,
    row_twice,
    branch_twice,
    or_always_closed,
    or_jumpered,
    rows_joined,
    kept_live,
    output_fed,
    paths_meet,
    outputs_both_on,
    not_started,
    strip_tag,
    terminal_not_fed,
    screw_not_fed,
    terminal_not_started,
    spare_wired,
    terminal_full,
    screw_full,
    chained,
    strip_too_small,
    bar_cut,
    lock_terminals,
    lock_chains,
    conflicting_pins,
    pin_fed_twice,
    rets_apart,
    joined_apart,
    lock_stale,
    two_names,
    two_details,
    number_on_rail,
    lock_contradicts,
    lock_renumbered,
    number_no_wire,
    name_two_points,
    two_sources,
    both_grounded,
    shared_minus,
    on_earth_rail,
    earth_on_supply,
    earth_bonds,
    bypassed,
    short_when_closed,
    fed_by_itself,
    same_supply,
    supplies_apart,
    reference_supply,
    tolerance_unlisted,
    lines_not_ac,
    volts_mismatch,
    signal_mismatch,
    polarity,
    source_reversed,
    rating_differs,
    part_twice,
    capacity,
    rated_current,
    protection_current,
    wire_gauge,
    motor_phases,
    contactor_hp,
    overload_range,
    unguarded,
    contactors_both_on,
    device_unused,
    symbol_unknown,
    spare_connected,
    spare_notes,
    contacts_unused,
    unconnected_pins,
    unconnected_windows,
    window_jumper,
    sensor_current,
    link_left_out,
    lock_layout,
)


# The checks that advise on a drawing that is otherwise right. They run only on a build with no
# error. With an error, a row may be missing from the build. A total that says what a part needs
# would then be too low, and a line would be missing at a motor.
ADVICE: tuple[Check, ...] = (not_tapped, volts_missing, rating_missing, coil_inrush, motor_lines)


def run_checks(model: Model, others: Sequence[Finding] = ()) -> list[Finding]:
    """Return the findings of every check in `CHECKS` on *model*, and of `ADVICE` with no error.

    *others* holds the findings of the recorder, the lock and the collector.
    An error among them, or from a check in `CHECKS`, leaves out `ADVICE`.
    """
    found = [each for check in CHECKS for each in check(model)]
    found += ends_meet(model, found)
    if any(each.level == "error" for each in (*others, *found)):
        return found
    return found + [each for check in ADVICE for each in check(model)]
