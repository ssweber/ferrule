"""A pump panel: the example in the top-level README.

A PLC starts a pump through a relay and a motor starter. A door switch and a
tank float tell the PLC when it may run. Python names say what each device is;
the strings are the tags printed on the drawing.

For illustration only, not a design to build from.
"""

from ferrule import *
from ferrule.hardware.automationdirect import C0_10DD2E_D
from ferrule.hardware.generic import Breaker, Contactor, ControlRelay, LimitSwitch, Motor, Overload, PowerSupply

Project("Pump", numbering="sequential")

panel = Location("Panel")
field = Location("Field")

with panel:
    L1, L2, L3 = Rail("L1"), Rail("L2"), Rail("L3")  # 480 VAC in
    PE = Rail("PE", earth=True)                      # the panel's ground bar

    pump_breaker   = Breaker("CB1", "Pump", poles=3)
    supply_breaker = Breaker("CB2", "24V supply", poles=3)
    power_supply   = PowerSupply("PS1", volts_in="480vac", volts_out="24vdc", phases=3).pin(Earth, PE)
    DC_24V, DC_0V  = power_supply.pos("24vdc"), power_supply.neg("0vdc")

    pump_overload  = Overload("OL1", "Pump overload")
    pump_starter   = Contactor("M1", "Pump starter", aux="NO").mount(pump_overload)
    pump_relay     = ControlRelay("CR1", "Pump run")

    plc            = (C0_10DD2E_D("PLC1")
                      .pin({("C1", "C2", "C0", "0V"): DC_0V, ("V1", "V2", "24vdc"): DC_24V, Earth: PE})
                      .spare("X4", "X5", "X6", "X7", "X8", "Y2", "Y3", "Y4", "Y5", "Y6", "ETH"))

with field:
    pump           = Motor("MTR1", "Pump").pin(Earth, PE)
    door_switch    = LimitSwitch("LS1", "Door closed")
    tank_float     = LimitSwitch("LS2", "Tank has water")

with Sheet("Power"):
    with power(L1, L2, L3):
        with wire(pump_breaker, pump_starter, pump_overload):   load(pump)
        with wire(supply_breaker):                              load(power_supply)

with Sheet("PLC inputs"):
    with power(DC_24V):
        with wire(door_switch):                     sense(plc.x[1])
        with wire(tank_float):                      sense(plc.x[2])
        comment("Pump running")
        with wire(pump_starter.aux):                sense(plc.x[3])

with Sheet("Pump control"):
    with power(DC_24V, ret=DC_0V):
        with wire(plc.y[1]):                        load(pump_relay)
        with wire(pump_relay, ~pump_overload.trip): load(pump_starter)
