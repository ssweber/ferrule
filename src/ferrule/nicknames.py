"""Read the nickname file of a CLICK program, and join it to the I/O channels of a build.

The PLC program owns the name of each I/O point. CLICK
Programming Software imports and exports these names as a nickname file,
and pyrung reads and writes the same file (`TagMap.from_nickname_file`,
`TagMap.to_nickname_file`). Its header is

    Address,Data Type,Nickname,Initial Value,Retentive,Address Comment

and each row names one address, such as

    X001,BIT,"DoorClosed",0,No,"Door switch"

`read_nicknames()` reads the columns Address and Nickname, and no other.
A row whose Nickname is blank names nothing. CLICK writes the file in
cp1252. The reader also accepts UTF-8, with or without a byte order mark.

`build(project, nicknames=...)` reads the file and calls
`join_nicknames()`. That joins each nickname to the channel whose type
states the same address with `address=`, keeps the nickname of each
channel in `BuiltProject.channel_names`, and returns the findings. The I/O
list prints each channel's nickname (`ferrule.iolist`).

A part keeps its address as its type writes it. This module reads both
sides as CLICK addresses (`read_click_address()`), so `X1` and `X001` join.
An address that is not in CLICK's form joins nothing.

Only the channels whose module type states an address are joined. Today
that is the CPU of a CLICK, whose points are X001 and so on. An expansion
module's address depends on its slot, and the drawing does not state the
slot yet. The CLICK project assigns each analog
channel a DF register, which the drawing does not state either. A
nickname on an address that no channel states is not checked.
"""

from __future__ import annotations

import codecs
import csv
import io
import re
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple

from ferrule.built import BuiltProject
from ferrule.ends import Ends
from ferrule.findings import Finding, Frame, Where, finding, site
from ferrule.iolist import Channel, channels, uses
from ferrule.project import name_order

# The header that CLICK and pyrung write.
_CLICK_HEADER = (
    "Address",
    "Data Type",
    "Nickname",
    "Initial Value",
    "Retentive",
    "Address Comment",
)
# The columns that the reader needs.
_NEEDED = ("Address", "Nickname")

_FORM = re.compile(r"([A-Za-z]+)([0-9]+)([uU]?)")

# CLICK exports a Text initial value without quotes, even when the value is a comma, a double
# quote or a line break, so such a row does not parse as CSV. A Text value is one character,
# between the quoted Nickname cell and the Retentive cell (Yes or No). This pattern finds that
# row by that position, at the start of a row. pyclickplc's nickname reader puts the quotes back
# in the same way, and so does this reader, only under CLICK's header.
_RAW_TEXT_ROW = re.compile(
    r'(?P<head>[^,\r\n]+,(?:TEXT|TXT),"(?:[^"\r\n]|"")*",)'
    r'(?P<char>[,"\r\n])'
    r'(?P<tail>,(?:Yes|No),"(?:[^"]|"")*")(?=\r?\n|\Z)',
    re.IGNORECASE,
)
# One CSV row: cells up to a line end that is not inside quotes. The quantifiers are possessive,
# so a row with an unclosed quote fails in a time that does not grow with each "" after it.
_CSV_ROW = re.compile(r'(?:"(?:[^"]|"")*+"|[^"\n])*+(?:\n|\Z)')


class ClickAddress(NamedTuple):
    """A CLICK address: the bank in upper case, the number, and "u" for the upper byte of XD0 or YD0."""

    bank: str
    number: int
    upper: str = ""

    def __str__(self) -> str:
        # CLICK writes the number of an X or Y address with three digits.
        digits = f"{self.number:03d}" if self.bank in ("X", "Y") else str(self.number)
        return f"{self.bank}{digits}{self.upper}"


def read_click_address(text: str) -> ClickAddress | None:
    """Return the CLICK address that *text* writes, or None when *text* is not in the form of one.

    The form is the letters of a memory bank and a number, such as `X001`,
    `DS12` or `DF3`, and `XD0u` or `YD0u` for the upper byte of a word.
    Spaces around the address are ignored, and the case of the letters
    does not count. The reader checks the form only. It does not check
    that the bank exists or that the number is in its range.
    """
    match = _FORM.fullmatch(text.strip())
    if match is None:
        return None
    bank, number, upper = match[1].upper(), int(match[2]), match[3].lower()
    if upper and (bank not in ("XD", "YD") or number != 0):
        return None
    return ClickAddress(bank, number, upper)


@dataclass(frozen=True)
class Nickname:
    """One row of the nickname file that names an address: the address, the nickname and its place.

    `written` is the Address cell as the file writes it, such as `X1`.
    """

    address: ClickAddress
    name: str
    written: str
    line: int


@dataclass
class Nicknames:
    """What `read_nicknames()` read from one file.

    `rows` holds each address that a row names, with the first row that
    names it. It is None when the reader could not read the file at all.
    Then the build checks no channel against it. `text` is the text of the
    file, for the source line of each finding. `findings` lists each
    mistake in the file.
    """

    file: str
    text: str | None = None
    rows: dict[ClickAddress, Nickname] | None = None
    findings: list[Finding] = field(default_factory=list)

    @property
    def names(self) -> dict[str, str]:
        """The nickname of each address that the file names, with the address as CLICK writes it."""
        return {str(a): row.name for a, row in (self.rows or {}).items()}


