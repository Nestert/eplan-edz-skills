"""Offline checks for one article and the project's multiline PXF profile."""

import math
import xml.etree.ElementTree as ET
from collections import Counter

from geometry import geometry

CLASSES = {
    "breaker": "Полюса, контакты, характеристика расцепления",
    "relay": "Катушка, НО, НЗ, переключающие контакты",
    "supply": "Входы, выходы, PE и сигнальные контакты",
    "converter": "Входы, выходы, питание и сквозные шины",
    "switch": "Порты, шины, питание и аварийные контакты",
    "hmi": "Интерфейсы, питание, FG, вырез и посадка на двери",
    "plc": "Каналы, типы сигналов, адреса и шины",
    "terminal": "Уровни, стороны, индексы и перемычки",
    "sensor": "Тип выхода, питание, назначение и ориентации",
    "mechanical": "Монтаж, вырезы и принадлежности",
    "other": "Назначение устройства, функции и подключения",
}
NUMERIC = {
    "mincrosssection",
    "maxcrosssection",
    "mintorque",
    "maxtorque",
    "strippinglength",
    "additionallength",
}
INTEGERS = {
    "pos",
    "maxwirecount",
    "level",
    "targetinfo",
    "direction",
    "typeofterminal",
    "twinsleeve",
    "type",
}
WIRE = ("typeofterminal", "mincrosssection", "maxcrosssection", "maxwirecount", "strippinglength")
DEF = ("functiondefcategory", "functiondefgroup", "functiondefid")

AXES = "xyz"


def require(ok, code, detail):
    if not ok:
        raise ValueError(f"{code}: {detail}")


def num(value, label, minimum=None, integer=False):
    try:
        x = float(value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f"NUMBER: {label}={value!r}") from None
    require(math.isfinite(x) and not isinstance(value, bool), "NUMBER", label)
    require(not integer or x.is_integer(), "NUMBER", label)
    require(minimum is None or x >= minimum, "RANGE", label)
    return x


def xy(value):
    fields = (value or "").split("/")
    require(len(fields) == 2, "POSITION", value)
    return tuple(num(n, value) for n in fields)


def grid(*coords):
    require(all(abs(x - round(x / 4) * 4) < 1e-6 for x in coords), "GRID", coords)


def unique(rows, label):
    keys = [int(num(x.get("pos"), label + ".pos", 1, True)) for x in rows]
    require(len(set(keys)) == len(keys), "DUPLICATE", label + ".pos")


def normalize(data):
    """Set displayed properties only. Never rewrite the user's source or plain O30 labels."""
    root = ET.fromstring(data)
    changed = False
    for prop in root.iter("S53x5"):
        styles = prop.findall("S54x505")
        require(styles, "LAYER", "нет формата свойства " + prop.get("A771", "?"))
        for style in styles:
            if style.get("A961") != "L":
                style.set("A961", "L")
                changed = True
    return ET.tostring(root, encoding="utf-8", xml_declaration=True) if changed else data


def check_points(part, terminal, templates, dims):
    points = [] if terminal is None else terminal.findall("terminalPosition")
    if terminal is not None:
        require(points, "EMPTY_POINTS", "пустой шаблон")
    unique(points, "terminalPosition")
    offset = [num(part.get("P_ARTICLE_REF_TERMINAL_OFFSET_" + k, "0"), k) for k in "XY"] + [0]
    seen, actual, missing, rays = set(), [], {}, []
    for point in points:
        name = point.get("name", "").strip()
        require(name, "IDENTITY", "нет обозначения вывода")
        for field in (NUMERIC | INTEGERS) & point.attrib.keys():
            num(point.get(field), name + "." + field, 0, field in INTEGERS)
        require(point.get("twinsleeve", "0") in ("0", "1", "true", "false"), "RANGE", name + ".twinsleeve")
        for k in ("crosssection", "torque"):
            lo, hi = (point.get(s + k) for s in ("min", "max"))
            if lo is not None and hi is not None:
                require(float(lo) <= float(hi), "RANGE", name + "." + k)
        xyz = tuple(
            num(point.get(a + "pos"), name + "." + a + "pos") + delta for a, delta in zip(AXES, offset)
        )
        vec = tuple(num(point.get(a + "dir"), name + "." + a + "dir") for a in AXES)
        require(any(vec), "VECTOR", name)
        require(all(-1e-6 <= p <= d + 1e-6 for p, d in zip(xyz, dims)), "BOUNDS", (name, xyz, dims))
        base = (point.get("devicetag", "").strip(), name, point.get("plcbusinterface", "").strip())
        key = base + tuple(int(float(point.get(k, "0"))) for k in ("level", "targetinfo"))
        require(key not in seen, "DUPLICATE", key)
        seen.add(key)
        actual.append(base)
        rays.append((key, xyz, vec))
        unknown = [k for k in WIRE if not float(point.get(k, "0"))]
        if unknown:
            missing[str(key)] = unknown
    expected = []
    for f in templates:
        for name in f.get("connectionDesignation", "").splitlines():
            if name.strip():
                expected.append(
                    (f.get("terminalNr", "").strip(), name.strip(), f.get("plcbusinterface", "").strip())
                )
    require(
        Counter(expected) == Counter(actual),
        "IDENTITY",
        f"шаблоны функций и 3D расходятся: {expected} / {actual}",
    )
    return rays, missing


