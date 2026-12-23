"""Tumbler electrical package, 9-sheet revision, transcribed into ferrule.

Answer key for the DSL: every row below corresponds to a row on the PDF, corrected where the PDF is
wrong or silent. For illustration only, not a design for construction: see README.md.
Tumbler is a controls retrofit. `leads=` gives the colors of factory wiring that was left in place.

A power block's `ret=` connects the Return pins of the parts that its rows end on. Other pins
that no row reaches are declared with `.pin(function_or_label, point)` or `.pin({...})`, or marked
`.spare()`. Pin functions: Return (the always-connected side of a load), Supply, Earth, Shield.
"""
from ferrule import *
from ferrule.hardware.automationdirect import C0_04THM, C0_10DD2E_D, PH50MLI, PSR_24_120_3, RS4N_DE
from ferrule.hardware.generic import (
    HMI, AuxBlock, Breaker, Contactor, ControlRelay, Fuse, GasValve, Horn, IgnitionControl, LimitSwitch,
    Motor, Overload, Sensor, TempSwitch, Thermocouple)
from ferrule.parts import Load
from ferrule.quantities import VA

# ── Stand-ins ──────────────────────────────────────────────────────────
# The PDF names no part for these devices. Each stand-in maps the pins of its type to the labels that the PDF prints.
class TumblerBreaker(Breaker):              # CB1, sheet 2
    labels = {"1": "1L1", "2": "2T1", "3": "3L2", "4": "4T2", "5": "5L3", "6": "6T3"}
class TumblerFuse(Fuse):                    # FU1, sheet 4
    labels = {"1": "1L1", "2": "2T1"}
class TumblerMotor(Motor):                  # MTR1 and MTR2, sheet 2
    labels = {"T1": "U", "T2": "V", "T3": "W", "PE": "E"}

class TumblerLimitSwitch(LimitSwitch):      # LS1 to LS3, sheets 4 and 8
    labels = {"13": "1", "14": "2"}
class TumblerTempSwitch(TempSwitch):        # TS1 and TS2, sheet 8
    labels = {"11": "1", "12": "2"}
class TumblerRelay(ControlRelay, contacts={"1..2": "NO"}):   # R4: coil A1-A2 on sheet 8, contact 1-2 on sheet 4
    pass
class TumblerHMI(HMI):                      # HMI1, sheet 7. The PDF draws no Ethernet port, so ETH stays.
    labels = {"+": "1", "-": "2", "FG": "3"}
class TumblerThermocouple(Thermocouple):    # TH1, sheet 5. The PDF draws pins 1 to 4. Its wires land on 1 and 2.
    labels = {"+": "1", "-": "2"}
# This one states what a coil draws: 7.5 VA sealed and 75 VA inrush, as the coil of a WEG CWB18 or CWB25 does at 60 Hz.
# The figures are on page tMRC-194 of AutomationDirect's CWB catalog.
class TumblerContactor(Contactor):          # C1 and C2, sheets 2 and 6
    coil = Load("A1", Return("A2"), symbol="coil", default=True, tolerance=tolerance_of("contactor-coil"),
                draw=VA(sealed=7.5, inrush=75))

Project("Tumbler", numbering="sequential", job="1")   # the PDF prints "Prj nb: 1"

# ── Locations ──────────────────────────────────────────────────────────
MAIN = Location("MainPanel")
HMIP = Location("HMIPanel")
MACH = Location("Tumbler")          # the machine: field devices and sheet 8's dashed box

with MAIN:   # ── Incoming supply, mounted in the main panel ───────────────
    L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")   # lands on TB1
    PE = Rail.earth("PE")                            # protective earth: the main panel's ground bar

