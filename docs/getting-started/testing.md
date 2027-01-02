# Test what a panel does

`ferrule check` tells you when you forgot a connection. A test tells you that the pump stops when someone pushes the emergency stop. You write it in Python beside the drawing: push a button, then look at what has power.

## The drawing

This is `transfer.py`, a pump that a person or a float switch runs:

```python
from ferrule import *
from ferrule.hardware.generic import (
    Breaker, Contactor, EStop, LimitSwitch, Motor, Overload, Pushbutton, Selector, SolenoidValve, TimerRelay,
)

Project("Transfer pump")

panel = Location("Panel")
field = Location("Field")

with panel:
    L1, L2, L3    = Rail.supply("L1", "L2", "L3", volts="480vac")
    X, N          = Rail.supply("X", neutral="N", volts="120vac")
    PE            = Rail.earth("PE")
    pump_breaker  = Breaker("CB1", "Pump", poles=3)
    pump_overload = Overload("OL1", "Pump")
    pump_starter  = Contactor("M1", "Pump", aux="NO NO").mount(pump_overload)
    valve_timer   = TimerRelay("TR1", "Valve", on_delay="5 s")
    estop         = EStop("ES1", "Emergency stop")
    mode          = Selector("SS1", "Pump", positions="HAND OFF AUTO", contacts="HAND AUTO")
    start         = Pushbutton("PB1", "Start", contacts="NO")

with field:
    pump          = Motor("MTR1", "Pump").pin(Earth, PE)
    tank_high     = LimitSwitch("LS1", "Tank high")
    valve         = SolenoidValve("SV1", "Outlet")

with Sheet("Power"):
    with power(L1, L2, L3), wire(pump_breaker, pump_starter, pump_overload):  load(pump)

with Sheet("Control"):
    with power(X, ret=N):
        with wire(
            estop.nc,
            Or(And(mode.hand, Or(start, pump_starter.aux[1])), And(mode.auto, tank_high.no)),
            pump_overload.trip.nc,
        ):
            load(pump_starter)
        with wire(pump_starter.aux[2]):  load(valve_timer)
        with wire(valve_timer.no):       load(valve)
```

![The Control sheet, with the emergency stop ahead of the HAND and AUTO branches, the timer and the valve](../images/testing-control.svg)

## The tests

Write the tests in `test_transfer.py`, in the same folder:

```python
from ferrule import Panel

import transfer
from transfer import estop, mode, pump, pump_overload, start, tank_high, valve


def test_the_start_button_seals_in():
    with Panel(transfer) as panel:
        panel.set(mode.hand)
        panel.press(start)
        assert panel.on(pump)


def test_the_estop_stops_the_pump():
    with Panel(transfer) as panel:
        panel.set(mode.hand)
        panel.press(start)
        panel.flip(estop)
        assert not panel.on(pump)
        panel.flip(estop)                # pull it out again
        assert not panel.on(pump)


def test_the_float_runs_the_pump_in_auto():
    with Panel(transfer) as panel:
        panel.set(mode.auto)
        assert not panel.on(pump)
        panel.flip(tank_high)
        assert panel.on(pump)
        panel.flip(pump_overload)
        assert not panel.on(pump)
```

A test names the devices as the rows do: `mode.hand`, `pump_starter.aux[2]`, `plc.y[1]`. Import them from the drawing.

`Panel(transfer)` is the panel at rest. The supplies are on, the breakers are closed, and nobody touches a button. A selector switch with three positions stands in the middle one. A switch with two stands in the first that has no spring return. Each `Panel` starts there, so one test never changes another. When the drawing has an error, `Panel` prints it as `ferrule check` does, and the test fails.

Some names need care:

- When the drawing has several files, `Panel` takes the one that you give to `ferrule check`. The files import each other by their full names, `from devices import *` and not `from .devices import *`.
- Give each drawing of a project a file name of its own. With two files called `line.py` in two folders, Python gives both tests the first one.
- If a device has the same name as the file, as `pump` in `pump.py`, write `import pump as drawing` and `Panel(drawing)`.
- pytest takes a name that starts with `test_` for a test. So don't import a lamp test button by its name. Write `transfer.test_button`.

## Everything that has power

`panel.on(pump)` asks about one load. `panel.powered()` is the set of every load that has power, so a test can also catch a load that you didn't think of. Add these two to `test_transfer.py`:

```python
from transfer import pump_breaker


def test_the_estop_turns_everything_off():
    with Panel(transfer) as panel:
        panel.set(mode.hand)
        panel.press(start)
        panel.wait()
        panel.flip(estop)
        assert not panel.powered()


def test_the_pump_breaker_turns_off_only_the_pump():
    with Panel(transfer) as panel:
        panel.set(mode.hand)
        panel.press(start)
        before = panel.powered()
        panel.flip(pump_breaker)
        assert before - panel.powered() == {pump}
```

If somebody later wires a valve ahead of the emergency stop, the first test fails. When a lamp and a supply may stay on, write `assert panel.powered() == {lamp, supply}`.

Compare the set with `==`, `-`, `&` and `in`. Don't turn it into a `list` or a `set` first, because Python then doesn't find a part such as `beacon.red` in it.

`panel.loads()` is the set of every load, with power or without. To see what is off, print `panel.loads() - panel.powered()`. A PLC and a power supply are loads. Neither set has these three, and it is an error to look for one there:

- an input. Ask `panel.on(plc.x[1])` instead.
- a load that nothing in the drawing feeds, such as a spare coil.
- a suppressor. That is a `Suppressor`, or a part with the name `suppressor` in a device type that draws it as a plain box, such as `module.suppressor[1]` of an `RS4N_DE`.

## Run them

Add pytest to the project once, and run the tests:

```bash
uv add --dev pytest
uv run pytest
```

When an `assert` fails inside the `with Panel(...)` block, pytest also prints what the test moved and what has power. A fixture that holds the `with` doesn't print this, so write the `with` in the test. For a test that starts the pump and then says `assert not panel.on(pump)`, it prints:

```text
assert not True
 +  where True = on(pump)
 +    where on = Panel(transfer).on
moves: set(mode.hand), press(start)
on: pump_starter, valve_timer, pump
```

## The words

| Write | What happens |
|---|---|
| `panel.flip(estop)` | the device moves to its other position and stays there. The next `flip` moves it back |
| `panel.press(start)` | someone pushes the button and lets go. An emergency stop, a maintained button, a breaker, a fuse or an overload stays where you put it, so use `flip` for it |
| `panel.set(mode.auto)` | the selector switch turns to this position and stays there, also when it has a spring return. Set it back yourself |
| `panel.wait()` | every timer finishes |
| `panel.on(pump)` | True when the device has power: a motor, a coil, a lamp, a power supply or an input |
| `panel.powered()` | the set of every load that has power |
| `panel.loads()` | the set of every load of the drawing, with power or without |

`flip` moves all contacts of a device, and those of the blocks on it. It turns a breaker off with its auxiliary contacts, and it trips an overload. `panel.flip(tank_high, estop)` moves both at the same moment.

You can't flip a relay that a row feeds. Flip what feeds it, and the relay follows.

The drawing doesn't have the program of a PLC or the settings of a drive. So a test plays their part: `panel.flip(plc.y[1])` turns on an output, and `panel.flip(drive.output)` runs the drive. A drive doesn't follow its RUN input in a test. Check the input with `panel.on(drive.run)`, and flip the output yourself.

[`examples/pump/test_pump.py`](../../examples/pump/test_pump.py) tests a pump that a PLC runs.

## Timers

No time passes in a test until you write `panel.wait()`. Then every timer that is timing finishes, and so does each timer that it starts:

```python
def test_the_valve_opens_after_the_pump_starts():
    with Panel(transfer) as panel:
        panel.set(mode.hand)
        panel.press(start)
        assert not panel.on(valve)
        panel.wait()
        assert panel.on(valve)
```

## What a test can't tell

A test shows what the wiring does after the moves that you wrote. It says nothing about a move that you didn't write, a contact that welds shut, the program of the PLC, or how long a timer takes. It doesn't show that a machine is safe.

A device is on or off. ferrule doesn't work out how much voltage or current it gets, so a few circuits come out differently from the real panel:

- A resistor beside an open contact passes nothing. A motor that starts through resistors is off until the contacts beside them close. A contactor that holds in through a resistor beside its own NC contact stops the test with an error, because it never comes to rest.
- Two loads are off when they are in series only while a contact is open.
- Separate heaters that a contactor joins in star are off when their supply has a neutral and a contact can also feed the star point. The windings of one motor are on.
- A load between two live supplies is off when only a fuse or a contact joins the 0 V of one to the 0 V of the other. It is on when a wire joins them.
- A capacitor passes DC as a wire does.

The contact of a device with a supply of its own, such as a photo sensor with a relay output, stays where the test put it. When the device loses its supply, flip the contact yourself.