def display(sch):
    count = 0
    for prop in sch.iter("S53x5"):
        styles = prop.findall("S54x505")
        require(
            prop.get("A411") and styles and all(s.get("A961") == "L" for s in styles),
            "LAYER",
            f"свойство {prop.get('A771')} требует размера «По слою»",
        )
        count += 1
    return count


def property_of(obj, pid):
    props = obj.findall(f"S53x5[@A771='{pid}']")
    require(
        len(props) == 1 and obj.get("A1") and props[0].get("R7") == obj.get("A1"),
        "PROPERTY",
        f"{pid}, объект {obj.get('A1')}",
    )
    return props[0]


def check_box(view, main, pins, abcd, tbus):
    vid = view.get("VariantId")
    lib = {lib.get("ID"): lib.get("Name") for lib in view.findall("ESymLib")}
    symbol = "0" if main.get("A1381") == "1303" else "1"
    require(
        lib.get(main.get("A1261")) == "SPECIAL" and main.get("A1262") == symbol,
        "FUNCTION",
        "неверный символ главной функции",
    )
    ref = (view.get("ReferencePoint") or "").split("/")
    require(len(ref) >= 2, "GRID", "нет точки вставки")
    grid(*(num(x, "ReferencePoint") for x in ref[:2]))

    def position(obj):
        pos = obj.find("S40x1201")
        require(pos is not None, "POSITION", obj.get("A1"))
        result = xy(pos.get("A762"))
        grid(*result)
        return result

    left, top = position(main)
    dx, dy = xy(main.get("A191"))
    ex, ey = xy(main.get("A190"))
    grid(dx, dy, ex, ey)
    require(dx > 0 and ey < 0 and not dy and not ex, "FRAME", "размеры рамки")
    right, bottom = left + dx, top + ey
    dt = property_of(main, "20010")
    tx, ty = xy(dt.get("A501"))
    require(
        dt.get("A411") == "400" and dt.find("S54x505").get("A966") == "4" and tx <= 0 and ty > 0,
        "PROPERTY",
        "ОУ 20010 над левым углом",
    )
    for item in view.iter("O30"):
        style = item.find("S54x505")
        require(style is not None and style.get("A961") in ("2.5", "3.5"), "TEXT", item.get("A511"))
        require(
            item.get("A511", "").split("@")[-1].rstrip(";") not in ("ОУ", "-K1"),
            "PROPERTY",
            "статическое ОУ",
        )
        if style.get("A961") == "3.5":
            require(
                abs(xy(item.get("A501"))[0] - (left + right) / 2) < 1e-6, "TITLE", "заголовок вне центра"
            )
    slots, bus, occupied = [], {}, set()
    for obj in pins:
        if obj.get("A1262") != "17" or lib.get(obj.get("A1261")) != "SPECIAL":
            require(not abcd, "SIDE", "для A–D нужен профиль символа SPECIAL 17")
            continue
        x, y = position(obj)
        prop = property_of(obj, "20038")
        side = obj.get("A1263")
        require(side in list("0123") and (not abcd or side == "3102"[int(vid)]), "SIDE", vid)
        vx, vy = ((0, 1), (-1, 0), (0, -1), (1, 0))[int(side)]
        edge = (x + 4 * vx, y + 4 * vy)
        require(
            left < x < right
            and bottom < y < top
            and (edge[1] == top, edge[0] == left, edge[1] == bottom, edge[0] == right)[int(side)],
            "SIDE",
            (vid, edge),
        )
        require(edge not in occupied, "DUPLICATE", edge)
        occupied.add(edge)
        if abcd:
            ox, oy = xy(prop.get("A501"))
            require(left < x + ox < right and bottom < y + oy < top, "PROPERTY", "номер за контуром")
            slots.append(x if vy else -y)
        if tbus and obj.get("A185") in ("A", "B"):
            tag = obj.get("A194")
            require((tag, side) in (("-XL", "1"), ("-XR", "3")), "TBUS", "сторона")
            bus[tag, obj.get("A185")] = y
    if abcd:
        require(slots == sorted(slots) and slots, "SIDE", "порядок выводов")
    if tbus:
        require(
            len(bus) == 4 and all(bus.get((k, "A"), 0) - bus.get((k, "B"), 0) == 8 for k in ("-XL", "-XR")),
            "TBUS",
            "нужны две боковые пары A/B с шагом 8 мм",
        )


