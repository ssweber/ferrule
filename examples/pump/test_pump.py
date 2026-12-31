"""Tests of the pump panel. Run them with `uv run pytest examples/pump`.

The drawing doesn't have the program of the PLC. So a test flips Y1 where the
program would turn it on, and looks at the inputs that the program reads.
"""

from ferrule import Panel

import pump as drawing
from pump import (
    door_switch, plc, power_supply, pump, pump_breaker, pump_overload, pump_starter, supply_breaker, tank_float,
)


def test_y1_starts_the_pump():
    with Panel(drawing) as panel:
        assert not panel.on(pump)
        panel.flip(plc.y[1])
        assert panel.on(pump)
        assert panel.on(plc.x[3])                    # the PLC sees the starter pull in


def test_an_overload_stops_the_pump():
    with Panel(drawing) as panel:
        panel.flip(plc.y[1])
        panel.flip(pump_overload)
        assert not panel.on(pump)
        assert not panel.on(plc.x[3])


def test_the_plc_reads_the_door_and_the_tank():
    with Panel(drawing) as panel:
        panel.flip(door_switch)
        assert panel.on(plc.x[1])
        assert not panel.on(plc.x[2])
        panel.flip(tank_float)
        assert panel.on(plc.x[2])


def test_the_starter_pulls_in_with_the_pump_breaker_off():
    with Panel(drawing) as panel:
        panel.flip(pump_breaker)
        panel.flip(plc.y[1])
        assert panel.on(pump_starter)
        assert not panel.on(pump)


def test_the_supply_breaker_stops_everything():
    with Panel(drawing) as panel:
        panel.flip(plc.y[1])
        panel.flip(supply_breaker)
        assert not panel.on(power_supply)
        assert not panel.on(plc)
        assert not panel.on(pump)
