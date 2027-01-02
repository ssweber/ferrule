"""Tumbler electrical package, 9-sheet revision, transcribed into ferrule.

Answer key for the DSL: every row below corresponds to a row on the PDF, corrected where the PDF is
wrong or silent, and where the box of the 480 V machine is wired in another way. For illustration
only, not a design for construction: see README.md.

Tumbler is a controls retrofit. `leads=` gives the colors of factory wiring that was left in place.

A power block's `ret=` connects the Return pins of the parts that its rows end on. Other pins
that no row reaches are declared with `.pin(function_or_label, point)` or `.pin({...})`, or marked
`.spare()`. Pin functions: Return (the always-connected side of a load), Supply, Earth, Shield.
"""
from ferrule import *
from ferrule.hardware.automationdirect import C0_04THM, C0_10DD2E_D, PH50MLI, PSR_24_120_3, RS4N_DE, ZL_C0_CBL20, ZL_RTB20
from ferrule.hardware.generic import (
    HMI, AuxBlock, Breaker, Contactor, ControlRelay, Fuse, GasValve, Horn, IgnitionControl, LimitSwitch,
    Motor, Overload, Sensor, TempSwitch, Thermocouple)
from ferrule.parts import Contact, Load, Pin
from ferrule.quantities import VA

# ── Parts in the box ───────────────────────────────────────────────────
# The PDF names no part for these devices, so each number comes from the label of the part in the box of the 480 V
# machine. A label that is short or partly hidden is completed from the maker's sheet, and the comment says so. The
# ratings are from AutomationDirect's sheets at https://cdn.automationdirect.com/static/specs/, read on 2026-12-28.
# Each catalog text is put together from what these sheets say about the part.
class GMCB_3D_1(Breaker, poles=3):          # CB1, sheet 2. The label reads Gladiator GMCB, 1 A, type D.
    part, maker, catalog = "GMCB-3D-1", "Gladiator", "Miniature supplementary protector, 1 A, 3-pole, D curve"
    amps = 1                                # page tCPR-280 of gladiatormcbul1077.pdf lists one such part with 3 poles
    labels = {"1": "1L1", "2": "2T1", "3": "3L2", "4": "4T2", "5": "5L3", "6": "6T3"}   # as the PDF prints them
class TK26E_005(Overload):                  # OL1. The label reads TK26E, 5-7.5A.
    part, maker, catalog = "TK26E-005", "Fuji Electric", "TK26E series thermal overload relay, 5.0-7.5 A"
    amps = (5, 7.5)                         # page tMRC-62 of fujitk26e.pdf has the number for the range
class TK26E_1P7(Overload):                  # OL2. The label reads TK26E, 1.7-2.6A.
    part, maker, catalog = "TK26E-1P7", "Fuji Electric", "TK26E series thermal overload relay, 1.7-2.6 A"
    amps = (1.7, 2.6)                       # the same page
# The aux block hides part of C1's label, which reads "C-E04P". It hides the number of C2, whose label has the same
# ratings. No label shows the voltage of a coil. The coils are on 24 VAC, and page tMRC-47 of fujimc9150.pdf lists one
# SC-E04P with a coil for 24 VAC.
class SC_E04P_24VAC(Contactor):             # C1 and C2, sheets 2 and 6
    part, maker, catalog = "SC-E04P-24VAC", "Fuji Electric", "SC-E04P series IEC contactor, 18 A, 24 VAC (60 Hz) coil"
    volts = "24vac"
    hp = 10                                 # page tMRC-47: a three-phase motor at 440 to 480 V
    # Page tMRC-50, frame sizes E02 to E05 at 60 Hz: 9 VA sealed and 95 VA inrush. The coil picks up from 0.85 to 1.1
    # times its voltage.
    coil = Load("A1", Return("A2"), symbol="coil", default=True, tolerance=(0.15, 0.10), draw=VA(sealed=9, inrush=95))
