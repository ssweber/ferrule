"""Place the pictures of a sheet in one row on their page."""

from __future__ import annotations

from collections.abc import Sequence

from ferrule.scene import Box


def in_row(largest: Sequence[tuple[float, float, float]], room: Box, gap: float) -> list[Box]:
    """Return the place of each picture, from left to right, in the middle of *room*.

    *largest* holds the largest width and height of each picture, and the
    height of the row at which the picture has that size. In a lower row, the
    picture is smaller in proportion. *gap* is the space between two pictures.
    The row is as high as *room* allows. A picture that has its largest size
    in a lower row keeps that size and stands in the middle of the row, and
    the others then share the width that it leaves. Each picture keeps its
    shape.

    So pictures whose third number is their own height all get one height, and
    pictures with the same third number all get one scale.
    """
    if not largest:
        return []
    # So many pictures that the gaps alone would fill the page get narrower gaps.
    gap = min(gap, room.w / (2 * len(largest)))
    width = room.w - gap * (len(largest) - 1)
    shared = [(w / full, full) for w, _, full in largest]
    tall = 0.0
    while shared:
        tall = min(room.h, width / sum(shape for shape, _ in shared))
        small = [(shape, most) for shape, most in shared if most < tall]
        if not small:
            break
        # The row can only get higher without them, so each of them stays small.
        width -= sum(shape * most for shape, most in small)
        shared = [each for each in shared if each not in small]
    scales = [min(full, tall) / full for _, _, full in largest]
    sizes = [(w * by, h * by) for (w, h, _), by in zip(largest, scales, strict=True)]
    x = room.x + (room.w - sum(w for w, _ in sizes) - gap * (len(sizes) - 1)) / 2
    boxes: list[Box] = []
    for w, h in sizes:
        boxes.append(Box(x, room.y + (room.h - h) / 2, w, h))
        x += w + gap
    return boxes