@dataclass
class Joined:
    """What `join_nicknames()` found: the nickname of each channel, and the findings.

    `channel_names` keeps the device tag and part name separate. `names`
    also gives the nickname by the spelling of a row, such as "PLC1.x[1]",
    when only one channel has that spelling.
    """

    names: dict[str, str] = field(default_factory=dict)
    channel_names: dict[str, dict[str, str]] = field(default_factory=dict)
    findings: list[Finding] = field(default_factory=list)


def read_nicknames(path: str | Path) -> Nicknames:
    """Return the nicknames in the CLICK nickname file at *path*.

    A file that the reader can't open or decode, or that has no Address or
    Nickname column, gives a `nickname-file` warning and no rows. A row
    whose Address is not an address, or that names an address a second
    time, gives the warning too, and the reader skips the row.
    """
    read = Nicknames(str(path))
    try:
        data = Path(path).read_bytes()
    except OSError as err:
        read.findings.append(
            _warning(
                site(Where(read.file, 0), f"can't read the nickname file: {err.strerror or err}"),
                "check the path of the nickname file",
            )
        )
        return read
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        read.findings.append(
            _warning(
                site(Where(read.file, 1), "the nickname file is UTF-16 text"),
                "save it as cp1252 or UTF-8",
            )
        )
        return read
    read.text = _decoded(read, data)
    end = read.text.find("\n")
    head, body = (read.text, "") if end < 0 else (read.text[: end + 1], read.text[end + 1 :])
    header = next(csv.reader([head.rstrip("\r\n")]), [])
    if tuple(header) == _CLICK_HEADER:
        body = _quoted(body)
    # Strict, so that a stray quote is a finding and does not swallow the rows after it.
    reader = csv.reader(io.StringIO(head + body, newline=""), strict=True)
    try:
        next(reader, [])
        missing = [name for name in _NEEDED if name not in header]
        if missing:
            read.findings.append(
                _warning(
                    site(Where(read.file, 1), f"the header has no {' or '.join(missing)} column"),
                    "export the nickname file from CLICK or pyrung again. Its first line is "
                    + ",".join(_CLICK_HEADER),
                )
            )
            return read
        read.rows = {}
        at_address, at_name = header.index("Address"), header.index("Nickname")
        line = reader.line_num + 1
        for cells in reader:
            _read_row(read, read.rows, cells, line, at_address, at_name)
            line = reader.line_num + 1
    except csv.Error as err:
        read.findings.append(
            _warning(
                site(Where(read.file, reader.line_num), f"not CSV: {err}"),
                "correct the line. The build reads no row after it",
            )
        )
    return read


def _read_row(
    read: Nicknames,
    rows: dict[ClickAddress, Nickname],
    cells: list[str],
    line: int,
    at_address: int,
    at_name: int,
) -> None:
    """Add the nickname that *cells*, the row at *line*, gives to *rows*, or report the row."""
    if not any(cell.strip() for cell in cells):
        return
    written = cells[at_address] if at_address < len(cells) else ""
    name = cells[at_name].strip() if at_name < len(cells) else ""
    address = read_click_address(written)
    if address is None:
        read.findings.append(
            _warning(
                site(Where(read.file, line), f"{written.strip()!r} is not an address", written),
                "write the address as CLICK does, such as X001 or DS12",
            )
        )
        return
    if not name:
        return
    first = rows.get(address)
    if first is not None:
        read.findings.append(
            _warning(
                site(
                    Where(read.file, line),
                    f"{address} is named again here, after line {first.line}",
                    written,
                ),
                f"keep one row for {address}. The build reads the first one, {first.name}",
            )
        )
        return
    rows[address] = Nickname(address, name, written, line)


def _decoded(read: Nicknames, data: bytes) -> str:
    """Return the text of *data*: UTF-8 when it decodes as UTF-8, and cp1252 otherwise.

    A file that starts with the UTF-8 byte order mark but is not UTF-8
    adds a warning to *read*.
    """
    marked = data.startswith(codecs.BOM_UTF8)
    if marked:
        data = data[len(codecs.BOM_UTF8) :]
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        pass
    if marked:
        read.findings.append(
            _warning(
                site(Where(read.file, 1), "the file starts with a UTF-8 mark, but is not UTF-8"),
                "save it as cp1252 or UTF-8. The build read it as cp1252",
            )
        )
    # cp1252 has no character for 0x81, 0x8D, 0x8F, 0x90 and 0x9D. Windows reads each as the
    # control character with the same code, and so does this.
    return "".join(
        chr(b) if b in (0x81, 0x8D, 0x8F, 0x90, 0x9D) else bytes([b]).decode("cp1252") for b in data
    )


