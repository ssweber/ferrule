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

PANEL = Location("Panel")
FIELD = Location("Field")

with PANEL:
    L1, L2, L3 = Rail("L1"), Rail("L2"), Rail("L3")  # 480 VAC in
    PE = Rail("PE", earth=True)                      # the panel's ground bar

    PUMP_BREAKER   = Breaker("CB1", "Pump", poles=3)
    SUPPLY_BREAKER = Breaker("CB2", "24V supply", poles=3)
    POWER_SUPPLY   = PowerSupply("PS1", volts_in="480vac", volts_out="24vdc", phases=3).pin(Earth, PE)
    DC_24V, DC_0V  = POWER_SUPPLY.pos("24vdc"), POWER_SUPPLY.neg("0vdc")

    PUMP_OVERLOAD  = Overload("OL1", "Pump overload")
    PUMP_STARTER   = Contactor("M1", "Pump starter", aux="NO", fitted=[PUMP_OVERLOAD])
    PUMP_RELAY     = ControlRelay("CR1", "Pump run")

    PLC            = (C0_10DD2E_D("PLC1")
                      .pin({("C1", "C2", "C0", "0V"): DC_0V, ("V1", "V2", "24vdc"): DC_24V, Earth: PE})
                      .unused("X4", "X5", "X6", "X7", "X8", "Y2", "Y3", "Y4", "Y5", "Y6", "ETH"))

with FIELD:
    PUMP           = Motor("MTR1", "Pump").pin(Earth, PE)
    DOOR_SWITCH    = LimitSwitch("LS1", "Door closed")
    TANK_FLOAT     = LimitSwitch("LS2", "Tank has water")

with Sheet("Power"):
    with power(L1, L2, L3):
        with wire(PUMP_BREAKER, PUMP_STARTER, PUMP_OVERLOAD):   load(PUMP)
        with wire(SUPPLY_BREAKER):                              load(POWER_SUPPLY)

with Sheet("PLC inputs"):
    with power(DC_24V):
        with wire(DOOR_SWITCH):                     sense(PLC.x[1])
        with wire(TANK_FLOAT):                      sense(PLC.x[2])
        comment("Pump running")
        with wire(PUMP_STARTER.aux):                sense(PLC.x[3])

with Sheet("Pump control"):
    with power(DC_24V, ret=DC_0V):
        with wire(PLC.y[1]):                        load(PUMP_RELAY)
        with wire(PUMP_RELAY, ~PUMP_OVERLOAD.trip): load(PUMP_STARTER)
