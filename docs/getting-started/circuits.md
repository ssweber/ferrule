# Common circuits

Three circuits to copy: a control transformer, an emergency stop with a safety relay, and a solenoid valve beside a load of your own type. The Python blocks of this page, put together in order, are one file that builds. The second and third blocks each need the first. The first needs one of the others, because nothing else uses its 24 V. They show how to write each circuit. They are not designs to build from.

## A control transformer

```python
from ferrule import *
from ferrule.hardware.generic import Fuse, PowerSupply, Transformer

panel   = Location("Panel")
machine = Location("Machine")

with panel:
    L1, L2         = Rail.supply("L1", "L2", volts="480vac")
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
        with wire(~estop.contact[1]):
            sense(safety.s12)
            with wire(reset, ~contactor_1.aux, ~contactor_2.aux):  sense(safety.reset)
    with power(safety.s21):
        with wire(~estop.contact[2]):                  sense(safety.s22)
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
        with wire(~tank_full):                         load(fill_valve)
        load(fan)
```

![The Fill sheet, with the float switch and the valve in the first row and the fan in the second](../images/circuits-valve.svg)

`volts=` and `watts=` say what a load is built for and what it draws. The build compares the voltage with that of the supply, and adds the watts to what the supply feeds.

`takes` lets your own type accept the two keywords. Each entry names the kind of value and the part that it describes, here `motor`.

On AC, `watts=` gives the build no current, because the build doesn't know the power factor. The power factor of a heater is 1. `HeatingElement` in `ferrule.hardware.generic` says so already. In a heater class of your own, write the line `resistive = True`.
