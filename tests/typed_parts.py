"""A user's module of part classes that fix or narrow options on the class line (decisions #223).

`test_sensors.py` runs `ty check` on this file, which must pass with no
comment that silences the checker. The part numbers are made up.
"""

from __future__ import annotations

from ferrule.hardware.generic import Breaker, Sensor, Transmitter


class PnpNoSensor(Sensor, switching="PNP", contacts="NO"):
    """A sensor that comes only as PNP with one NO output: a fixed Literal option."""

    part = "PNP-NO-1"


class SelectableSensor(Sensor, contacts=("NO", "NC")):
    """A sensor whose output the declaration picks: a narrowed Literal option."""

    part = "SEL-1"


class OnePole(Breaker, poles=1):
    """A breaker with one pole: a fixed PartOption."""

    part = "ONE-POLE-1"


class TwoOrThreePoles(Breaker, poles=(2, 3)):
    """A breaker with two or three poles: a narrowed PartOption."""

    part = "TWO-OR-THREE-1"


class VoltsTransmitter(Transmitter, signal="0..10vdc"):
    """A transmitter that puts out 0..10 VDC only: a fixed signal (decisions #225)."""

    part = "PT-V-1"


class SelectableTransmitter(Transmitter, signal=("4..20ma", "0..10vdc")):
    """A transmitter that you set to 4..20 mA or 0..10 VDC: a narrowed signal."""

    part = "PT-SEL-1"


def declare() -> list[object]:
    """Declare one device of each class, so that the checker reads the declarations too."""
    return [
        PnpNoSensor("PX1"),
        SelectableSensor("PX2", contacts="NC"),
        OnePole("CB1"),
        TwoOrThreePoles("CB2", poles=3),
        VoltsTransmitter("PT1"),
        SelectableTransmitter("PT2", signal="4..20ma"),
    ]
