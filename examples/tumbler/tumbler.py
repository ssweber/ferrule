"""Tumbler electrical package, 9-sheet revision, transcribed into ferrule.

Answer key for the DSL: every row below corresponds to a row on the PDF,
corrected where the PDF is wrong or silent (see README.md).
For illustration only, not a design for construction: see README.md.
"""
from ferrule import *

# ── Locations ──────────────────────────────────────────────────────────
MAIN = Location("MainPanel")
HMIP = Location("HMIPanel")
MACH = Location("Tumbler")          # the machine: field devices and sheet 8's dashed box

# ── Incoming supply ────────────────────────────────────────────────────
L1, L2, L3 = Rail("L1"), Rail("L2"), Rail("L3")      # 480 VAC, lands on TB1

# ── Devices, by where they are mounted ─────────────────────────────────
with MAIN:
    CB1  = Breaker("CB1", poles=3)
    PWS1 = PowerSupply("PWS1", volts_in=480, volts_out=24)
    T1   = Transformer("T1", primary=480, secondary=24)
    P24, P0V = PWS1.pos, PWS1.neg                    # 24vdc, 0vdc
    ACA, ACB = T1.x1, T1.x2                          # 24vac-A, 24vac-B

    C1   = Contactor("C1", aux="NO").coil_to(ACB)    # drawn as C1 + coil "R1 Rotate"
    C2   = Contactor("C2", aux="NO").coil_to(ACB)    # drawn as C2 + coil "R2 Blower"
    OL1  = Overload("OL1")                           # trip contact drawn as "C3 RotateTOR"
    OL2  = Overload("OL2")                           # trip contact drawn as "C4 BlowerTOR"

    PLC1 = Click("PLC1", "C0-10DD2E-D") \
            .c1(P0V).c2(P0V).v1(P24).v2(P24).c0(P24) \
            .pin("24vdc", P24).pin("0V", P0V) \
            .unused("X7", "X8", "Y5", "Y6") \
            .ground()                                # GRD is unconnected on the PDF
    AI2  = Click("AI2", "C0-04THM").unused("tc[2]", "tc[3]", "tc[4]")
    R5_8 = RelayModule("R5-8", "RS4N-DE").coil_common(P0V, jumpered=True) \
            .pin(("13", "14", "15"), ACA, jumpered=True)   # ch 1-3 contact commons, fed once
    R4   = ControlRelay("R4", "SailRelay").coil_to(ACB)

    TB1  = Strip("TB1")                              # strips are named here; which terminal
    TB2  = Strip("TB2")                              # each wire lands on is derived, then frozen
    TB3  = Strip("TB3")                              # in the map
    TB4  = Strip("TB4")

with MACH:
    MTR1 = Motor("MTR1", "RotateMotor").ground()
    MTR2 = Motor("MTR2", "BlowerMotor", speed_switch="NO").ground()   # closed at running speed
    R3   = IgnitionControl("R3", "IntermittentBurnerControl").to(ACB) # drawn as a relay: call-for-heat
                                                                      # input A1-A2, valve output 1-2
    FU1  = Fuse("FU1")
    LS1  = LimitSwitch("LS1", "Door")                # NO, closed when the door is shut
    LS2  = LimitSwitch("LS2", "Lint")                # NO
    LS3  = LimitSwitch("LS3", "Sail")                # NO sail switch, closed by airflow
    LS4  = Prox3W("LS4", "Rotate").neg(P0V)          # NO 3-wire prox; the PDF omits the 0V lead
    TS1  = TempSwitch("TS1", "CabinetLimit")         # high limits, closed when cool: ~ in rows
    TS2  = TempSwitch("TS2", "BurnerLoopOverheat")
    SV1  = GasValve("SV1").to(ACB)
    TH1  = Thermocouple("TH1", type="J")

with HMIP:
    HMI1 = HMI("HMI1").to(P0V).ground()
    AS1  = Horn("AS1").to(P0V)
    HTB1 = Strip("TB1")                              # same tag, other panel

# Cables span locations, so they sit outside the blocks.
cbl1 = Cable("cbl1", cores=9, ends=(MAIN, MACH))
cbl2 = Cable("cbl2", cores=4, ends=(MAIN, HMIP))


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
    with power(P24):
        with wire(FU1("20")):                            # one fuse, two field switches
            with wire(LS1("1")):            sense(PLC1.x[1])
            with wire(LS2("2")):            sense(PLC1.x[2])
        with wire(R4.contact("3")):         sense(PLC1.x[3])    # airflow proven, via SailRelay
        with wire(LS4("4")):                sense(PLC1.x[4])
        with wire(C1.aux("5")):             sense(PLC1.x[5])    # RotateFB
        with wire(C2.aux("6")):             sense(PLC1.x[6])    # BlowerFB

        with wire(PLC1.y[1]("9")):          load(R5_8.coil[1])
        with wire(PLC1.y[2]("10")):         load(R5_8.coil[2])
        with wire(PLC1.y[3]("11")):         load(R5_8.coil[3])
        with wire(PLC1.y[4]("12")):         load(R5_8.coil[4])

with Sheet("PLC - Therm Card"):
    with power(TH1("22,21")):               sense(AI2.tc[1])

with Sheet("Control"):
    with power(ACA):
        with wire(R5_8.ch[1]("13"), ~OL1.trip("17")):    load(C1.coil)
        with wire(R5_8.ch[2]("14"), ~OL2.trip("18")):    load(C2.coil)
        with wire(R5_8.ch[3]("15")) as CALL_HEAT:        ...   # continues on Burner Loop

    with power(P24):
        with wire(R5_8.ch[4]("16")) as HORN:             ...   # continues on HMI

with Sheet("HMI"):
    with power(P24):                        load(HMI1)
    with power(HORN):                       load(AS1)
    PLC1.ethernet(HMI1.ethernet)                         # not drawn on the PDF

with Sheet("Burner Loop"):
    with power(CALL_HEAT):
        with wire(LS3("24")):                            # airflow proven
            load(R4.coil)                                # SailRelay, read back on x3
            with wire(MTR2.speed("25"), ~TS1("26"), ~TS2):   # at speed, cabinet limit, overheat
                load(R3.call)                            # call for heat

    with power(ACA):                                     # wire 7: from 24vac-A, not drawn on the PDF
        with wire(R3.valve("8")):           load(SV1)

with Sheet("Cables", show=[cbl1, cbl2]):
    ...

# ── Map: cables and factory harness colours ────────────────────────────
wiremap = WireMap({
    cbl1: [P24, ACB, "1", "2", "15", None, None, None, PE],
    cbl2: [P24, P0V, "16", PE],
    LS3:        {"in": "ORG/BRN", "out": "WHT/ORG"},
    MTR2.speed: {"in": "WHT/BRN", "out": "BRN/WHT"},
    TS1:        {"in": "VLT",     "out": "VLT"},
    TS2:        {"out": "Purple"},
})
