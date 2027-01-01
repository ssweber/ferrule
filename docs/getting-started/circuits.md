# Common circuits

Six circuits to copy: a control transformer, two reversing starters, an emergency stop with a safety relay, a solenoid valve beside a load of your own type, and a controller of your own type. The Python blocks of this page, put together in order, are one file that builds. Each of the other blocks needs the first. The first needs one of the others, because nothing else uses its 24 V. They show how to write each circuit. They are not designs to build from.

## A control transformer

```python
from ferrule import *
from ferrule.hardware.generic import Fuse, PowerSupply, Transformer

panel   = Location("Panel")
machine = Location("Machine")

with panel:
    L1, L2, L3     = Rail.supply("L1", "L2", "L3", volts="480vac")
    PE             = Rail.earth("PE")
    primary_fuses  = Fuse("FU1", "Transformer", poles=2)
    transformer    = Transformer("T1", "Control power", primary="480vac", secondary="120vac")
    X1, X2         = transformer.x1("X1"), transformer.x2("X2")
    secondary_fuse = Fuse("FU2", "Control power")
    power_supply   = PowerSupply("PS1", volts_in="120vac", volts_out="24vdc").pin(Earth, PE)
    DC_24V, DC_0V  = power_supply.pos("24vdc"), power_supply.neg("0vdc")

with Sheet("Control power"):
    with power(L1, L2), wire(primary_fuses):           load(transformer)
    with power(X1, ret=X2), wire(secondary_fuse):      load(power_supply)
    with power(X2):                                    feed(PE)
```

![The Control power sheet, with a fuse in each line to the transformer, a fuse between X1 and the power supply, and a row from X2 to ground](../images/circuits-transformer.svg)

`poles=2` makes one fuse holder with two fuses and one tag, so a row of two lines runs through it.

`transformer.x1` and `transformer.x2` are the two ends of the secondary. The text in the parentheses is the name that the drawing prints. The last row grounds X2.

## A reversing starter

```python
from ferrule.hardware.generic import Breaker, Contactor, MechInterlock, Motor, Overload, Pushbutton

with panel:
    gate_breaker  = Breaker("CB1", "Gate", poles=3)
    gate_overload = Overload("OL1", "Gate")
    open_starter  = Contactor("MF", "Open", aux="NO NC").mount(gate_overload)
    close_starter = Contactor("MR", "Close", aux="NO NC")
    interlock     = MechInterlock("MI1").mount(open_starter, close_starter)
    stop_button   = Pushbutton("PB2", "Stop", contacts="NC")
    open_button   = Pushbutton("PB3", "Open", contacts="NO")
    close_button  = Pushbutton("PB4", "Close", contacts="NO")
with machine:
    gate_motor    = Motor("MTR1", "Gate").pin(Earth, PE)

with Sheet("Gate motor"):
    with power(L1, L2, L3), wire(gate_breaker) as (A, B, C):
        with wire(open_starter):                       feed(gate_overload.poles)
    with power(C, B, A), wire(close_starter):          feed(gate_overload.poles)
    with power(gate_overload.poles):                   load(gate_motor)

with Sheet("Gate control"):
    with power(DC_24V, ret=DC_0V), wire(stop_button.nc, gate_overload.trip.nc), chain():
        with wire(Or(open_button, open_starter.aux), close_starter.aux.nc):   load(open_starter)
        with wire(Or(close_button, close_starter.aux), open_starter.aux.nc):  load(close_starter)
```

![The Gate motor sheet, with two contactors that feed one overload relay and the motor after it](../images/circuits-reversing.svg)

![The Gate control sheet, with the stop button and the overload contact ahead of the two coils, and a contact of each contactor in the row of the other](../images/circuits-reversing-control.svg)

Both contactors feed one overload, so each of their rows ends with `feed(gate_overload.poles)`. The row to the motor starts there, with `power(gate_overload.poles)`. `as (A, B, C)` names the three lines after the breaker, and `power(C, B, A)` takes them in the other order. That swaps two phases, and the motor turns the other way.

