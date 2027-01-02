# ferrule cheat sheet

You write what connects, and ferrule draws the panel. New to it? Start with the [quickstart](https://pyrung.com/ferrule/getting-started/quickstart/). The [device pages](https://pyrung.com/ferrule/devices/) show every type with its options. In a terminal, `python -c "from ferrule.hardware import generic; print(*generic.__all__)"` lists the types, and `python -m pydoc ferrule.hardware.generic.Contactor` prints the help of one. In a uv project, write `uv run` before each command of this page.

The Python blocks of this page, put together in order, are one file that builds. The examples are not designs to build from.

## How to work

1. Run `ferrule check panel.py` after each change, and the tests if there are any.
2. Never guess a connection, a motor current or a part number. Read the nameplate or the spec sheet, or ask.
3. After a change to a safety circuit, write a test that starts the machine and then flips the e-stop (see Tests). Compare `panel.powered()` with the loads that may stay on.
4. Don't edit the lock by hand unless a finding tells you to. Run `ferrule lock panel.py` only when the person who owns the drawing asks for it. After that, a wire keeps its number when the drawing changes around it.

## A complete drawing

```python
from ferrule import *
from ferrule.hardware.generic import Breaker, Contactor, Motor, Overload
from ferrule.hardware.generic import PilotLight, PowerSupply, Pushbutton

drawing = Project("Mixer", customer="Acme Foods", job="1042")

panel   = Location("Panel")
machine = Location("Machine")

with panel:
    L1, L2, L3     = Rail.supply("L1", "L2", "L3", volts="480vac")
    PE             = Rail.earth("PE")
    mixer_breaker  = Breaker("CB1", "Mixer", poles=3)
    supply_breaker = Breaker("CB2", "24V supply", poles=3)
    power_supply   = PowerSupply("PS1", volts_in="480vac", volts_out="24vdc", phases=3).pin(Earth, PE)
    DC_24V, DC_0V  = power_supply.pos("24vdc"), power_supply.neg("0vdc")
    overload       = Overload("OL1", "Mixer")
    starter        = Contactor("M1", "Mixer", aux="NO NO").mount(overload)
    stop           = Pushbutton("PB1", "Stop", contacts="NC")
    start          = Pushbutton("PB2", "Start", contacts="NO")
    running        = PilotLight("PL1", "Mixer runs", color="green")
with machine:
    mixer          = Motor("MTR1", "Mixer").pin(Earth, PE)

with Sheet("Power"):
    with power(L1, L2, L3):
        with wire(mixer_breaker, starter, overload):  load(mixer)
        with wire(supply_breaker):                    load(power_supply)

with Sheet("Control"):
    with power(DC_24V, ret=DC_0V):
        comment("Runs until Stop")
        with wire(stop.nc, Or(start, starter.aux[1]), overload.trip.nc):  load(starter)
        with wire(starter.aux[2]):                                        load(running)
```

- Declare each device once, with its tag and a description, in the location where it is mounted.
- Put a setting on a second line of the description: `PressureSwitch("PS2", "Lube pressure\ncloses at 40 psi")`.
- Read a row from left to right, like the schematic.
- Every pin needs an answer: a row, `.pin()` or `.spare()`. ferrule never guesses a connection, and reports what is missing. A contact that no row uses needs no answer. The build still warns when a relay or an overload switches nothing in any row.
- Ratings are optional: `amps=`, `volts=`, `hp=`, `watts=` and more. The build checks those that you state.
- `Project(...)` makes the cover. It also accepts `description=`, `company=`, `drawing=`, `drawn_by=`, `date=` and `checked_by=`.

## The words

| Write | Meaning |
|---|---|
| `with Sheet("Power"):` | a sheet of the drawing |
| `with power(L1, L2, L3):` | where the current starts, with a line for each name |
| `with power(DC_24V, ret=DC_0V):` | the same, and where the other side of each load goes |
| `with wire(a, b):` | what the current passes through, in order |
| `with chain():` | the rows in it are wired from screw to screw, in their order. Without it, each row has a wire of its own from where the block starts |
| `with wire(a) as NAME:` | a name for the end of the wire. Another row starts there with `power(NAME)` |
| `with wire(a) as (A, B, C):` | a name for each line |
| `load(x)` | the row ends at something that uses power: a coil, a lamp, a motor, a power supply |
| `sense(x)` | the row ends at an input that reads a signal |
| `feed(x)` | the row ends at a terminal or a part that passes the power on, or at ground |
| `Or(a, b)` | in parallel |
| `And(a, b)` | in series, inside an `Or` |
| `comment("text")` | a text beside the next row |
| `x.pin("A2", DC_0V)` | what a pin connects to, when no row reaches it. The label is the one on the part |
| `x.spare("Y4")` | a pin that stays empty on purpose |
| `x.mount(y)` | a device that plugs onto another one, such as an overload onto a contactor |

A row names the bare device or one of its parts: `load(starter)` is the coil, and `wire(starter)` the poles. `print(starter)` lists the parts, their pins, and what a row writes for each.

## Rows

```python
from ferrule.hardware.generic import ControlRelay, HeatingElement, LimitSwitch, Sensor

with panel:
    lid_relay      = ControlRelay("CR1", "Lid closed", contacts="NO")
    heat_breaker   = Breaker("CB3", "Heater", poles=2)
    heat           = Contactor("M2", "Heater").spare("5L3", "6T3")
    ready          = PilotLight("PL2", "Ready", color="white")
with machine:
    lid            = LimitSwitch("LS1", "Lid closed")
    bowl           = Sensor("PX1", "Bowl in place")
    heater         = HeatingElement("HTR1", "Bowl", volts="480vac", watts=2000)

with Sheet("Heater"):
    with power(L1, L2), wire(heat_breaker, heat):     load(heater)     # a load on two lines
    with power(DC_24V, ret=DC_0V):
        with wire(lid.no) as LID_CLOSED:              load(lid_relay)
    with power(LID_CLOSED, ret=DC_0V), wire(bowl), chain():            # starts behind the lid switch
        load(heat)                                                     # a wire from the sensor
        load(ready)                                                    # a wire from the coil of heat
    with power(DC_0V):                                feed(PE)         # grounds the 0 V
```

- `ret=` also connects the 0 V lead of a three-wire sensor, such as `bowl`. When the sensor has a cable, `ret=` names the core, as under "Cables".
- A contact stands in one row only. To use what comes after it twice, name the point with `as`, or put both rows in its body.
- Most screws accept two wires. `chain()` goes last in the header, or in a block of its own below `wire()`. It feeds its rows side by side, so it is not a safety chain of contacts in series.
- When two contacts switch one coil or input, write one row with an `Or`, not two rows.
- Python's `and`, `or`, `not` and `if` don't work on a device.

## Contacts

A contact with one side has one name: the plain name if it is normally open, and `.nc` if it is normally closed. A contact with both sides always needs `.no` or `.nc`.

| Declaration | In a row, with its pins |
|---|---|
| `x = Pushbutton("PB1", contacts="NO")` | `x` 13-14 |
| `x = Pushbutton("PB1", contacts="NC")` | `x.nc` 11-12 |
| `x = EStop("ES1", contacts="NC NC")` | `x.contact[1].nc` 11-12, `x.contact[2].nc` 21-22 |
| `x = LimitSwitch("LS1")` | `x.no` 13-14, `x.nc` 21-22 |
| `x = ControlRelay("CR1", contacts="SPDT")` | `x.no` 11-14, `x.nc` 11-12 |
| `x = ControlRelay("CR1", contacts="NO NO NC")` | `x.contact[1]` 13-14, `x.contact["23..24"]` 23-24, `x.contact.nc` 31-32 |
| `x = ControlRelay("CR1", contacts="DPDT")` | `x.contact[2].no` 21-24 |
| `x = Contactor("M1", aux="NO NC")` | `x.aux` 13-14, `x.aux.nc` 21-22 |
| `x = Overload("OL1")` | `x.trip.nc` 95-96 |
| `x = TimerRelay("TR1", on_delay="5 s")` | `x.no` 15-18 |
| `x = Contactor("M1").mount(TimerBlock(on_delay="5 s"))` | `x.timed` 67-68 |
| `x = Selector("SS1", positions="HAND OFF AUTO", contacts="HAND AUTO")` | `x.hand` 13-14, `x.auto` 23-24, `x.off_auto` 11-12 |

- `contacts=` and `aux=` list the contacts in their physical order: `NO`, `NC`, `SPDT` or `DPDT`. For other numbers, write a dict: `aux={"25..26": "NO"}`.
- The name of a selector contact lists the positions in which it is closed, so it never has `.nc`.

## Supplies and pins

| Write | Meaning |
|---|---|
| `L, N = Rail.supply("L", neutral="N", volts="120vac")` | one line and its neutral |
| `L1, L2, L3, N = Rail.supply("L1", "L2", "L3", neutral="N", volts="208y/120vac")` | three lines and a neutral |
| `PE = Rail.earth("PE")` | the ground bar |
| `DC_24V = x.pos("24vdc")` | an output of a power supply, and the name that the page prints on it |
| `x.pin(Earth, PE)` | the ground pin. It can't be a spare |
| `x.pin(Return, DC_0V)` | the side of a load that goes back, when no `ret=` reaches it. `Supply` is the other side, and `Shield` the drain of a shield |
| `x.pin({("C1", "C2"): DC_0V, "V1": DC_24V, Earth: PE})` | several pins in one call |
| `x.spare("X3", "X4")`, `x.spare("5..8")`, `x.spare("poles")`, `x.spare()` | labels, a run, a part, or every pin but the ground |

## PLCs, drives and other ready parts

`ferrule.hardware.automationdirect` has some parts that AutomationDirect sells, such as CLICK PLC modules, relays and power supplies, with the terminals that are printed on them. The first command of this page lists them, with `automationdirect` in place of `generic`. Look there and in `ferrule.hardware.generic` before you write a type of your own.

```python
from ferrule.hardware.automationdirect import C0_10DD2E_D
from ferrule.hardware.generic import Drive

with panel:
    plc   = C0_10DD2E_D("PLC1").spare("X3..X8", "Y2..Y6", "ETH")
    drive = Drive("VFD1", "Fan").pin(Earth, PE)
    fault = PilotLight("PL3", "Lid open", color="red")
with machine:
    fan   = Motor("MTR3", "Fan").pin(Earth, PE)
plc.pin({("C1", "C2", "C0", "0V"): DC_0V, ("V1", "V2", "24vdc"): DC_24V, Earth: PE})

with Sheet("Fan and PLC", show=[plc]):
    with power(L1, L2, L3):                           load(drive)      # its input
    with power(drive.output):                         load(fan)
    with power(DC_24V, ret=DC_0V):
        with wire(lid_relay):                         sense(plc.x[1])
        with wire(plc.y[1]):                          load(fault)      # starts where V1 is connected
```

## Terminals

```python
with panel:                            # P is 1 to 4, N 5 to 7, N2 8 and 9, T 10 to 13. J has no number
    TB1 = Strip("TB1", P=Bank(4), N=Bank(3), J=Comb(), N2=Bank(2), T=Terminals(4), G=Terminals(["PE"]))
```

The terminals of a `Bank` are jumpered together, so they are one point. Those of `Terminals` are separate. A `Comb` joins the banks beside it. The terminals are numbered from left to right, or a list gives their markings.

| In a row | Meaning |
|---|---|
| `TB1.P` | the bank. The build picks the terminal |
| `TB1["2.."]` | the bank that holds terminal 2, and the build counts from 2 on |
| `TB1[10]` | one terminal |
| `TB1[10, 11, 12]`, `TB1["10..12"]` | a terminal for each line of the row |
| `TB1.PE` | the terminal marked PE |

A row never names the whole strip `TB1`.

## Cables

```python
W1 = Cable("W1", "Pump", cores=["BN", "BK", "GY", "GNYE"], ends=(panel, machine))
W2 = Cable("W2", "Pump switch", cores=4, colors=["BK", "WH", "RD", "GN"], ends=(panel, machine))
W2.spare(3, 4, note="cut")
W3 = Cable("W3", "Level", cores=["BN", "BU", "BK"], ends=(panel, machine))

with panel:
    pump_breaker = Breaker("CB4", "Pump", poles=3)
    pump_starter = Contactor("M3", "Pump")
with machine:
    pump         = Motor("MTR2", "Pump")
    pump_switch  = Pushbutton("PB3", "Pump", contacts="NO")
    level        = Sensor("PX2", "Bowl full")

with Sheet("Pump"):
    with power(L1, L2, L3), wire(pump_breaker, pump_starter, TB1["10..12"], (W1.BN, W1.BK, W1.GY)):
        load(pump)
    with power(PE), wire(TB1.PE, W1.GNYE):                      feed(pump.earth)
    with power(DC_24V, DC_0V):                                  feed((TB1.P, TB1.N))  # one for each line
    with power(TB1.P, ret=TB1.N2):
        with wire(W2[1], pump_switch, W2[2]):                   load(pump_starter)
    with power(TB1.P, ret=W3.BU):                               # a three-wire sensor: BU is its 0 V
        with wire(W3.BN, level, W3.BK, TB1[13]):                sense(plc.x[2])
    with power(TB1.N):                                          feed(W3.BU)
```

- Declare a cable outside every `with` block of a location. The row picks the core.
- A group in parentheses has a core for each line. With numbered cores, `W2[1, 2, 3]` is a group too.
- A ground wire that passes a terminal or a core is a row of its own.
- `Cable("NET1", ends=(plc.ethernet, hmi.ethernet))` is a link between two ports.

## The options of a wire

The build numbers and colors each wire. Write only the exceptions.

| Write | Meaning |
|---|---|
| `lid.no("101")` | the number of the wire after this contact |
| `lid.no("101", color="VIO")` | its color, on every wire with this number |
| `lid.no(gauge="14 AWG", kind="high temp")` | its size, and any text for its kind |
| `overload("1,2,3")` | a number for each line of the row |
| `x.pin("A1", DC_24V, color="VIO")` | the color of the wires that this `.pin()` makes, and of no other |
| `Rail.supply("L", neutral="N", volts="120vac", color="ORG", gauge="14 AWG")` | the color and the size for the whole circuit of the supply. The neutral keeps its own color |
| `Breaker("CB1", poles=3, main=True)` | the main switch. What stays live when it is off is orange |

## Strips, cables and boxes on a sheet

```python
with Sheet("Terminals and cables", show=[TB1, W1, W2]): ...
```

`show=` draws a strip as a table, a cable with a line for each core, and a PLC, a drive or another device as a box with all its terminals. A box that no `show=` lists goes on a sheet that ferrule adds at the end. `show=["photo.jpg"]` puts a picture on a page: a JPEG, or a PNG with no transparency. Its path starts at the folder of the drawing file. `show=` also takes [a panel or a door of dinrail](https://pyrung.com/ferrule/getting-started/concepts/#a-panel-layout).

## A device type of your own

```python
from ferrule.device import Device, Each
from ferrule.hardware.generic import PlcModule
from ferrule.parts import Contact, Group, Input, Load, Pin, Reference, Source, Through

class Controller(Device):              # one part for each job
    takes  = {"volts": ("volts", "supply"), "watts": ("draw", "supply")}
    supply = Load("1", Return("2"), symbol="box", default=True)
    alarm  = Contact(no=("3", "4"))
    earth  = Earth("PE")

class Plc(PlcModule):                  # a PLC of any maker, with x[1] to x[4] and y[1] to y[2]
    x = Each()
    y = Each()
    logic = Load("+", Return("-"), symbol="plc_power")
    input_common, output_common = Pin("C1"), Pin("V1")
    output_supply = Reference("V1", "-", plus="V1")       # relay outputs: leave it out, and write symmetric=True on each Through

    def define(self):
        parts = super().define()
        parts |= {f"x[{n}]": Input(f"X{n}", volts="24vdc", symbol="plc_input") for n in range(1, 5)}
        parts |= {f"y[{n}]": Through("V1", f"Y{n}", symbol="plc_output") for n in range(1, 3)}
        parts["inputs"]  = Group("x", common="C1")
        parts["outputs"] = Group("y", common="V1")
        return parts

with panel:
    controller = Controller("TIC1", "Bowl heat", volts="24vdc", watts=5)
    plc2       = Plc("PLC2").pin({"C1": DC_0V, "V1": DC_24V}).spare("X2..X4", "Y1..Y2")

with Sheet("Controller", show=[plc2]):
    with power(DC_24V, ret=DC_0V):
        load(controller)
        load(plc2.logic)
        with wire(controller.alarm):                  sense(plc2.x[1])
    with power(PE):                                   feed(controller.earth)
```

The parts that a type can have:

| Part | What it is | A row names it in |
|---|---|---|
| `Load("1", Return("2"))` | something that uses power | `load()` |
| `Contact(no=("3", "4"), nc=("3", "5"))` | a contact with one side or both | `wire()`, `feed()`, `power()` |
| `Through("1", "2")` | a pole, a fuse or a transistor output | `wire()`, `feed()`, `power()` |
| `Input("X1", volts="24vdc")` | an input that reads a signal | `sense()` |
| `Source("+")` | an output that a circuit starts at | `power()` |
| `Earth("PE")` | the ground pin | `feed()` |
| `Pin("C1")` | any other pin | |

- `default=True` marks the part that the bare device name means.
- `symbol=` picks the drawing, such as `"box"`, `"coil"`, `"lamp"`, `"valve"` or `"motor_3ph"`. The [symbols page](https://pyrung.com/ferrule/devices/symbols/) shows them all.
- `takes` lets a declaration state `volts=`, `watts=`, `va=`, `amps=` or `hp=`. Each entry has the keyword, the kind of value, such as `"volts"`, `"draw"` or `"rating"`, and the part.
- When only the printed labels differ from a type of ferrule, write a subclass: `class MySwitch(LimitSwitch): labels = {"13": "1", "14": "2"}`.

The [API reference](https://pyrung.com/ferrule/reference/) has the rest.

## Tests

A test moves a device and then looks at what has power. Write it for pytest in a file beside the drawing. Start the file with `from ferrule import Panel` and `from panel import drawing`, and import the devices from `panel` in the same way. `drawing` is the `Project(...)` of the drawing. [Test what a panel does](https://pyrung.com/ferrule/getting-started/testing/) has an example.

| Write | What happens |
|---|---|
| `with Panel(drawing) as panel:` | the panel is at rest, with the supplies on |
| `panel.press(start)` | someone pushes the button and lets go |
| `panel.flip(lid)`, `panel.flip(plc.y[1])` | the device moves to its other position, with all its contacts, and stays there. A breaker opens, an overload trips, and an output of a PLC turns on |
| `panel.set(mode.auto)` | the selector switch turns to AUTO |
| `panel.wait()` | every timer finishes |
| `assert panel.on(mixer)` | the test fails when the mixer has no power |
| `panel.powered()`, `panel.loads()` | the set of every load that has power, and the set of every load. `assert panel.powered() == {mixer, starter}` fails when any other load has power |

## Commands

| Command | What it does |
|---|---|
| `ferrule init` | asks a few questions, and writes `ferrule.toml` and a first drawing |
| `ferrule cheatsheet` | prints this page, for the version that is installed |
| `ferrule check panel.py` | prints each mistake with its line and the fix. Writes nothing |
| `ferrule build panel.py` | also writes the files below |
| `ferrule lock panel.py` | does what `build` does, and also writes each wire to `panel.ferrule.lock`, with its two ends and its number. Until then, they can change with each edit, and the pages and lists say DRAFT |
| `ferrule unlock panel.py CR1:A1` | deletes each wire of this name from the lock, so that the next build picks again. The name is a wire number, a pin, or a terminal such as `TB1:2` |

`check`, `build` and `lock` accept `--strict` (warnings count as errors) and `--concise` (one line for each finding). `build` and `lock` also accept `--out` with a folder. `--help` lists the rest.

`build` writes `panel.package.pdf`, a file `panel.page-2.svg` for each page, and the lists `panel.wires.csv`, `panel.field.csv`, `panel.terminals.csv`, `panel.io.csv` and `panel.bom.csv`. Keep `panel.ferrule.lock` with the drawing.

## ferrule.toml

The file stands beside the drawing. [The look of the pages](https://pyrung.com/ferrule/getting-started/look/) has a picture of each setting.

| Key | Sets | Values, with the default first |
|---|---|---|
| `style` | the symbols, and the usual page with them | `"us"`, `"iec"` |
| `circuits` | which way the circuits run | `"horizontal"`, `"vertical"` |
| `border` | zones, line numbers or both. In `"hundreds"`, line 9 of sheet 2 is 209 | `"both"`, `"zones"`, `"lines"`, `"hundreds"` |
| `wire_numbers` | how new wires are numbered. With `"line"`, 2091 is the first wire on line 9 of sheet 2 | `"sequential"`, `"line"` |
| `comments` | the end of the row where a comment prints | `"end"`, `"start"` |
| `sheet_size` | the paper | `"11x17"`, `"letter"`, `"legal"`, `"A3"`, `"A4"` |
| `sheet_layout` | which way the paper lies | `"landscape"`, `"portrait"` |
| `draw_spares` | whether the rows draw the spare cores of a cable | `true`, `false` |

The defaults of `iec` are `"vertical"` and `"zones"`. Vertical circuits need `border = "zones"` in `us` too. The table `wire_colors` holds [the colors of your shop](https://pyrung.com/ferrule/getting-started/concepts/#wire-colors). These are the defaults:

```toml
style = "us"

[wire_colors]
earth           = "GRN"
neutral         = "WHT"
grounded_dc     = "WHT/BLU"
power           = "BLK"
ac_control      = "RED"
dc_control      = "BLU"
outside_ac      = "ORG"
outside_dc      = "ORG/BLU"
outside_neutral = "WHT/ORG"
```
