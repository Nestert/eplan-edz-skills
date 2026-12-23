"""Write EPLAN 2023 PartsManagement XML and a separate acceptance record."""

import xml.etree.ElementTree as ET

from validation import CLASSES, DEF, INTEGERS, NUMERIC, check_points, num, require

OPTIONS = {
    "deviceClass",
    "mounting",
    "functions",
    "points",
    "accessories",
    "drilling",
    "variants",
    "plcReason",
    "tbus",
    "drawing",
    "patternName",
    "sourceNotes",
}
MOUNT = {k: "SPACING_" + k.upper() for k in ("left", "right", "above", "below", "front", "rear")}
MOUNT.update(
    snapHeight="SNAPHEIGHT",
    installationDepth="INSTALLATION_DEPTH",
    mountingSite="MOUNTINGSITE",
    offsetX="REF_TERMINAL_OFFSET_X",
    offsetY="REF_TERMINAL_OFFSET_Y",
)
POINT = (
    INTEGERS
    | NUMERIC
    | {
        "name",
        "devicetag",
        "plcbusinterface",
        "terminalsize",
        "mincrosssectionawg",
        "maxcrosssectionawg",
        "screwdrives",
    }
) - {"pos"}


def string(value):
    require(isinstance(value, str) and value.strip(), "TEXT", value)
    return value


def measure(value, key, positive=False):
    n = num(value, key, 0)
    require(not positive or n > 0, "RANGE", key)
    return str(value)


def template(variant, data, pos):
    row = dict(data)
    definition = string(row.pop("definition")).split(".")
    require(
        len(definition) == 3 and all(x.isdigit() and int(x) > 0 for x in definition), "FUNCTION", definition
    )
    require(not (set(row) & (set(DEF) | {"pos"})), "FUNCTION", "дублирование определения")
    attrs = dict(zip(DEF, definition), pos=str(pos))
    for k, v in row.items():
        require(k.isascii() and k.isidentifier(), "FUNCTION", k)
        attrs[k] = string(v)
    ET.SubElement(variant, "functiontemplate", attrs)


def pattern(doc, part, rows, name):
    node = ET.SubElement(doc, "terminal", P_PART_TERMINAL_NAME=string(name))
    part.set("P_ARTICLE_REF_TERMINAL_NAME", name)
    sources = []
    for i, item in enumerate(rows, 1):
        row = dict(item)
        attrs = {"pos": str(i)}
        for key, suffix in [("xyz", "pos"), ("vector", "dir")]:
            values = row.pop(key)
            require(isinstance(values, list) and len(values) == 3, "POSITION", key)
            for axis, n in zip("xyz", values):
                num(n, key)
                attrs[axis + suffix] = str(n)
        source = row.pop("source", None)
        estimated = row.pop("estimated", None)
        require(estimated is None or type(estimated) is bool, "POINT", "estimated")
        sources.append({"pos": i, "source": source, "estimated": estimated})
        require(not (set(row) - POINT), "POINT", set(row) - POINT)
        for k, v in row.items():
            if k in INTEGERS:
                attrs[k] = str(int(num(v, k, 0, True)))
            elif k in NUMERIC:
                attrs[k] = measure(v, k)
            else:
                attrs[k] = string(v)
        ET.SubElement(node, "terminalPosition", attrs)
    return node, sources


def construction(doc, part, rows):
    name = part.get("P_ARTICLE_PARTNR") + ".DRILL"
    require(not part.get("P_ARTICLE_REF_CONSTRUCTION_NAME"), "DRILL", "дублирование шаблона")
    part.set("P_ARTICLE_REF_CONSTRUCTION_NAME", name)
    node = ET.SubElement(doc, "construction", P_PART_CONSTRUCTION_NAME=name)
    for i, row in enumerate(rows, 1):
        kind = row["kind"]
        require(kind in ("hole", "rectangle"), "DRILL", kind)
        fields = ["diameter"] if kind == "hole" else ["height", "width"]
        require(not (row.keys() - set(fields) - {"kind", "x", "y", "angle"}), "DRILL", row)
        attrs = {"pos": str(i), "type": "1" if kind == "hole" else "3"}
        for k, v in [("xpos", row["x"]), ("ypos", row["y"]), ("angle", row.get("angle", 0))]:
            num(v, k)
            attrs[k] = str(v)
        for j, k in enumerate(fields, 1):
            attrs["dimension" + str(j)] = measure(row[k], k, True)
        ET.SubElement(node, "drillingPosition", attrs)


