# Core concepts

This page covers the vocabulary of a drawing file. Its Python blocks, put together in order, are one file that builds: a box stop on a conveyor, run by a CLICK PLC.

## Locations and supplies

```python
from ferrule import *
from ferrule.hardware.automationdirect import C0_10DD2E_D
from ferrule.hardware.generic import Breaker, ControlRelay, Fuse, LimitSwitch, PowerSupply, Sensor

drawing = Project("Conveyor")

panel   = Location("Panel")
machine = Location("Machine")

with panel:
    L, N = Rail.supply("L", neutral="N", volts="120vac")
    PE   = Rail.earth("PE")
```

A `Location` is where things are mounted. Everything declared under `with panel:` is in the panel, and you can open the block again later. A wire from one location to another is field wiring, and the build lists those wires apart.

The panel is the location that has both a supply and devices. The drawing shows the devices of every other location in a dash-dot box with the name of the location. When no location has both, the drawing has no such boxes.

A `Rail` is a point that power comes in on, or the ground bar. `Rail.supply` declares the lines and the neutral of one supply, with the voltage. `Rail.earth` declares the ground bar. Earth pins land on it.

## Devices

```python
with panel:
    breaker       = Breaker("CB1", "Control power", poles=1, main=True)
    power_supply  = PowerSupply("PS1", volts_in="120vac", volts_out="24vdc").pin(Earth, PE)
    DC_24V, DC_0V = power_supply.pos("24vdc"), power_supply.neg("0vdc")
    fuse          = Fuse("FU1", "24V field power")
    stop_relay    = ControlRelay("CR1", "Box stop")

with machine:
    guard    = LimitSwitch("LS1", "Guard closed")
    photoeye = Sensor("PX1", "Box at stop")
```

A device has a tag and a description, which the drawing prints. The Python name is for you: make it say what the device does, and the rows read well.

The drawing prints the description at each contact of the device. So it is the place for a setting, or for what opens and closes the contact. `\n` starts a new line, as in `PressureSwitch("PS2", "Lube pressure\ncloses at 40 psi")`. If one switch has two settings, declare it as two devices, such as `PS2A` and `PS2B`, each with its own description. The parts list then counts two switches, although you buy only one.