def check_views(sch, templates, part, spec):
    views = sch.findall("MacroVariant[@MacroFuncType='1']")
    if not views:
        require(
            not spec.get("variants") and not any(t.get(DEF[0]) in ("1303", "301") for t in templates),
            "VARIANTS",
            "отсутствует многолинейный макрос",
        )
        return 0
    ids = [v.get("VariantId") for v in views]
    first = views[0].findall(".//O17")
    sides = {o.get("A1263") for o in first if o.get("A1262") == "17"}
    abcd = spec.get("variants") == "ABCD" or (
        "variants" not in spec
        and (
            len(ids) == 4
            or (len(sides) == 1 and len(first) > 1 and all(o.get("A1262") == "17" for o in first[1:]))
        )
    )
    wanted = spec.get("variants", "ABCD" if abcd else "A")
    require(ids == [str(ord(c) - 65) for c in wanted], "VARIANTS", (wanted, ids))
    for path in ("EplPxfDir/EplPxfDirEntry", "VariantPreview"):
        rows = sch.findall(path + "[@MacroFuncType='1']")
        require([e.get("VariantId") for e in rows] == ids, "VARIANTS", path)
        if path == "VariantPreview":
            require(
                all(e.get("Index") == str(i) and (e.text or "").strip() for i, e in enumerate(rows)),
                "VARIANTS",
                "предпросмотр",
            )
    for v in views:
        objects = v.findall(".//O17")
        mains = [o for o in objects if o.get("A182") == "1"]
        require(len(mains) == 1, "MAIN", v.get("VariantId"))
        main = mains[0]
        pins = [o for o in objects if o is not main]
        require(len(objects) == len(templates), "FUNCTION", "число функций")
        require(len({o.get("A1") for o in objects}) == len(objects), "DUPLICATE", "идентификатор функции")
        for obj, ft in zip([main] + pins, templates):
            triple = tuple(obj.get(k) for k in ("A1381", "A1382", "A1383"))
            require(triple == tuple(ft.get(k) for k in DEF), "FUNCTION", (obj.get("A1"), triple))
            require(
                obj.get("A185", "") == ft.get("connectionDesignation", "")
                and obj.get("A194", "") == ft.get("terminalNr", ""),
                "IDENTITY",
                obj.get("A1"),
            )
            fields = obj.find("P11")
            if fields is not None and fields.get("P20406") is not None:
                require(fields.get("P20406") == ft.get("terminalNr", ""), "IDENTITY", "разъём P20406")
            if ft.get("connectiondescription"):
                require(ft.get("connectiondescription") == obj.get("A186"), "IDENTITY", "назначение вывода")
        ref = main.find("P11")
        if ref is not None and ref.get("P20100_1"):
            require(ref.get("P20100_1") == part.get("P_ARTICLE_PARTNR"), "MAIN", "артикул в макросе")
        if main.get("A1381") in ("1303", "301"):
            require((main.get("A1382"), main.get("A1383")) == ("1", "1"), "FUNCTION", "тип рамки")
            if main.get("A1381") == "301":
                require(
                    spec.get("deviceClass") == "plc" or spec.get("plcReason", "").strip(),
                    "FUNCTION",
                    "для блока ПЛК укажите deviceClass=plc или plcReason",
                )
            check_box(
                v,
                main,
                pins,
                abcd,
                spec.get("tbus") or any("TBUS" in p.get("A186", "").upper() for p in pins),
            )
    return len(views)


