#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""Replace the identifying text in a screenshot taken off a real kit, before it is published.

    python3 native/tools/mask_shots.py SHOT.png SHOT.json "OLD=NEW" ["OLD=NEW" ...]

A picture of the window actually working is worth more than a staged one, and a picture of a real kit carries
things that must not be published: the name of the network it is on, the station a receiver has identified
(which gives the town), a node's name. This swaps those strings for made-up ones *in the picture*, using the
window's own `dump` of what it drew - so each piece of text is replaced at its own position, in its own
colour and at its own size, rather than blurred or blacked out.

It cannot mask a map, a photograph or anything else that is not text: frame those so they show nothing of
where the kit is. Look at every picture afterwards. Nothing here can be relied on to find what you forgot to
ask it to replace.
"""
import json
import os
import re
import sys

from PIL import Image, ImageDraw, ImageFont

FONTS = "/usr/share/fonts/truetype/dejavu/"
MONO, SANS = FONTS + "DejaVuSansMono.ttf", FONTS + "DejaVuSans.ttf"
MONO_B, SANS_B = FONTS + "DejaVuSansMono-Bold.ttf", FONTS + "DejaVuSans-Bold.ttf"


def inkbox(im, box, ink):
    """Where the glyphs actually are inside the item's rectangle: the window right-aligns and centres text,
    and the dump records the rectangle rather than the alignment, so this finds the drawing."""
    want = tuple(int(ink[i:i + 2], 16) for i in (1, 3, 5))
    x0, y0, x1, y1 = box
    lo, hi = None, None
    for x in range(x0, min(x1, im.width)):
        for y in range(y0, min(y1, im.height)):
            r, g, b = im.getpixel((x, y))
            if abs(r - want[0]) + abs(g - want[1]) + abs(b - want[2]) < 90:
                lo = x if lo is None else lo
                hi = x
                break
    return (lo, hi) if lo is not None else (x0, x1)


def behind(im, box):
    """The colour the text sits on: the commonest pixel in a thin ring just outside it."""
    x0, y0, x1, y1 = box
    ring = []
    for x in range(max(0, x0 - 3), min(im.width, x1 + 3)):
        for y in (max(0, y0 - 2), min(im.height - 1, y1 + 1)):
            ring.append(im.getpixel((x, y)))
    for y in range(max(0, y0 - 2), min(im.height, y1 + 2)):
        for x in (max(0, x0 - 3), min(im.width - 1, x1 + 2)):
            ring.append(im.getpixel((x, y)))
    return max(set(ring), key=ring.count) if ring else (0, 0, 0)


def main(shot, dump, pairs):
    im = Image.open(shot).convert("RGB")
    doc = json.load(open(dump))
    draw = ImageDraw.Draw(im)
    done = 0
    for item in doc["items"]:
        text = item.get("text", "")
        if not text.strip():
            continue
        new = text
        for old, rep in pairs:
            if old in new:
                new = new.replace(old, rep)
        if new == text:
            continue
        box = (item["x"], item["y"], item["x"] + item["w"], item["y"] + item["h"])
        ink = item.get("ink") or "#daeef0"
        lo, hi = inkbox(im, box, ink)
        paint = (lo - 2, box[1], hi + 2, box[3])
        bg = behind(im, paint)
        draw.rectangle(paint, fill=bg)
        px = item.get("px") or 16
        # Mono where the glyphs are the window's chrome, sans for prose; bold where the drawn text was wider
        # than a regular face would be. The dump does not record the family, so this guesses the way the
        # window chooses: capitals and figures in the chrome are mono.
        mono = bool(re.fullmatch(r"[A-Z0-9 ·:\-—+./%°]+", text.strip()))
        font = ImageFont.truetype(MONO if mono else SANS, px)
        if font.getlength(text) < item["w"] * 0.8:
            bold = ImageFont.truetype(MONO_B if mono else SANS_B, px)
            if abs(bold.getlength(text) - item["w"]) < abs(font.getlength(text) - item["w"]):
                font = bold
        # The replacement has to fit where the old text was: the window laid the screen out around it, and a
        # longer name runs over the next thing along. Shrink a little if it must, and say so when it will not go.
        room = max(8, hi - lo + 2)
        while font.getlength(new) > room and font.size > 9:
            font = ImageFont.truetype(font.path, font.size - 1)
        if font.getlength(new) > room:
            print("  ! %r does not fit where %r was (%d px): pick a shorter one" % (new, text, room))
        left, right = lo - box[0], box[2] - hi
        anchor, at = "lm", lo
        if right < left - 4:                     # it was right-aligned in its row
            anchor, at = "rm", hi
        elif abs(right - left) < 5 and left > 6:
            anchor, at = "mm", (lo + hi) / 2
        draw.text((at, item["y"] + item["h"] / 2), new, font=font, fill=ink, anchor=anchor)
        done += 1
        print("  %-28s -> %s" % (text[:28], new[:40]))
    im.save(shot)
    print("%s: %d replaced" % (os.path.basename(shot), done))
    return 0 if done else 1


if __name__ == "__main__":
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    subs = []
    for arg in sys.argv[3:]:
        old, _, rep = arg.partition("=")
        subs.append((old, rep))
    sys.exit(main(sys.argv[1], sys.argv[2], subs))