class KPR_SCE_24(ControlRelay, contacts="SPDT"):   # R4: coil on sheet 8, contact on sheet 4. The label has the number.
    part, maker, catalog = "KPR-SCE-24VAC/DC-1C", "Klemsan", "Interface relay, 24 VAC/VDC coil, SPDT, 6 A"
    volts = "24vac/dc"
    va = 0.2                                # page tREL-10 of slimrelays.pdf: less than 0.2 VA on AC. The page writes the number as KPR-SCE-24VACDC-1.
class CM5_T4W(HMI):                         # HMI1, sheet 7. The label has the number.
    part, maker, catalog = "CM5-T4W", "AutomationDirect", "C-more CM5 series touch screen HMI, 4 in color TFT LCD"
    volts = "10.2..26.4vdc"                 # page tCM5-9 of cm5t4w.pdf gives this range and the 8 W
    watts = 8
    # The four places of the power plug, from page 4-13 of the CM5 hardware user manual (manuals/cm5userm/ch4.pdf). The
    # panel prints an earth mark for GND. The manual warns against connecting PF.
    labels = {"FG": "GND"}
    pf = Pin("PF", spare=True)
    terminals = ("+", "-", "PF", "FG", "ETH")

# ── Stand-ins ──────────────────────────────────────────────────────────
# These devices are on the machine, and the PDF names no part for them. Each stand-in maps the pins of its type to the
# labels that the PDF prints.
class TumblerFuse(Fuse):                    # FU1, sheet 4
    labels = {"1": "1L1", "2": "2T1"}
class TumblerMotor(Motor):                  # MTR1 and MTR2, sheet 2
    labels = {"T1": "U", "T2": "V", "T3": "W", "PE": "E"}

class TumblerLimitSwitch(LimitSwitch):      # LS1 to LS3, sheets 4 and 8. The PDF draws one NO contact.
    contact = Contact(no=("1", "2"), symbol="limit_switch")
class TumblerTempSwitch(TempSwitch):        # TS1 and TS2, sheet 8
    labels = {"11": "1", "12": "2"}
class TumblerThermocouple(Thermocouple):    # TH1, sheet 5. The PDF draws pins 1 to 4. Its wires land on 1 and 2.
    labels = {"+": "1", "-": "2"}

drawing = Project("Tumbler", job="1")   # the PDF prints "Prj nb: 1"

# ── Locations ──────────────────────────────────────────────────────────
MAIN = Location("MainPanel")
HMIP = Location("HMIPanel")
MACH = Location("Tumbler")          # the machine: field devices and sheet 8's dashed box

with MAIN:   # ── Incoming supply, mounted in the main panel ───────────────
    L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")   # lands on TB1
    PE = Rail.earth("PE")                            # protective earth: the main panel's ground bar

# ── Cables, which span locations. The rows name their cores ─────────────
cbl1 = Cable("cbl1", cores=9, colors=["BK"] * 8 + ["GN"], ends=(MAIN, MACH))   # 6 to 8 are empty
cbl2 = Cable("cbl2", cores=4, colors=["BK", "WH", "RD", "GN"], ends=(MAIN, HMIP))