def validate(part, terminal=None, schematic=None, spec=None, model=None):
    spec = spec or {}
    kind = spec.get("deviceClass", "other")
    require(kind in CLASSES, "CLASS", kind)
    require(
        spec.get("partNumber", part.get("P_ARTICLE_PARTNR")) == part.get("P_ARTICLE_PARTNR"),
        "IDENTITY",
        "профиль другого изделия",
    )
    dims = tuple(num(part.get("P_ARTICLE_" + k), k, 0) for k in ("WIDTH", "HEIGHT", "DEPTH"))
    require(all(dims), "BOUNDS", "нулевой габарит")
    variants = part.findall("variant")
    require(len(variants) == 1, "VARIANTS", "локальный профиль поддерживает один вариант изделия")
    templates = variants[0].findall("functiontemplate")
    electrical = bool(
        part.get("P_ARTICLE_REF_TERMINAL_NAME")
        or terminal is not None
        or schematic is not None
        or templates
        or part.get("P_ARTICLE_CRAFT_ELECTRICAL") == "1"
        or spec.get("pointCount")
        or kind not in ("mechanical", "other")
    )
    if spec.get("variants") is not None:
        require(spec["variants"] in ("A", "ABCD"), "VARIANTS", spec["variants"])
    if electrical:
        require(templates, "TEMPLATES", "нет шаблонов функций")
        unique(templates, "functiontemplate")
        templates.sort(key=lambda t: int(t.get("pos")))
        for t in templates:
            for k in DEF:
                num(t.get(k), k, 1, True)
    if kind == "plc":
        require(templates[0].get("functiondefcategory") == "301", "CLASS", "ожидается главная функция ПЛК")
    if part.get("P_ARTICLE_REF_TERMINAL_NAME") and terminal is None:
        raise ValueError("EMPTY_POINTS: нет шаблона подключений")
    rays, unknown = check_points(part, terminal, templates, dims)
    if kind == "mechanical":
        require(not rays, "IDENTITY", "механическое изделие без выводов")
    if kind not in ("mechanical", "other") or any(t.get(DEF[0]) == "1302" for t in templates):
        require(rays, "EMPTY_POINTS", "изделие с подключениями")
    require(spec.get("pointCount", len(rays)) == len(rays), "IDENTITY", "количество точек")
    layers = views = 0
    if schematic is not None:
        layers = display(schematic)
        views = check_views(schematic, templates, part, spec)
    else:
        require(
            not spec.get("variants") and not any(t.get(DEF[0]) in ("1303", "301") for t in templates),
            "VARIANTS",
            "нет схемы",
        )
    for key, value in spec.get("articleFields", {}).items():
        require(part.get(key) == value, "REFERENCE", key)
    for key, rows in (
        ("functionRows", templates),
        ("pointRows", list(terminal) if terminal is not None else []),
    ):
        if key in spec:
            require([x.attrib for x in rows] == spec[key], "REFERENCE", key)
    return {
        "deviceClass": kind,
        "review": CLASSES[kind],
        "articleNote": part.get("P_ARTICLE_NOTE", ""),
        "points": len(rays),
        "templates": len(templates),
        "variants": views,
        "layerProperties": layers,
        "wireDataToReview": unknown,
        "geometry": geometry(model, dims, rays),
        "coordinateSources": spec.get("coordinateSources", []),
        "nativeChecks": {
            k: "pending"
            for k in (
                "501",
                "import",
                "placement",
                "layerDisplay",
                "autoConnect",
                "routing",
                "update",
                "reExport",
                "device",
                "bom",
                "drill",
            )
        },
    }