def _quoted(text: str) -> str:
    """Return *text* with quotes around each Text initial value that CLICK left without them."""
    pieces = []
    pos = 0
    while pos < len(text):
        if match := _RAW_TEXT_ROW.match(text, pos):
            char = match["char"].replace('"', '""')
            pieces.append(f'{match["head"]}"{char}"{match["tail"]}')
            end = match.end()
        elif (row := _CSV_ROW.match(text, pos)) and row.end() > pos:
            end = row.end()
            pieces.append(text[pos:end])
        else:
            # A row with an unclosed quote. The csv module reports it.
            newline = text.find("\n", pos)
            end = len(text) if newline < 0 else newline + 1
            pieces.append(text[pos:end])
        pos = end
    return "".join(pieces)


def join_nicknames(built: BuiltProject, read: Nicknames, declared: Mapping[str, Where]) -> Joined:
    """Join the nicknames in *read* to the I/O channels of *built*, and compare them.

    A channel takes the nickname of the address that its type states with
    `address=`. *declared* maps each device's tag to the line that declares
    it. A wire reaches a channel when it ends on the channel's pin, or on
    the terminal that a ZIPLink cable ties to the pin (`Ends.at()`). The
    findings are those of the file, and these warnings:

    - `address-twice`: two channels or more state one address. The build
      joins that address to none of them, and checks none of them.
    - `io-unnamed`: a channel that a wire reaches, whose address has no
      nickname. It points at the first place in the drawing file that
      names the channel, or else at the first wire on it.
    - `nickname-unwired`: a nickname on the address of a channel that no
      wire reaches. A nickname on an address that no channel states is not
      checked, because the drawing does not state the address of every
      module.
    """
    joined = Joined(findings=list(read.findings))
    if read.rows is None:
        return joined
    ends = Ends(built)
    places = uses(built)
    stating: dict[ClickAddress, list[Channel]] = {}
    # IO-1 and IO_1 have the same Python spelling. Count every channel, also one with no
    # nickname. Otherwise `names["IO_1.ch"]` would give the nickname of one channel when the
    # text could mean either.
    all_channels = channels(built)
    spellings = Counter(channel.text for channel in all_channels)
    for channel in all_channels:
        address = read_click_address(channel.part.address or "")
        if address is not None:
            stating.setdefault(address, []).append(channel)
    twice: dict[tuple[str, ...], list[ClickAddress]] = {}
    for address, those in sorted(stating.items()):
        if len(those) > 1:
            tags = tuple(sorted({c.device.tag for c in those}, key=name_order))
            twice.setdefault(tags, []).append(address)
            continue
        [channel] = those
        row = read.rows.get(address)
        on = sorted(
            (w for pin in channel.ids for _, w in ends.asked(pin)), key=lambda w: (w.file, w.line)
        )
        if row is not None:
            joined.channel_names.setdefault(channel.device.tag, {})[channel.part.name] = row.name
            if spellings[channel.text] == 1:
                joined.names[channel.text] = row.name
            if not on:
                joined.findings.append(_unwired(read, row, channel))
        elif on:
            first = next(iter(places.get((channel.device.tag, channel.part.name), [])), None)
            label = f"{channel.text} is at {address}, which has no nickname"
            if first is not None:
                at = site(Where(first.file, first.line), label, first.written or "")
            else:
                at = site(Where(on[0].file, on[0].line), label)
            hint = f"name {address} in the PLC program, and export the nickname file again"
            joined.findings.append(_warning(at, hint, code="io-unnamed"))
    for tags, addresses in twice.items():
        joined.findings.append(_twice(tags, addresses, stating, declared))
    return joined


def _unwired(read: Nicknames, row: Nickname, channel: Channel) -> Finding:
    """Return the warning that *row* names the address of *channel*, which no wire reaches."""
    label = f"{row.name} names {row.address}, but no row wires {channel.text}, the channel there"
    hint = f"wire {channel.text}, or remove the nickname of {row.address}"
    at = site(Where(read.file, row.line), label, row.written)
    return _warning(at, hint, code="nickname-unwired")


def _twice(
    tags: tuple[str, ...],
    addresses: list[ClickAddress],
    stating: Mapping[ClickAddress, list[Channel]],
    declared: Mapping[str, Where],
) -> Finding:
    """Return the warning that the devices *tags* state each of *addresses* on two channels or more."""
    shown = ", ".join(str(a) for a in addresses)
    if len(tags) == 1:
        problem = f"{tags[0]} states {shown} on more than one channel."
        hint = f"state each address on one channel of {tags[0]}. The build names none of them"
    else:
        problem = f"{' and '.join(tags)} state the same addresses: {shown}."
        hint = (
            "a nickname file names the points of one program, and the build can't tell yet "
            "which CPU it belongs to. So it names none of these channels"
        )
    frames = []
    for tag in tags:
        parts = [c.part.name for a in addresses for c in stating[a] if c.device.tag == tag]
        shown_parts = ", ".join(parts) if len(parts) <= 3 else f"{len(parts)} channels"
        frames.append(site(declared[tag], f"{shown_parts} of {tag}", f'"{tag}"'))
    return finding("address-twice", *frames, problem=problem, hint=hint, level="warning")


def _warning(at: Frame, hint: str, *, code: str = "nickname-file") -> Finding:
    """Return a warning with *code* at the frame *at*, with *hint*."""
    return finding(code, at, hint=hint, level="warning")