def engineering(data, part, variant, document):
    kind = data.get("deviceClass", "other")
    require(kind in CLASSES, "CLASS", kind)
    for k in ("functions", "points", "drilling", "accessories"):
        require(
            isinstance(data.get(k, []), list) and all(isinstance(r, dict) for r in data.get(k, [])),
            "LIST",
            k,
        )
    spec = {
        k: data[k]
        for k in (
            "partNumber",
            "deviceClass",
            "plcReason",
            "variants",
            "tbus",
            "drawing",
            "mounting",
            "accessories",
            "drilling",
            "sourceNotes",
        )
        if k in data
    }
    if "plcReason" in spec:
        string(spec["plcReason"])
    if "tbus" in spec:
        require(type(spec["tbus"]) is bool, "TBUS", "ожидается true или false")
    if kind == "sensor":
        spec.setdefault("variants", "ABCD")
    if "variants" in spec:
        require(spec["variants"] in ("A", "ABCD"), "VARIANTS", spec["variants"])
    outputs = {}
    for k, v in data.get("mounting", {}).items():
        require(k in MOUNT, "MOUNT", k)
        attr = "P_ARTICLE_" + MOUNT[k]
        require(attr not in part.attrib, "MOUNT", attr)
        num(v, k, None if k in ("offsetX", "offsetY") else 0, k == "mountingSite")
        part.set(attr, str(v))
    for i, row in enumerate(data.get("functions", []), 1):
        template(variant, row, i)
    if "points" in data:
        spec["pointCount"] = len(data["points"])
        if data["points"]:
            require(kind != "mechanical", "IDENTITY", "механическое изделие")
            name = data.get("patternName", data["partNumber"] + ".CPP")
            require(part.get("P_ARTICLE_REF_TERMINAL_NAME", name) == name, "IDENTITY", "имя шаблона")
            spec["patternName"] = name
            doc = outputs["pattern.connectionpoints.xml"] = document()
            node, spec["coordinateSources"] = pattern(doc, part, data["points"], name)
            dims = [float(part.get("P_ARTICLE_" + k)) for k in ("WIDTH", "HEIGHT", "DEPTH")]
            check_points(part, node, variant.findall("functiontemplate"), dims)
    if data.get("drilling"):
        doc = outputs["construction.xml"] = document()
        construction(doc, part, data["drilling"])
    for i, acc in enumerate(data.get("accessories", []), 1):
        require(
            not (
                acc.keys() - {"partNumber", "variant", "quantity", "required", "placement", "compatibility"}
            ),
            "ACCESSORY",
            acc,
        )
        key = string(acc["partNumber"])
        require(key != data["partNumber"] and type(acc["required"]) is bool, "ACCESSORY", key)
        num(acc["quantity"], "quantity", 1, True)
        attrs = {
            "partnr": key,
            "variant": string(acc["variant"]),
            "pos": str(i),
            "necessary": str(int(acc["required"])),
            "parttype": "1",
            "parentvariant": variant.get("P_ARTICLE_VARIANT"),
        }
        if "placement" in acc:
            attrs["placement"] = string(acc["placement"])
        ET.SubElement(part, "accessoryposition", attrs)
    spec["nativeExport"] = bool(
        data.get("accessories") or data.get("drilling") or part.get("P_ARTICLE_PARTTYPE") in ("4", "5")
    )
    spec["review"] = CLASSES[kind]
    if data.get("functions"):
        spec["functionRows"] = [e.attrib for e in variant.findall("functiontemplate")]
    if data.get("points"):
        spec["pointRows"] = [e.attrib for e in outputs["pattern.connectionpoints.xml"].find("terminal")]
    spec["articleFields"] = {
        k: v
        for k, v in part.attrib.items()
        if k.startswith("P_ARTICLE_")
        and k[10:] in (set(MOUNT.values()) | {"WIDTH", "HEIGHT", "DEPTH", "MANUFACTURER", "ORDERNR", "DESCR1", "NOTE"})
    }
    return outputs, spec