# ── Devices, by where they are mounted ─────────────────────────────────
with MAIN:
    CB1  = TumblerBreaker("CB1", poles=3)
    PWS1 = PSR_24_120_3("PWS1", volts_in="480vac", volts_out="24vdc", amps=5).pin(Earth, PE)   # AutomationDirect PSR-24-120-3 spec sheet. The 240 V delta version of this machine uses a PSA-24-120, also 5 A.
    T1   = PH50MLI("T1", primary="480vac", secondary="24vac", va=50)   # Hammond catalog, PH series
    DC_24V,   DC_0V    = PWS1.pos("24vdc"), PWS1.neg("0vdc")   # supply names are declared, never invented
    AC_24V_A, AC_24V_B = T1.x1("24vac-A"),  T1.x2("24vac-B")

    OL1  = Overload("OL1", "RotateTOR")              # trip contact drawn as "C3 RotateTOR"
    OL2  = Overload("OL2", "BlowerTOR")              # trip contact drawn as "C4 BlowerTOR"
    C1   = TumblerContactor("C1", "Rotate").mount(OL1, AuxBlock("AUX1", aux={"54..53": "NO", "61..62": "NC"}))   # coil drawn as "R1". The aux contact on 53-54 is a front aux block. The drawing gives no part, and draws 54 before 53.
    C2   = TumblerContactor("C2", "Blower").mount(OL2, AuxBlock("AUX2", aux={"54..53": "NO", "61..62": "NC"}))   # coil drawn as "R2"

    PLC1 = (C0_10DD2E_D("PLC1", "PLC")
            .pin({("C1", "C2", "C0", "0V"):    DC_0V,   # the PDF puts C0 on 24vdc. See README.md.
                  ("V1", "V2", "24vdc"):       DC_24V,
                  Earth:                       PE})  # GRD is unconnected on the PDF
            .spare("X7", "X8", "Y5", "Y6"))
    AI2  = C0_04THM("AI2", "Therm card", cpu=PLC1).spare("tc[2]", "tc[3]", "tc[4]", "Common-1", "Common-2", "Common-3")  # Commons unconnected (shields not landed)
    R5_8 = (RS4N_DE("R5-8", relays="R5..R8")
            .pin("1..4", DC_0V, jumpered=True)       # coil commons
            .pin(("15", "14", "13"), AC_24V_A, jumpered=True))   # ch 1-3 contact commons, fed at 15
    R5, R6, R7, R8 = R5_8.relays
    R4   = TumblerRelay("R4", "SailRelay")

    TB1  = Strip("TB1")                              # Sheet 3's numbers for these three strips have
    TB2  = Strip("TB2")                              # gaps or do not start at 1, so no row names
    TB3  = Strip("TB3")                              # their terminals yet. See README.md.
    TB4  = Strip("TB4", T=Terminals(4, wires=4))     # 15, 24, 25 and 26, on a barrier strip

with MACH:
    MTR1 = TumblerMotor("MTR1", "RotateMotor").pin(Earth, PE)
    MTR2 = TumblerMotor("MTR2", "BlowerMotor", speed_switch="NO",     # closed at running speed
                        leads={"speed.in": "WHT/BRN", "speed.out": "BRN/WHT"}).pin(Earth, PE)
    R3   = IgnitionControl("R3", "Intermittent Burner Control",
                           leads={"2": "White/Purple"})   # drawn as a relay: call-for-heat input
                                                          # A1-A2, gas valve output 2
    FU1  = TumblerFuse("FU1")
    LS1  = TumblerLimitSwitch("LS1", "Door")         # NO, closed when the door is shut
    LS2  = TumblerLimitSwitch("LS2", "Lint")         # NO
    LS3  = TumblerLimitSwitch("LS3", "Sail",         # NO sail switch, closed by airflow
                              leads={"in": "ORG/BRN", "out": "WHT/ORG"})
    LS4  = Sensor("LS4", "Rotate").pin(Return, DC_0V)  # NO 3-wire PNP prox; the PDF omits the 0V lead
    TS1  = TumblerTempSwitch("TS1", "CabinetLimit",  # high limits, closed when cool: ~ in rows
                             leads={"in": "VLT", "out": "VLT"})
    TS2  = TumblerTempSwitch("TS2", "Burner Loop Overheat", leads={"out": "Purple"})
    SV1  = GasValve("SV1")
    TH1  = TumblerThermocouple("TH1", type="J")