# ── Devices, by where they are mounted ─────────────────────────────────
with MAIN:
    TB1  = Strip("TB1", L1=Bank(2), L2=Bank(2), L3=Bank(2))   # ferrule numbers TB1, TB2 and TB3. The PDF has other numbers (README.md).
    TB2  = Strip("TB2", P=Bank(6), N=Bank(4))               # 24vdc and 0vdc
    TB3  = Strip("TB3", A=Bank(2), B=Bank(4))               # 24vac-A and 24vac-B
    TB4  = Strip("TB4", T=Terminals(4, wires=4))     # 15, 24, 25 and 26, on a barrier strip

    CB1  = GMCB_3D_1("CB1")
    PWS1 = PSR_24_120_3("PWS1", volts_in="480vac", volts_out="24vdc", amps=5).pin(Earth, PE)   # AutomationDirect PSR-24-120-3 spec sheet. The 240 V delta version of this machine uses a PSA-24-120, also 5 A.
    T1   = PH50MLI("T1", primary="480vac", secondary="24vac", va=50)   # Hammond catalog, PH series
    DC_24V,   DC_0V    = PWS1.pos("24vdc"), PWS1.neg("0vdc")   # supply names are declared, never invented
    AC_24V_A, AC_24V_B = T1.x1("24vac-A"),  T1.x2("24vac-B")

    OL1  = TK26E_005("OL1", "RotateTOR")             # trip contact drawn as "C3 RotateTOR"
    OL2  = TK26E_1P7("OL2", "BlowerTOR")             # trip contact drawn as "C4 BlowerTOR"
    C1   = SC_E04P_24VAC("C1", "Rotate").mount(OL1, AuxBlock("AUX1", aux="NO NC"))   # coil drawn as "R1". The front aux block has 53-54 and 61-62.
    C2   = SC_E04P_24VAC("C2", "Blower").mount(OL2, AuxBlock("AUX2", aux="NO NC"))   # coil drawn as "R2"

    PLC1 = (C0_10DD2E_D("PLC1", "PLC")
            .pin({("C1", "C2", "C0"):  TB2.N,   # the PDF puts C0 on 24vdc. See README.md.
                  ("V1", "V2"):        TB2.P,
                  "0V":                DC_0V,   # the power of the CPU comes straight from PWS1
                  "24vdc":             DC_24V,
                  Earth:               PE})  # GRD is unconnected on the PDF
            .spare("X7", "X8", "Y5", "Y6"))
    ZL1  = ZL_RTB20("ZL1").mount([ZL_C0_CBL20(), PLC1])   # the terminal module in the box. The PDF leaves it out
    AI2  = C0_04THM("AI2", "Therm card", cpu=PLC1).spare("tc[2]", "tc[3]", "tc[4]", "Common-1", "Common-2", "Common-3")  # Commons unconnected (shields not landed)
    R5_8 = (RS4N_DE("R5-8", relays="R5..R8")
            .pin("1..4", TB2.N, jumpered=True)       # coil commons
            .pin(("15", "14", "13"), TB3[2], jumpered=True))   # ch 1-3 contact commons, fed at 15. Each terminal of TB3.A has one wire in the box, and which wire is on 2 is not known.
    R5, R6, R7, R8 = R5_8.relays
    R4   = KPR_SCE_24("R4", "SailRelay")

with MACH:
    MTR1 = TumblerMotor("MTR1", "RotateMotor").pin(Earth, PE)
    MTR2 = TumblerMotor("MTR2", "BlowerMotor", speed_switch="NO",     # closed at running speed
                        leads={"speed.in": "WHT/BRN", "speed.out": "BRN/WHT"}).pin(Earth, PE)
    R3   = IgnitionControl("R3", "Intermittent Burner Control",
                           leads={"2": "White/Purple"}).pin(Return, cbl1[2])   # drawn as a relay: call-for-heat
                                                                               # input A1-A2, gas valve output 2
    FU1  = TumblerFuse("FU1")
    LS1  = TumblerLimitSwitch("LS1", "Door")         # NO, closed when the door is shut
    LS2  = TumblerLimitSwitch("LS2", "Lint")         # NO
    LS3  = TumblerLimitSwitch("LS3", "Sail",         # NO sail switch, closed by airflow
                              leads={"in": "ORG/BRN", "out": "WHT/ORG"})
    LS4  = Sensor("LS4", "Rotate").pin(Return, TB2.N)  # NO 3-wire PNP prox; the PDF omits the 0V lead
    TS1  = TumblerTempSwitch("TS1", "CabinetLimit",  # high limits, closed when cool: .nc in rows
                             leads={"in": "VLT", "out": "VLT"})
    TS2  = TumblerTempSwitch("TS2", "Burner Loop Overheat", leads={"out": "Purple"})
    SV1  = GasValve("SV1")
    TH1  = TumblerThermocouple("TH1", type="J")
    GND  = Strip("GND", PE=Terminals(1)).spare(1)    # the ground of the machine. Nothing else on the drawing lands there

with HMIP:
    HMI1 = CM5_T4W("HMI1")
    AS1  = Horn("AS1")
    TB5  = Strip("TB5", PE=Terminals(["PE1", "PE2"]),   # two ground blocks, which the PDF leaves out
                 V24=Terminals([1]), N=Bank([2, 3]), T16=Terminals([4]))   # 24vdc, 0vdc (jumpered), 16

