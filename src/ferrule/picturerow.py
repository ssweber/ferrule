"""Place the pictures of a sheet in one row on their page."""

from __future__ import annotations

from collections.abc import Sequence

from ferrule.scene import Box


def in_row(largest: Sequence[tuple[float, float]], room: Box, gap: float) -> list[Box]:
    """Return the place of each picture, from left to right, in the middle of *room*.

    *largest* holds the largest width and height of each picture, and *gap*
    is the space between two of them. All get one height, as high as *room*
    allows. A picture whose largest height is less than that keeps its
    largest size and stands in the middle of the row, and the others then
    share the width that it leaves. Each picture keeps its shape.
    """
    if not largest:
        return []
    # So many pictures that the gaps alone would fill the page get narrower gaps.
    gap = min(gap, room.w / (2 * len(largest)))
    width = room.w - gap * (len(largest) - 1)
    shared = [(w / h, h) for w, h in largest]
    tall = 0.0
    while shared:
        tall = min(room.h, width / sum(shape for shape, _ in shared))
        small = [(shape, most) for shape, most in shared if most < tall]
        if not small:
            break
        # The row can only get higher without them, so each of them stays small.
        width -= sum(shape * most for shape, most in small)
        shared = [each for each in shared if each not in small]
    sizes = [(w / h * min(h, tall), min(h, tall)) for w, h in largest]
    x = room.x + (room.w - sum(w for w, _ in sizes) - gap * (len(sizes) - 1)) / 2
    boxes: list[Box] = []
    for w, h in sizes:
        boxes.append(Box(x, room.y + (room.h - h) / 2, w, h))
        x += w + gap
    return boxes
