"""Experimental single-sided SPECIAL/DC + SPECIAL 17 schematic. Not a contact symbol."""

import argparse
import io
import json
import sys
import time
from copy import deepcopy
from pathlib import Path
from xml.etree import ElementTree as ET

from PIL import Image, ImageDraw, ImageFont


def pair(x, y):
    return f"{x:g}/{y:g}"


def variant(view, facts, i, title, font, letter):
    pins = facts["functions"][1:]
    span = max(32, len(pins) * 16)
    length = max(48, 8 * ((len(title) * 4 + 39) // 8))
    w, h = (length, span) if i < 2 else (max(span, length), 40)
    dt = -16 if i == 2 else 0
    view.attrib.update(
        ReferencePoint=f"0/{h}/0", SelectionArea=f"{dt - 4}/{h + 8}/{w + 4}/-4"
    )
    view.find("O14").set("A133", facts["partNumber"])
    view.find("O14/P11").set("P10000", facts["manufacturerCode"])
    view.find("O4").set("A48", str(int(time.time())))
    view.find("O4/P11").set("P11011", view.get("Description"))
    group = view.find("O4/O26")
    main, template, text = list(group)
    group.remove(template)
    group.remove(text)
    main.attrib.update(A190=pair(0, -h), A191=pair(w, 0))
    main.find("S40x1201").set("A762", pair(0, h))
    main.find("S89x5").attrib.update(A1651=pair(0, -h), A1652=pair(w, 0))
    main.find("P11").set("P20100_1", facts["partNumber"])
    main.find("S53x5").set("A501", pair(dt, 4))
    text.attrib.update(A501=pair(w / 2, h / 2), A511="??_??@" + title + ";")
    text.find("S54x505").set("A961", "3.5")
    scale = 10
    img = Image.new("RGB", ((w + 8 - dt) * scale, (h + 12) * scale), "white")
    draw = ImageDraw.Draw(img)

    def pt(x, y):
        return round((x + 4 - dt) * scale), round((h + 8 - y) * scale)

    def label(x, y, s, size, anchor="mm"):
        face = (
            ImageFont.truetype(font, int(size * scale))
            if font
            else ImageFont.load_default(size=int(size * scale))
        )
        draw.text(pt(x, y), s, fill="black", anchor=anchor, font=face)

    draw.rectangle([pt(0, h), pt(w, 0)], outline="black", width=2)
    label(dt, h + 4, "-" + letter + "1", 3.5, "lm")
    label(w / 2, h / 2, title, 3.5)
    for j, row in enumerate(pins):
        # Centre the row on a 4 mm grid. Order runs top to bottom or left to right.
        free = (h if i < 2 else w) - 16 * (len(pins) - 1)
        s = free // 2 + 16 * j
        x, y = ((w - 4, h - s), (4, h - s), (s, h - 4), (s, 4))[i]
        vx, vy = ((1, 0), (-1, 0), (0, 1), (0, -1))[i]
        ox, oy = -5 * vx, -5 * vy
        ref = f"17/{101 + j}"
        pin = deepcopy(template)
        number = row["connectionDesignation"]
        plug = row.get("terminalNr", "")
        pin.attrib.update(
            A1=ref,
            A185=number,
            A186=row.get("connectiondescription", ""),
            A194=plug,
            A1263="3102"[i],
        )
        if plug:
            pin.find("P11").set("P20406", plug)
        pin.find("S40x1201").set("A762", pair(x, y))
        pin.find("S53x5").attrib.update(R7=ref, A501=pair(ox, oy))
        group.append(pin)
        draw.line([pt(x, y), pt(x + vx * 4, y + vy * 4)], fill="black", width=2)
        draw.ellipse(
            [pt(x - 1, y + 1), pt(x + 1, y - 1)], outline="black", fill="white", width=2
        )
        label(x + ox, y + oy, number, 2.5)
    group.append(text)
    for node in [*group.iter("P144"), *group.iter("P150")]:
        node.set("P20013", letter)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    data = buf.getvalue()
    return "#,1,1{1,2,16,1,1," + str(len(data)) + "," + ",".join(map(str, data)) + "}"


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("facts", type=Path)
    cli.add_argument("out", type=Path)
    cli.add_argument("--title", help="Short display name, defaults to part number")
    cli.add_argument("--font", help="Path to TTF with required glyphs")
    cli.add_argument("--letter", default="A")
    a = cli.parse_args()
    facts = json.loads(a.facts.read_text(encoding="utf-8"))
    rows = facts["functions"]
    if (
        facts.get("deviceClass") != "other"
        or facts.get("tbus")
        or facts.get("variants") != "ABCD"
        or not 2 <= len(rows) <= 65
        or rows[0]["definition"] != "1303.1.1"
        or any(
            r["definition"] != "1302.1.1" or r.get("plcbusinterface") for r in rows[1:]
        )
    ):
        cli.error(
            "Only simple one-sided other/ABCD black boxes. Use a dedicated schematic for contacts, sensors or buses."
        )
    title = a.title or facts["partNumber"]
    labels = [r["connectionDesignation"] for r in rows[1:]]
    if (
        len(title) > 32
        or len(a.letter) != 1
        or any(not 1 <= len(s) <= 3 for s in labels)
        or any(
            not s.isprintable() or ";" in s or (not s.isascii() and not a.font)
            for s in [title, a.letter, *labels]
        )
    ):
        cli.error("Use short labels, --title and --font for non-ASCII text")
    if a.out.suffix.lower() != ".ema":
        cli.error("Expected a new .ema")
    root = ET.parse(Path(__file__).with_name("box.xml")).getroot()
    root.attrib.update(
        Name=a.out.stem, Description="ru_RU@" + facts["partNumber"] + ";"
    )
    template = root.find("MacroVariant")
    root.remove(template)
    directory = ET.SubElement(root, "EplPxfDir")
    views = []
    for i in range(4):
        attrs = {"MacroFuncType": "1", "VariantId": str(i)}
        ET.SubElement(directory, "EplPxfDirEntry", attrs)
        view = deepcopy(template)
        view.attrib.update(**attrs, Description=root.get("Description"))
        ET.SubElement(root, "VariantPreview", attrs, Index=str(i)).text = variant(
            view, facts, i, title, a.font, a.letter
        )
        views.append(view)
    root.extend(views)
    ET.indent(root)
    with a.out.open("xb") as out:
        ET.ElementTree(root).write(out, encoding="utf-8", xml_declaration=True)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError) as exc:
        sys.exit("Schematic: " + str(exc))