eth1 = Cable("eth1", "Cat6 patch", ends=(PLC1.ethernet, HMI1.ethernet))   # not drawn on the PDF

# ── Sheets (the table of contents is generated as sheet 1) ──────────────
with Sheet("AC Power"):
    with power(L1, L2, L3):                 feed(TB1[2, 4, 6])   # the incoming feeder

    with power(TB1.L1, TB1.L2, TB1.L3):
        with wire(C1, OL1("L4,L5,L6")):     load(MTR1)
        with wire(C2, OL2("L7,L8,L9")):     load(MTR2)

    with power(TB1[1, 3, 5]):
        with wire(CB1("L10,L11,L12")) as (L10, L11, L12):
            load(PWS1)
            with power(L10, L12):
                load(T1)

    with power(AC_24V_A, AC_24V_B):         feed((TB3.A, TB3.B))

with Sheet("DC & TB Blocks", show=[TB1, TB2, TB3]):
    with power(DC_24V, DC_0V):              feed((TB2.P, TB2.N))

with Sheet("PLC Inputs", show=[PLC1]):
    with power(TB2.P):
        with wire(cbl1[1], FU1("20")):                   # one fuse, two field switches
            with wire(LS1("1"), cbl1[3]):   sense(PLC1.x[1])
            with wire(LS2("2"), cbl1[4]):   sense(PLC1.x[2])
        with wire(R4.contact.no("3")):      sense(PLC1.x[3])    # airflow proven, via SailRelay
        with wire(LS4("4")):                sense(PLC1.x[4])
        with wire(C1.aux("5")):             sense(PLC1.x[5])    # RotateFB
        with wire(C2.aux("6")):             sense(PLC1.x[6])    # BlowerFB

with Sheet("PLC Outputs", show=[R5_8]):
    with power(TB2.P):
        with wire(PLC1.y[1]("9")):          load(R5)
        with wire(PLC1.y[2]("10")):         load(R6)
        with wire(PLC1.y[3]("11")):         load(R7)
        with wire(PLC1.y[4]("12")):         load(R8)

with Sheet("PLC - Therm Card"):
    with power(TH1("22,21")):               sense(AI2.tc[1])

with Sheet("Control"):
    with power(TB3.A, ret=TB3.B):
        with wire(R5("13"), OL1.trip.nc("17")):  load(C1)
        with wire(R6("14"), OL2.trip.nc("18")):  load(C2)
        with wire(R7("15")) as CALL_HEAT:        ...   # continues on Burner Loop

    with power(TB2.P):
        with wire(R8("16")) as HORN:             ...   # continues on HMI

with Sheet("HMI"):
    with power(TB2.P, ret=TB5[2]):
        with wire(cbl2[1], TB5.V24):        load(HMI1)
    with power(HORN, ret=TB5[3]):
        with wire(cbl2[3], TB5.T16):        load(AS1)
    with power(TB2.N), wire(cbl2[2]):       feed(TB5[2])
    with power(PE):
        with wire(cbl2[4], TB5.PE1):        feed(HMI1.earth)

with Sheet("Burner Loop"):
    with power(CALL_HEAT, ret=TB3.B):
        with wire(TB4[1], LS3("24"), TB4[2]):            # airflow proven
            load(R4.coil)                                # SailRelay, read back on x3
            with wire(MTR2.speed("25"), TB4[3], TS1.nc("26"), TB4[4], cbl1[5], TS2.nc):   # at speed, cabinet limit, overheat
                load(R3.call)                            # call for heat

    # One wire runs from R3 to the gas valve. Wire 7 on the PDF is a stand-in, not a real wire.
    # The return of SV1 joins the one of R3 on the machine, and one core goes to TB3.
    with power(R3.valve("8"), ret=R3["A2"]):             load(SV1)
    with power(TB3.B):                                   feed(cbl1[2])
    with power(PE), wire(cbl1[9]):                       feed(GND[1])   # the ground of the machine, only on sheet 9 of the PDF (README.md)

with Sheet("Cables", show=[cbl1, cbl2]):
    ...