`chain()` wires the four contacts behind the overload from screw to screw, because most screws accept only two wires. [Core concepts](concepts.md#several-loads-on-one-wire) explains it.

Mount a `MechInterlock` on both contactors, and the page draws the mark between them. The electrical interlock is an NC contact of each contactor, in series with the coil of the other.

## A reversing starter with two overloads

```python
from ferrule.hardware.generic import Breaker, Contactor, Motor, Overload, Pushbutton

with panel:
    table_breaker  = Breaker("CB2", "Table", poles=3)
    left_overload  = Overload("OL2", "Table left")
    right_overload = Overload("OL3", "Table right")
    left_starter   = Contactor("M2L", "Table left", aux="NC").mount(left_overload)
    right_starter  = Contactor("M2R", "Table right", aux="NC").mount(right_overload)
    left_button    = Pushbutton("PB5", "Table left", contacts="NO")
    right_button   = Pushbutton("PB6", "Table right", contacts="NO")
    TB1            = Strip("TB1", U=Bank(2), V=Bank(2), W=Bank(2))
with machine:
    table_motor    = Motor("MTR2", "Table").pin(Earth, PE)

with Sheet("Table"):
    with power(L1, L2, L3), wire(table_breaker) as (D, E, F):
        with wire(left_starter, left_overload, (TB1.U, TB1.V, TB1.W)):  load(table_motor)
    with power(F, E, D), wire(right_starter, right_overload):           feed((TB1.U, TB1.V, TB1.W))
    with power(DC_24V, ret=DC_0V), wire(left_overload.trip.nc, right_overload.trip.nc), chain():
        with wire(left_button, right_starter.aux.nc):                   load(left_starter)
        with wire(right_button, left_starter.aux.nc):                   load(right_starter)
```

![The power rows of the Table sheet. The first runs through a contactor, its overload and three terminals to the motor. The second runs through the other contactor and its overload to the terminals beside those three](../images/circuits-terminals.svg)

Here each contactor has an overload of its own, and the two rows meet at terminals. `U=Bank(2)` is a pair of terminals that are jumpered together, one for each overload. The first row goes on through the pairs to the motor, and the second row ends on them with `feed()`.

The build never joins the rows by itself. If both rows end with `load(table_motor)`, each overload has its own three wires to the motor.

## An emergency stop with a safety relay

```python
from ferrule.hardware.generic import Contactor, EStop, Pushbutton, SafetyRelay

with panel:
    safety      = SafetyRelay("SR1", "Emergency stop").spare("out3", "aux")
    contactor_1 = Contactor("K1", "Machine power", aux="NC").spare("poles")
    contactor_2 = Contactor("K2", "Machine power", aux="NC").spare("poles")
    estop       = EStop("ES1", "Emergency stop", contacts="NC NC")
    reset       = Pushbutton("PB1", "Reset", contacts="NO")

with Sheet("Emergency stop"):
    with power(DC_24V, ret=DC_0V):
        load(safety)
        with wire(safety.out1):                        load(contactor_1)
        with wire(safety.out2):                        load(contactor_2)
    with power(safety.s11):
        sense(safety.s52)
        with wire(estop.contact[1].nc):
            sense(safety.s12)
            with wire(reset, contactor_1.aux.nc, contactor_2.aux.nc):  sense(safety.reset)
    with power(safety.s21):
        with wire(estop.contact[2].nc):                sense(safety.s22)
```

![The Emergency stop sheet, with the relay and the coils of its two contactors, then the first channel with the reset branch, then the second channel](../images/circuits-estop.svg)

The first contact of the e-stop is between S11 and S12, and the second is between S21 and S22. On this relay, two channels on four wires need S52 joined to S11, and `sense(safety.s52)` is that wire. The reset row is a branch behind the first contact. It runs through the button and an NC contact of each contactor to S34, which is `safety.reset`.

`SafetyRelay` has the terminal numbers of one maker. If yours prints another number for a terminal, write a type of your own, such as `class MyRelay(SafetyRelay): labels = {"S34": "Y2"}`.

ferrule never says that a safety function is right. Have a qualified person check the circuit against the manual of your relay.

## A solenoid valve and a load of your own type

```python
from ferrule.device import Device
from ferrule.hardware.generic import FloatSwitch, SolenoidValve
from ferrule.parts import Load

class CabinetFan(Device):
    takes = {"volts": ("volts", "motor"), "watts": ("draw", "motor")}
    motor = Load("+", Return("-"), symbol="box")

with panel:
    fan        = CabinetFan("FAN1", "Cabinet fan", volts="24vdc", watts=5)
with machine:
    tank_full  = FloatSwitch("FS1", "Tank full")
    fill_valve = SolenoidValve("SV1", "Fill", volts="24vdc", watts=4)

with Sheet("Fill"):
    with power(DC_24V, ret=DC_0V):
        with wire(tank_full.nc):                       load(fill_valve)
        load(fan)
```

![The Fill sheet, with the float switch and the valve in the first row and the fan in the second](../images/circuits-valve.svg)

`volts=` and `watts=` say what a load is built for and what it draws. The build compares the voltage with that of the supply, and adds the watts to what the supply feeds.

`takes` lets your own type accept the two keywords. Each entry names the kind of value and the part that it describes, here `motor`.

On AC, `watts=` gives the build no current, because the build doesn't know the power factor. The power factor of a heater is 1. `HeatingElement` in `ferrule.hardware.generic` says so already. In a heater class of your own, write the line `resistive = True`.

## A controller of your own type

```python
from ferrule.device import Device
from ferrule.hardware.generic import Contactor
from ferrule.parts import Contact, Load

class HeatController(Device):
    supply = Load("1", Return("2"), symbol="box", default=True)
    output = Contact(no=("3", "4"))
    earth  = Earth("PE")

with panel:
    oven_control = HeatController("TIC1", "Oven")
    oven_heat    = Contactor("K3", "Oven heat").spare("poles")

with Sheet("Oven"):
    with power(DC_24V, ret=DC_0V):
        load(oven_control)
        with wire(oven_control.output):                load(oven_heat)
    with power(PE):                                    feed(oven_control.earth)
```

![The Oven sheet, with the supply of the controller, its contact in the row of the contactor, and its ground](../images/circuits-controller.svg)

A device with more pins has one part for each job: its supply, a contact, its ground. `default=True` marks the part that the bare name means, so `load(oven_control)` lands on `supply`. A row names the other parts. The box symbol has no ground pin, so the ground wire has a row of its own.

A pin that reads a signal, such as one of a PLC card, is an `Input` in a `Group` with its common: `run = Input("5", volts="12..24vdc")`, `com = Pin("6")` and `inputs = Group("run", common="6")`. All three come from `ferrule.parts`. `volts=` is the voltage or the range that the input is made for. The build compares it with the voltage of the supply that the two pins are on.