`main=True` says that `breaker` is the main switch of the panel. ferrule uses it for the [wire colors](#power-that-stays-live).

A power supply makes new points. `power_supply.pos("24vdc")` is its positive output, and `"24vdc"` is the name that the drawing prints on it.

`ferrule.hardware.generic` has types that many makers build. `ferrule.hardware.automationdirect` has parts you can order, so the parts list prints their part numbers. The [device pages](https://pyrung.com/ferrule/devices/) show each type with its rows and its symbols.

## Pins

```python
with panel:
    plc = (C0_10DD2E_D("PLC1")
           .pin({("C1", "C2", "C0", "0V"): DC_0V, ("V1", "V2", "24vdc"): DC_24V, Earth: PE})
           .spare("X3", "X4", "X5", "X6", "X7", "X8", "Y4", "Y5", "Y6", "ETH"))
```

Every pin needs an answer. A row lands on it, `.pin()` says what it connects to, or `.spare()` says that you left it empty on purpose. ferrule reports a pin with no answer.

A row runs through the poles of a switch that are not spare. With `Disconnect("DS2").spare("3..6")`, a row with one line can run through a three-pole disconnect.

Write pins by the labels on the part, such as `"C1"`. `Earth` means whichever pin is the ground.

## Terminals

```python
with panel:
    TB1 = Strip("TB1", P=Bank(4), T=Terminals(4), G=Bank(4))
```

`P` and `G` are banks: each has four terminals jumpered together, so they are one point. `T` is four separate terminals. A row names a bank, `TB1.P`, and the build picks the terminal. Or a row names the terminal itself, `TB1[5]`. A row never names the whole strip `TB1`. For a row of three lines, the run `TB1["5..7"]` names terminals 5 to 7, as `TB1[5, 6, 7]` does. A sheet can also [show the strip as a table](#a-strip-as-a-table).

To choose where the build starts in a bank, leave the end of the run open. `TB1["2.."]` names the bank that holds terminal 2. With `ret=TB1["2.."]`, the first return of the block lands on 2 and the next ones on 3 and 4. After the last terminal of the bank, the build goes on at the first. When you write `TB1["2.."]` again, the count goes on where it stopped. A wire that is already in `conveyor.ferrule.lock` keeps its terminal. To count again, delete its line with `ferrule unlock`.

## Your own devices

```python
from ferrule.device import Device
from ferrule.parts import Load

class AirValve(Device):
    coil = Load("1", Return("2"), symbol="valve")

with machine:
    stop_valve = AirValve("SV1", "Box stop")
```

When ferrule has no type for your part, write one. This valve has a coil between the pins marked 1 and 2, and `Return` marks the side that goes back to 0 V. `symbol=` picks the drawing, and the [symbols page](https://pyrung.com/ferrule/devices/symbols/) shows every name that it accepts. The type works like any other from then on. To let it accept `volts=` and `watts=`, see [Common circuits](circuits.md#a-solenoid-valve-and-a-load-of-your-own-type). A device with more pins is [on the same page](circuits.md#a-controller-of-your-own-type).

```python
from ferrule.hardware.generic import Motor
from ferrule.quantities import tolerance_of

class SixLeadMotor(Motor, phases=3):
    windings = Load(("U1", "U2"), ("V1", "V2"), ("W1", "W2"),
                    symbol="motor_3ph", tolerance=tolerance_of("motor"))
```

A motor for a star-delta starter needs a type of your own too. This one accepts `hp=`, `fla=` and `volts=`, as `Motor` does. Write each winding as a pair, its start first. The build then checks a contactor that feeds one winding against the current of that winding. `symbol="motor_3ph"` says that the motor is three-phase. `phases=3` fixes that number for the class, so a declaration with `phases=1` is an error. Write `phases=1` and `symbol="motor_1ph"` in the type of a single-phase motor, and `symbol="motor"` in that of a DC motor. `tolerance_of("motor")` allows a 460 V motor on a 480 V supply.

The class also says what kind of part it is, when the pins can't show it. Write the line `contactor = True` in the class of a contactor, and `soft_starter = True` in the class of a soft starter. The build then knows that the main poles start and stop the motor, and that they are not those of an overload or a disconnect. Write `mech_interlock = True` in the class of a mechanical interlock. The page can then draw the interlock between the two contactors that it is mounted on. Write `drive = True` in the class of a drive. Its output with three lines is then off in a [test](testing.md) until the test flips it. A subclass of `Contactor`, `SoftStarter`, `MechInterlock` or `Drive` has its line already.

`from ferrule import *` doesn't give you `Device` or `Load`, because a drawing that uses only ferrule's types never writes them. Import them by name.

## Rows

```python
with Sheet("Power"):
    with power(L, ret=N):
        with wire(breaker):                       load(power_supply)
    with power(DC_24V):
        with wire(fuse):                          feed(TB1.P)
```

A `Sheet` is a sheet of the drawing. `power` is where the current starts, and `wire` lists what it passes through, in order. The word at the end says what the wire is for:

- `load`: a load wire, to something that uses power, such as a coil, a lamp or a motor.
- `sense`: a signal wire, to an input that reads it.
- `feed`: a feed wire, to a terminal or a part that passes the power on. A ground wire that has a row of its own ends with `feed` too.

`ret=` names the return for every load in the block. Name three points in `power`, and each row has three lines, as the motor circuit in the [quickstart](quickstart.md) does.

A load with two pins can take both of its lines from the row, such as a 240 V heater: `with power(L1, L2), wire(breaker): load(heater)`. The second line lands on the pin that `ret=` would connect. A motor has three phases unless you say otherwise. Write `Motor("MTR2", "Fan", hp=0.5, phases=1)` for a single-phase one, which has two leads and is wired like the heater, or with `ret=N`.

## Named points

```python
with Sheet("Inputs"):
    with power(TB1.P, ret=DC_0V):
        with wire(guard.no("101"), TB1.G) as GUARD_CLOSED:  sense(plc.x[1])
        comment("Box waiting at the stop")
        with wire(photoeye, TB1[5]):                        sense(plc.x[2])
```

`as` names the point at the end of the wire. `GUARD_CLOSED` is the bank behind the guard switch, and another row can start there, on this sheet or a later one. A bank has a terminal for each of those rows.

The limit switch has a normally open side and a normally closed side. `guard.no` is the normally open one. Write `.no` or `.nc` for each contact that has both sides, such as that of an ice cube relay or an overload.

`guard.no("101")` gives the wire a number. Leave it out, and the build numbers the wire.

`comment()` describes the next row. The page prints it beside that row, and the I/O list prints it too. A `#` comment stays in your file.

`photoeye` is a three-wire sensor. The row names its output, and its 0 V lead lands on `ret=`.

## Wire colors

```toml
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

This table in `ferrule.toml` holds the wire colors of your shop. The ones here are the NFPA 79 colors, and ferrule uses them for each line that you leave out. The build works out which circuit a wire belongs to, and the wire list prints the color. A wire that feeds a motor, a power supply, a transformer or a drive has the power color, even when it also feeds control loads. The control color starts where only control loads follow. The build leaves the color empty when it can't tell the circuit, as on a thermocouple.

The device type of a load says which circuit it is on, and the contact or contactor that switches it doesn't matter. In a type of your own, write `circuit="power"` on a power load, such as `element = Load("1", "2", circuit="power")` for a heater. Without it, a load is a power load when you state its `hp=`, or when its voltage is above 120 VAC or 250 VDC. Any other load is a control load.

A shop that uses black everywhere writes `"BLK"` for `power`, `ac_control` and `dc_control`. NFPA 79 13.2.4.4 asks you to post colors other than its own inside the main panel.

For a supply with other colors, state them where you declare it, such as `color="BRN,GRY"`. The list has one color for each line, in order, and the neutral comes last. With one color, the neutral keeps the color of your shop. The wires keep the color of their supply through contacts, fuses and terminals.

For one wire that is different, state the color beside its number: `guard.no("101", color="VIO")`. Every wire with that number gets the color. On a wire that has the name of a supply, such as 0vdc, the color covers only the wire at that contact, and the rest of the supply keeps its color. On a `.pin()`, as in `CR1.pin("A1", DC_24V, color="VIO")`, it covers only the wires that this `.pin()` makes. The page draws a slash across the wire, with the color beside it. The pages don't print the colors of the table. A factory lead has the color that you state in `leads=` on its device, or in the class of the part, as in `leads = {"1": "WHT/BRN"}`. The [size and the kind](#the-size-and-the-kind-of-a-wire) of a wire go in the same place.

### Power that stays live

```python
mcc2 = Location("MCC2")

with mcc2:
    F1, FN = Rail.supply("F1", neutral="FN", volts="120vac")
with panel:
    next_running = ControlRelay("CR4", "Next conveyor runs").spare("contact")

with Sheet("Next conveyor"):
    with power(F1, ret=FN):                       load(next_running)
```

The three `outside` lines are for wires that stay live when the main switch of the panel is off. Write `main=True` on that switch, as `breaker` has. You can write it on any disconnect or breaker, and on more than one when the panel has several main switches. ferrule turns them off and follows the wires:

- A dead wire keeps its normal color.
- A wire that is still live is orange, and its neutral is white with an orange stripe. Behind a power supply, it is orange with a blue stripe. The wires of `F1` are orange because `breaker` doesn't turn them off.
- A wire that is tapped off ahead of the main switch is still live too. The [horn and the beacon](#relay-modules) are fed from `L` ahead of `breaker`, so their wires are orange.
- The main feed up to the switch keeps its normal color. It is what comes in on the line side of the switch, such as pin 1 of `breaker`. A generator that comes in on the load side is orange.

A supply that doesn't go through the main switch in the drawing counts as live. A 24 V rail can come from a power supply that you don't draw. If that power supply is behind the switch, write the usual color on the rail.

ferrule never picks the main switch for you. When no switch has `main=True`, only a supply from another panel is orange, with everything that it feeds. Declare each supply under the panel that it comes from, as `F1` is under `mcc2`. `mcc2` has a supply and no devices, so ferrule knows that it is not your panel. When the locations of two supplies don't say which one is from another panel, ferrule leaves the colors empty and asks. You can also answer with `color="ORG,WHT/ORG"` on the supply that stays live.

### A color for a kind of circuit

```python
from ferrule.hardware.generic import Drive
from ferrule.parts import Input, Source

class PumpDrive(Drive):
    common  = Source("DCM", circuit="drive_signal")
    forward = Input("FWD")
    west    = "R/L1 S/L2 T/L3 PE DCM FWD"
```

```toml
[wire_colors]
drive_signal  = "VIO"
safety_signal = "YEL"
```

Some circuits don't carry the 24 V of the panel, such as the run signal of a drive. To give one a color, name it with `circuit=` in your part class, on the `Source` where it starts. Then add a line with that name to the table. The wires keep the color through contacts, fuses and terminals. You can use any name, such as `circuit="analog"` on the output of a transmitter.

ferrule's `SafetyRelay` names `safety_signal` on S11 and S21, so that line colors both channels of an e-stop. The outputs of the relay keep the color of the supply that they switch. A line with any other name is a warning when no part of the drawing has that name. The line can stay when another drawing uses it.

## Parts of a device

```python
with Sheet("Outputs"):
    with power(DC_24V, ret=DC_0V):
        with wire(plc.y[1]):                      load(stop_relay)
    with power(GUARD_CLOSED, ret=DC_0V):
        with wire(stop_relay):                    load(stop_valve)
```

![The Outputs sheet, with the relay's coil in the first row and its contact in the second](../images/concepts-outputs.svg)

A relay is a coil and a contact, drawn apart. The bare name is the part that fits the place: `load(stop_relay)` is the coil, and `wire(stop_relay)` is the contact. Write the part's name when you mean another one, such as `pump_starter.aux` in the quickstart, or when there are several, such as `plc.y[1]`.

`.nc` picks the normally closed contact. The plain name of a contact with one side is the normally open one. The stop button in the quickstart is `stop.nc` because the button has a normally closed contact.

Contacts in series are separated by commas. Contacts in parallel go in `Or(...)`. When two contacts switch one coil or input, write one row with an `Or`, not two rows. Python's `and`, `or` and `not` don't work on a device, and neither does `if contact:`. In a helper, write `if contact is not None:`.

## Several contacts

```python
from ferrule.hardware.generic import Contactor, PilotLight

with panel:
    fan     = Contactor("M1", "Fan", aux="NO NO NC").spare("poles")
    running = PilotLight("PL1", "Fan running", color="green")
    cooling = PilotLight("PL2", "Belt cooling", color="blue")
    stopped = PilotLight("PL3", "Fan stopped", color="red")

with Sheet("Fan"):
    with power(GUARD_CLOSED, ret=DC_0V):          load(fan)
    with power(DC_24V, ret=DC_0V):
        with wire(fan.aux[1]):                    load(running)
        with wire(fan.aux["23..24"]):             load(cooling)
        with wire(fan.aux.nc):                    load(stopped)
```

![The Fan sheet, with the contactor's coil in the first row and one of its three contacts in each of the others](../images/concepts-fan.svg)

`aux=` lists the contacts of a contactor in physical order. ferrule numbers them by position, so these are 13-14, 23-24 and 31-32. A relay and a button list theirs in `contacts=`. `NO` and `NC` are single contacts, `SPDT` is one changeover contact, and `DPDT` is two.

A row names a contact by its position, `fan.aux[1]`, or by its printed numbers, `fan.aux["23..24"]`. Leave the brackets out for the only contact of its kind, as `fan.aux.nc` does. On a changeover contact, write the side, `.no` or `.nc`.

An `AuxBlock` on the front of a contactor lists its contacts the same way: `.mount(AuxBlock(aux="NO NC"))`. Its positions start at 5, so `aux[5]` is 53-54 and `aux[6]` is 61-62.

When the maker prints other numbers, write them in a dict, in physical order: `aux={"25..26": "NO", "31..32": "NC"}`. The first contact in the dict is `aux[1]`.

## Several loads on one wire

```python
with machine:
    belt_jam    = LimitSwitch("LS3", "Belt jam")
with panel:
    jam_light   = PilotLight("PL7", "Belt jam", color="red")
    reset_light = PilotLight("PL8", "Reset needed", color="amber")
    jam_relay   = ControlRelay("CR5", "Belt jam").spare("contact")
    clear_relay = ControlRelay("CR6", "Belt clear").spare("contact")
    clear_light = PilotLight("PL9", "Belt clear", color="green")
    ready_light = PilotLight("PL10", "Ready", color="white")

with Sheet("Belt jam"):
    with power(DC_24V, ret=DC_0V), wire(belt_jam.no), chain():
        load(jam_light)
        load(reset_light)
        load(jam_relay)
    with power(DC_24V, ret=DC_0V), wire(belt_jam.nc):
        load(clear_relay)
        with chain():
            load(clear_light)
            load(ready_light)
```

![The Belt jam sheet, with three loads behind the NO contact of the switch and three behind the NC contact](../images/concepts-chain.svg)

`chain()` wires its rows from screw to screw, in the order that you write them. One wire goes from the switch to `jam_light`, the next one from there to `reset_light`, and the last one on to `jam_relay`. A slanted wire signifies that it comes from the next terminal on that line. Without `chain()`, each row has a wire of its own from the switch, and most screws accept only two wires. The build never makes a chain by itself.

In the second block, two wires leave the NC contact. One goes to `clear_relay`, and the other starts the chain.

Right under `power()`, a chain jumpers the commons of several contacts. The [reversing starter](circuits.md#a-reversing-starter) has one behind its overload. A chain feeds its rows side by side. It is not a safety chain, which has its contacts in series.

## Timers

```python
from ferrule.hardware.generic import TimerBlock, TimerRelay

with panel:
    run_on   = TimerRelay("TR1", "Exhaust run-on", off_delay="30 s")
    exhaust  = Contactor("M2", "Exhaust fan").mount(TimerBlock(on_delay="5 s")).spare("poles")
    at_speed = PilotLight("PL4", "Exhaust at speed", color="green")

with Sheet("Exhaust"):
    with power(GUARD_CLOSED, ret=DC_0V):          load(run_on)
    with power(DC_24V, ret=DC_0V):
        with wire(run_on.no):                     load(exhaust)
        with wire(exhaust.timed):                 load(at_speed)
```

![The Exhaust sheet, with the timer's coil in the first row and its delay printed under it, and a timed contact in each of the other rows](../images/concepts-exhaust.svg)

A row names a timer as it names a relay. This one has a changeover contact, so the row writes `run_on.no`. The declaration states the delay once. With `on_delay=`, the contact waits after the coil turns on. With `off_delay=`, it waits after the coil turns off. The time has a unit, `ms`, `s`, `min` or `h`, and it can be the range of a dial, such as `"0-30 s"`.

A `TimerBlock` puts timed contacts on the front of a contactor. A row names them `exhaust.timed` and `exhaust.timed.nc`.

A timer can also have contacts that don't wait, such as `contacts="SPDT"`. A row then names the kind too, `run_on.timed.no` or `run_on.contact.no`.

## Selector switches

```python
from ferrule.hardware.generic import Selector

with panel:
    blower      = Contactor("M3", "Blower").spare("poles")
    blower_mode = Selector("SS1", "Blower", positions="HAND OFF AUTO", contacts="HAND AUTO")
    door        = LimitSwitch("LS2", "Door closed")
    not_in_hand = PilotLight("PL5", "Blower not in hand", color="amber")

with Sheet("Blower"):
    with power(DC_24V, ret=DC_0V):
        with wire(Or(blower_mode.hand, And(blower_mode.auto, door.no))):  load(blower)
        with wire(blower_mode.off_auto):                                  load(not_in_hand)
```

![The Blower sheet, with a contact of the selector switch in each of three branches](../images/concepts-blower.svg)

`positions=` lists the positions from left to right. `contacts=` lists each contact by the position that closes it. The name of a contact is the list of positions in which it is closed: `blower_mode.hand` is closed in HAND. The drawing prints the same words under the contact.

A contact that closes in two positions has both words, joined with an underscore. List it as `contacts="HAND_AUTO"` and write `blower_mode.hand_auto`.

Each contact in this list has a second side, which is closed in every other position. `blower_mode.off_auto` is the other side of the HAND contact, so a row never writes `.nc` on a selector switch. A red NC block opens in the position that pushes it, so the one behind HAND is `off_auto`.

`spring="HAND"` says that the switch springs back from HAND.

Put a position of two words in a list: `positions=["LOW SPEED", "OFF", "HIGH SPEED"]`. A row then writes `low_speed`.

## Relay modules

```python
from ferrule.hardware.automationdirect import RS4N_DE
from ferrule.hardware.generic import Horn

with panel:
    relay_module = RS4N_DE("R5-8", relays="R5..R8").spare("coil[3..4]", "ch[3..4]")
    horn_relay, beacon_relay, R7, R8 = relay_module.relays

with machine:
    horn   = Horn("AS1", "Box jam")
    beacon = PilotLight("PL6", "Box jam", color="red")

with Sheet("Alarms"):
    with power(DC_24V, ret=DC_0V):
        with wire(plc.y[2]):                      load(horn_relay)
        with wire(plc.y[3]):                      load(beacon_relay)
    with power(L, ret=N):
        with wire(horn_relay):                    load(horn)
        with wire(beacon_relay):                  load(beacon)
```

![The Alarms sheet, with the coils R5 and R6 in the first two rows and their contacts in the other two](../images/concepts-alarms.svg)

An `RS4N_DE` holds four relays, and it is one part with one tag. `relays=` names the relays in the order of the module, and `relay_module.relays` gives you each one. A row then names it as it names any relay: `load(horn_relay)` is the coil, and `wire(horn_relay)` is the contact. The drawing prints R5 at both.

The screws belong to the module. Write `.pin()` and `.spare()` on it, and look for `R5-8:5` in the wire list.

When the names don't count up, list them: `relays="R5 R6 R9 R10"`.

## The size and the kind of a wire

```python
OVEN = dict(gauge="14 AWG", kind="high temp")

with machine:
    oven_hot  = LimitSwitch("TS1", "Oven hot")
    oven_cold = LimitSwitch("TS2", "Oven cold")
with panel:
    fan_relay  = ControlRelay("CR2", "Oven fan").spare("contact")
    heat_relay = ControlRelay("CR3", "Oven heat").spare("contact")

with Sheet("Oven"):
    with power(DC_24V, ret=DC_0V):
        with wire(oven_hot.no(**OVEN)):           load(fan_relay)
        with wire(oven_cold.no(**OVEN)):          load(heat_relay)
```

![The Oven sheet, with a slash and 14 AWG HIGH TEMP on the wire after each switch](../images/concepts-oven.svg)

`gauge=` and `kind=` go where `color=` goes, and cover the same [wires](#wire-colors). The page prints them beside the same slash, after the color. When several rows use the same kind of wire, write the keywords once as a dict, and put `**` before its name in each row.

`gauge=` is a size in AWG. The build checks it against the fuse or breaker that protects the wire. `kind=` is any text.

On a supply, as in `Rail.supply("L", neutral="N", volts="120vac", gauge="14 AWG")`, they cover its whole circuit, the neutral too. On an output of a power supply, state them on the minus output too. The wire list then has them, and the pages don't.

A factory lead and a core of a cable keep what they are. No `color=`, `gauge=` or `kind=` of a row or a supply covers them. To state the size of the cores, write `gauge = "18 AWG"` in the class of the cable. The wire list then has it, and the build checks it against the fuse or breaker too.

## Ground wires

```python
with panel:
    L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
    belt_breaker = Breaker("CB2", "Belt motor", poles=3, main=True)
    X1 = Strip("X1", M=Terminals([1, 2, 3, "PE"]))
with machine:
    belt = Motor("MTR1", "Belt")
W1 = Cable("W1", "Belt motor", cores=["BN", "BK", "GY", "GNYE"], ends=(panel, machine))

with Sheet("Belt motor"):
    with power(L1, L2, L3), wire(belt_breaker, X1["1..3"], (W1.BN, W1.BK, W1.GY)):
        load(belt)
    with power(PE), wire(X1.PE, W1.GNYE):
        feed(belt.earth)
```

![The Belt motor sheet, with the ground wire in a row under the three phases, up to the motor](../images/concepts-ground.svg)

A ground wire that passes a terminal or a core of a cable is a row of its own. It starts from the ground bar, and `feed(belt.earth)` ends it on the ground pin of the motor. Write it right under the row of the motor, and the page draws the two together.

A ground wire that goes straight to the ground bar needs no row. Write `.pin(Earth, PE)` on the device, as `power_supply` does. The page draws a ground symbol at the device if the symbol of the device has a ground pin.

To ground a neutral, a 0 V or one side of a transformer, end the row on the ground bar: `with power(DC_0V): feed(PE)`.

## Current sensors

```python
from ferrule.hardware.generic import CurrentTransformer, GroundFaultTransformer

class Meter(Device):
    current = Input("I1", "I2")

with panel:
    pump_breaker  = Breaker("CB3", "Pump", poles=3, main=True)
    pump_current  = CurrentTransformer("CT1", "Pump current", ratio="100:5")
    pump_meter    = Meter("AM1", "Pump current")
    ground_sensor = GroundFaultTransformer("GF1", "Pump ground fault")
    ground_meter  = Meter("AM2", "Pump ground fault")
with machine:
    pump = Motor("MTR2", "Pump").pin(Earth, PE)

with Sheet("Pump"):
    with power(L1, L2, L3), wire(pump_breaker, (pump_current, ..., ...), ground_sensor):
        load(pump)
    with power(pump_current):                     sense(pump_meter.current)
    with power(ground_sensor):                    sense(ground_meter.current)
```

![The Pump sheet, with the loop of one transformer around the first phase, the loop of the other around all three, and a row from each transformer to its meter](../images/concepts-pump.svg)

A wire passes through the opening of a sensor and is not cut there. Name the sensor in `wire()` where the wire passes it. The wire keeps its number, and the wire list has it once. The secondary of a transformer starts a row of its own.

`ground_sensor` is around every line of the row. To put a sensor around one line, write a group with an entry for each line. `...` means that the line goes straight on, so `(pump_current, ..., ...)` measures the first phase. `(CT1, CT2, CT3)` is a sensor on each phase. A neutral is a line too: `with power(L, N), wire((..., sensor))` measures the neutral.

An `as` name never follows a sensor. Put the sensor before the last part: `wire(ground_sensor, pump_breaker) as (A, B, C)`. There it measures all the current in the wire to the breaker.

A `GroundFaultTransformer` goes around all lines of a circuit. The other sensors go around one line, because the currents of all lines of a motor add up to about zero.

`ratio="100:5"` states the ratio of a transformer. For a `CurrentSwitch` or a `CurrentTransducer`, `amps=(0, 50)` states the range that it measures. The page prints both by the symbol.

A `CurrentSwitch` also has a contact that goes in `wire()`, so a row names its opening as `heat_on.line` and its contact as `heat_on.contact`. In a type of your own, the opening is `line = Window()`, from `ferrule.parts`.

## A strip as a table

```python
with Sheet("Terminals", show=[TB1, X1]): ...
```

![The Terminals sheet, with a table for TB1 and one for X1. Each has a row for each terminal](../images/concepts-strips.svg)

`show=` draws each strip in its list as a table, for the person who lands the wires. INTERIOR lists what is wired to a terminal in the location of the strip, and EXTERIOR lists everything else. The dots are jumper bars. DRAWN AT says where the rows draw the terminal.

A long table goes on in the next column and then on the next page. On a sheet that has rows too, the tables get a page of their own after the rows.

## A cable with its cores

```python
with Sheet("Cables", show=[W1]): ...
```

![The Cables sheet, with the four cores of W1. Each runs through the oval from the terminal in the panel to the motor](../images/concepts-cable.svg)

`show=` draws a cable with a line for each core, in the order of the cable. The first location of `ends=` is on the left. A core with no wire says "spare", with the note of `W1.spare("GY", note="cut")` if there is one. An end of a core that has no wire says "no wire". Where the drawing doesn't settle which end of the cable a wire is at, its name says "(side not known)". This can happen when its far end is a rail that you declare outside every `with` block of a location, or a part in a third location. A row settles it when it wires the other end of the core to a part with a known side. One `show=` can list devices, strips and cables together. The boxes of the devices come first.

When the cores have numbers and colors, list the colors in the same order: `Cable("W2", cores=4, colors=["BK", "WH", "RD", "GN"], ends=(panel, machine))`. The pages print a core as "1 BK", and the wire list has its color.

## The box of a device

```python
with Sheet("Controller", show=[plc]): ...
```

![The Controller sheet, with the box of the PLC. Each terminal has its wire number and the place of its row](../images/concepts-device.svg)

`show=` draws a PLC, a drive or any other device with many terminals as a box. The box has every terminal of the device, in the order of the module. Beside a terminal stand the number of its wire and the place of the row that uses it, or "spare" when `.spare()` leaves it open.

On a sheet that has rows too, the box stands right of the rows and takes some of their width. Several sheets can list one device, and each of them draws the whole box.

ferrule draws each box that no `show=` lists on a sheet named "Devices", which it adds after your last sheet. A device that only `.pin()` wires, and that no row draws, has a small box with its wired pins. You can list it in `show=` too.

## A picture

```python
with Sheet("HMI screens", show=["main-screen.png"]): ...
```

![The HMI screens sheet, with a screenshot of the main screen in the middle of the page](../images/concepts-picture.svg)

`show=` also puts a picture on a page, such as a screenshot or a photo of a field box. The file is a JPEG or a flat PNG, which is a PNG with no transparency. Its path starts at the folder of the drawing file that you build.

The pictures of a sheet stand in one row, in the order of the list, as large as the page allows. ferrule never stretches or crops one, and never prints one at fewer than 100 pixels per inch, so a small picture stays small. When a sheet draws something else too, its pictures get a page of their own, after its other pages.

No setting changes the size, the place, the crop or the rotation. Edit the picture file, and build again. The pages leave out what a phone saves with a photo, such as the place where you took it.

### A panel layout

[dinrail](https://pyrung.com/dinrail/) lays out the back panel and [the door](https://pyrung.com/dinrail/door/) in Python, with every part to scale. When `panel.py` stands beside your drawing file and lays out both, list them:

```py
from panel import door, panel

with Sheet("Panel layout", show=[panel, door]): ...
```

Each build draws the current layout, so you don't have to export a file. The dinrail drawings of one sheet share one scale, as large as the page allows and never larger than full size. ferrule also prints the errors and warnings of dinrail. An error in the layout makes your build fail. You need dinrail 0.3.0 or later.

To leave out the warnings of dinrail, write `show=[panel(warnings=False), door(warnings=False)]`. ferrule still prints its errors. This needs dinrail 0.6.0 or later.

## The names of a device

```python
print(fan)
```

```text
M1  Contactor
  coil    A1-A2                          load(fan)
  poles   1L1-2T1, 3L2-4T2, 5L3-6T3      wire(fan)
  aux[1]  13-14                      NO  fan.aux[1]
  aux[2]  23-24                      NO  fan.aux[2]
  aux[3]  31-32                      NC  fan.aux[3].nc
```

`print()` lists what you can name on a device: the part, its pins as printed on the device, and what to write in a row. The contacts of an `AuxBlock` that you mounted before the `print()` are in the list too. `print(TB1)` lists the banks and the terminals of a strip in the same way.

## Findings

`ferrule check` prints what it finds and writes nothing. An error is a mistake. The build still draws the pages so that you can look at them, but prints NOT CLEAN on each page and on the first line of each list. If there is an error, `ferrule lock` leaves the lock as it was. A warning is something to look at. An info is something that you haven't stated yet.

## What the build writes

| File | What is in it |
|------|---------------|
| `conveyor.package.pdf` | all the pages, to print or to send |
| `conveyor.page-1.svg` | the cover |
| `conveyor.page-2.svg` | one page for each sheet: `page-2` to `page-18` |
| `conveyor.wires.csv` | every wire, from pin to pin, with its color, gauge and kind |
| `conveyor.field.csv` | each end of the wires between locations |
| `conveyor.terminals.csv` | what lands on each terminal |
| `conveyor.io.csv` | each PLC point, with its device and wire |
| `conveyor.bom.csv` | the parts |

With a CLICK PLC, `ferrule build conveyor.py --nicknames conveyor.csv` prints each point's nickname in the I/O list. It also warns about a wired point with no nickname, and about a nickname on a point with no wire. `conveyor.csv` is the nickname file of the CLICK program. [pyrung](https://pyrung.com) writes this file too.

`ferrule.toml` sets how the pages look, and your [wire colors](#wire-colors). `style` is `"us"` or `"iec"`. `draw_spares = false` leaves the spare wires of cables off the pages of the rows. The drawing of a cable that `show=` lists keeps them. [The look of the pages](look.md) shows each setting.

## Lock the wire numbers

Each build picks the wire numbers and the terminals again, so they follow the drawing while you work on it. Until you lock them, each page says DRAFT, and so does the first line of each list except `conveyor.bom.csv`. Lock them before you print markers:

```bash
ferrule lock conveyor.py
```

This writes the same files as `ferrule build`, without DRAFT, and it writes the wires to `conveyor.ferrule.lock`. Each line of the lock is one wire in the panel: its two ends, and the number on its markers. These are the wires with the number 101:

```toml
[wires]
"LS1:14 > TB1:9" = "101"
"TB1:9 > PLC1:X1" = "101"
"TB1:10 > CR1:13" = "101"
"TB1:10 > M1:A1" = "101"
"TB1:11 > TR1:A1" = "101"
```

Keep the lock with its drawing file. From then on, a wire that stays in the drawing keeps its number and its terminals. When you rename the drawing, rename its lock too.

Say you delete the relay `CR1`, and output `Y1` switches the valve itself:

```text
with Sheet("Outputs"):
    with power(DC_24V, ret=DC_0V):
        with wire(plc.y[1]):                      load(stop_valve)
```

`ferrule build` prints what changes, and the pages say DRAFT again. `ferrule lock` then writes the changes to the lock. If you keep the folder in git, `git diff conveyor.ferrule.lock` shows them. They are the list of work in the panel. Take out each wire with a minus, and put in each wire with a plus. When a line with a minus and a line with a plus have the same two ends, the wire stays. Change its markers. The diff of this edit has no such wire:

```diff
-"TB1:10 > CR1:13" = "101"
-"PLC1:Y1 > CR1:A1" = "105"
+"PLC1:Y1 > SV1:1" = "105"
-"CR1:14 > SV1:1" = "106"
-"0vdc > CR1:A2" = "0vdc"
```

When you change the tag of a device, a strip or a cable, change it in the lock too, before you run `ferrule lock`. Otherwise its wires count as new. A warning says what to replace in the lock. Build again after you change the lock, because one corrected tag can lead to the next. If you ran `ferrule lock` already, put the older lock back first.

The warning can't find every device. There may be none when you change a tag together with the wires at it, when you change the tags at both ends of a wire, or when the new tag was in the lock before. To be sure, change one tag, correct the lock, and then change the next.

An edit can split the wires that have one number, or join them with those of another number. Some markers then have the wrong number. A warning says which markers to change. It stays until you run `ferrule lock`, which prints it one last time.

To replace a number, change it on each line of the lock that has it. You can also write it in the row, as `guard.no("101")` does. A number in the row wins over the lock, and it stays when you take it out of the row.

To let the build choose again, delete the lines that have the number:

```bash
ferrule unlock conveyor.py 104
```

The name can be a wire number, a pin such as `CR1:A1`, or a terminal such as `TB1:2`. The command deletes each line that has it.

ferrule never gives a number of the lock to another wire, because the marker may still be in the panel. The line `highest_used` in the lock holds the highest number so far, and the next new number is higher. So a wire that you delete and put back after `ferrule lock` gets a new number. If you locked 5000 for 50 by mistake, correct the number and run `ferrule lock`. Then change `highest_used` to the highest number that was right.

With [`wire_numbers = "line"`](look.md#the-wire-numbers), a new number comes from its line, and `highest_used` doesn't limit it. When a number leaves the lock, ferrule adds it to the line `retired`. No new wire gets one of these numbers.

## The cover

`Project("Conveyor")` gives the package a cover, as sheet 1. It prints the name of the package and a table with the number and the title of each page. A drawing without `Project(...)` has no cover. The name `drawing` is for a [test](testing.md), which imports it.

These keywords of `Project(...)` add a line to the cover: `description`, `company`, `customer`, `job`, `drawing`, `drawn_by`, `date` and `checked_by`. Each is text, such as `job="1042"`. The title band of every other page prints them too, except the description and the company.

## Next steps

- [Common circuits](circuits.md): a control transformer, a reversing starter, an emergency stop with a safety relay, a solenoid valve, and a device type with several parts.
- [`examples/pump/pump.py`](../../examples/pump/pump.py): a small pump panel with a CLICK PLC.
- [`examples/tumbler/tumbler.py`](../../examples/tumbler/tumbler.py): a real package of nine sheets.