with HMIP:
    HMI1 = TumblerHMI("HMI1").pin(Earth, PE)
    AS1  = Horn("AS1")
    TB5  = Strip("TB5", V24=Terminals(1), N=Bank(2), T16=Terminals(1))   # 24vdc, 0vdc (jumpered), 16

# Cables span locations, so they sit outside the blocks.
# Core assignments (cbl1: +24V, 24vac-B, 1, 2, 26, -, -, -, PE; cbl2: +24V, 0V, 16, PE)
# are derived and kept in ferrule.lock.
cbl1 = Cable("cbl1", cores=9, ends=(MAIN, MACH))
cbl2 = Cable("cbl2", cores=4, ends=(MAIN, HMIP))
eth1 = Cable("eth1", "Cat6 patch", ends=(PLC1.ethernet, HMI1.ethernet))   # not drawn on the PDF


# ── Sheets (the table of contents is generated as sheet 1) ──────────────
with Sheet("AC Power"):
    with power(L1, L2, L3):
        with wire(C1, OL1("L4,L5,L6")):     load(MTR1)

    with power(L1, L3, L2):                              # phases swapped
        with wire(C2, OL2("L7,L8,L9")):     load(MTR2)

    with power(L1, L2, L3):
        with wire(CB1("L10,L11,L12")) as (L10, L11, L12):
            load(PWS1)
            with power(L10, L11):
                load(T1)

with Sheet("DC & TB Blocks", show=[TB1, TB2, TB3]):
    ...

with Sheet("PLC"):
    with power(DC_24V):
        with wire(FU1("20")):                            # one fuse, two field switches
            with wire(LS1("1")):            sense(PLC1.x[1])
            with wire(LS2("2")):            sense(PLC1.x[2])
        with wire(R4.contact("3")):         sense(PLC1.x[3])    # airflow proven, via SailRelay
        with wire(LS4("4")):                sense(PLC1.x[4])
        with wire(C1.aux("5")):             sense(PLC1.x[5])    # RotateFB
        with wire(C2.aux("6")):             sense(PLC1.x[6])    # BlowerFB

        with wire(PLC1.y[1]("9")):          load(R5)
        with wire(PLC1.y[2]("10")):         load(R6)
        with wire(PLC1.y[3]("11")):         load(R7)
        with wire(PLC1.y[4]("12")):         load(R8)

with Sheet("PLC - Therm Card"):
    with power(TH1("22,21")):               sense(AI2.tc[1])

with Sheet("Control"):
    with power(AC_24V_A, ret=AC_24V_B):
        with wire(R5("13"), ~OL1.trip("17")):    load(C1)
        with wire(R6("14"), ~OL2.trip("18")):    load(C2)
        with wire(R7("15")) as CALL_HEAT:        ...   # continues on Burner Loop

    with power(DC_24V):
        with wire(R8("16")) as HORN:             ...   # continues on HMI

with Sheet("HMI"):
    with power(DC_24V, ret=DC_0V):
        with wire(TB5.V24):                 load(HMI1)
    with power(HORN, ret=DC_0V):
        with wire(TB5.T16):                 load(AS1)

with Sheet("Burner Loop"):
    with power(CALL_HEAT, ret=AC_24V_B):
        with wire(TB4[1], LS3("24"), TB4[2]):            # airflow proven
            load(R4.coil)                                # SailRelay, read back on x3
            with wire(MTR2.speed("25"), TB4[3], ~TS1("26"), TB4[4], ~TS2):   # at speed, cabinet limit, overheat
                load(R3.call)                            # call for heat

    # One wire runs from R3 to the gas valve. Wire 7 on the PDF is a stand-in, not a real wire.
    with power(R3.valve("8"), ret=AC_24V_B):             load(SV1)

with Sheet("Cables", show=[cbl1, cbl2]):
    ...
