"""Prepare native EPLAN actions for review. Compare the actual re-exported XML."""

import xml.etree.ElementTree as ET
from decimal import Decimal, InvalidOperation

from validation import INTEGERS, NUMERIC, require

KEYS = {
    "part": "P_ARTICLE_PARTNR",
    "variant": "P_ARTICLE_VARIANT",
    "terminal": "P_PART_TERMINAL_NAME",
    "construction": "P_PART_CONSTRUCTION_NAME",
    "address": "P_PART_ADDRESS_SHORTNAME",
}
MEASURES = (
    NUMERIC
    | INTEGERS
    | {"xpos", "ypos", "zpos", "xdir", "ydir", "zdir", "angle", "dimension1", "dimension2", "dimension3"}
)
TAGS = {
    "functiontemplate",
    "accessoryposition",
    "drillingPosition",
    "terminalPosition",
    "variant",
    "constructionPosition",
}
ACTIONS = "partsmanagementapi /TYPE:"


def actions(spec, files):
    def quoted(val):
        require(not any(c in val for c in '"\r\n*?'), "ACTION", "недопустимый параметр команды")
        return '"' + val + '"'

    number = quoted(spec["partNumber"])
    filters = ["/PARTNUMBER1:" + number]
    if spec.get("drilling"):
        filters.append("/CONSTRUCTION1:" + quoted(spec["partNumber"] + ".DRILL"))
    if "pattern.connectionpoints.xml" in files:
        filters.append("/CONNECTIONPOINTPATTERN1:" + quoted(spec["patternName"]))
    for index, acc in enumerate(spec.get("accessories", []), 2):
        filters.append(f"/PARTNUMBER{index}:" + quoted(acc["partNumber"]))
    base = "C:\\EDZ\\"
    lines = [
        "Только для отдельной тестовой базы. Проверьте пути и связанные данные.",
        "Сначала подготовьте макросы, изображения и карточки принадлежностей.",
        "Импортируйте записи в пустую базу в указанном порядке.",
    ]
    for filename in ["manufacturer.xml", "pattern.connectionpoints.xml", "construction.xml", "part.xml"]:
        if filename in files:
            lines.append(
                ACTIONS + "IMPORT /MODE:0 /FORMAT:XPamImportXml /IMPORTFILE:" + quoted(base + filename)
            )
    lines.extend(
        [
            "Проверьте карточку, макросы и ссылки. Выполните проверки класса 501.",
            "Экспортируйте комплект со связанными данными.",
            ACTIONS
            + "EXPORT /FORMAT:IXPartsImportExportEdz /EXPORTFILE:"
            + quoted(base + "result.edz")
            + " "
            + " ".join(filters),
            "В другой чистой базе импортируйте только EDZ.",
            ACTIONS
            + "IMPORT /MODE:0 /FORMAT:IXPartsImportExportEdz /IMPORTFILE:"
            + quoted(base + "result.edz"),
            "Проверьте размещение. Экспортируйте XML для сравнения.",
            ACTIONS
            + "EXPORT /FORMAT:XPamExportXml /EXPORTFILE:"
            + quoted(base + "roundtrip.xml")
            + " "
            + " ".join(filters),
            "Отдельное испытание обновления существующих записей в тестовой базе.",
            ACTIONS
            + "IMPORT /MODE:1 /FORMAT:IXPartsImportExportEdz /IMPORTFILE:"
            + quoted(base + "revision.edz"),
            "Синхронизируйте артикул из системы в проект. Проверьте старое и новое размещения.",
            "Отключите локальный шаблон на тестовом размещении. Повторите экспорт XML под новым именем.",
        ]
    )
    return "\n".join(lines) + "\n"


def same(k, a, b):
    if a == b:
        return True
    if b is None:
        return False
    if (
        k in MEASURES
        or k.startswith(("P_ARTICLE_SPACING_", "P_ARTICLE_REF_TERMINAL_OFFSET_"))
        or k
        in (
            "P_ARTICLE_WIDTH",
            "P_ARTICLE_HEIGHT",
            "P_ARTICLE_DEPTH",
            "P_ARTICLE_WEIGHT",
            "P_ARTICLE_SNAPHEIGHT",
            "P_ARTICLE_INSTALLATION_DEPTH",
        )
    ):
        try:
            return Decimal(a) == Decimal(b)
        except InvalidOperation:
            return False
    return False


def compare(folder, exports):
    records = []
    for file in exports:
        root = ET.parse(file).getroot()
        require(root.tag == "partsmanagement", "XML", file)
        require(
            root.get("length-unit", "mm") == "mm" and root.get("weight-unit", "kg") == "kg", "UNITS", file
        )
        records.extend(root)
    differences = []

    def match(item, candidates, parent):
        key = KEYS.get(item.tag, "pos")
        value = item.get(key)
        path = f"{parent}/{item.tag}[{value}]"
        found = [e for e in candidates if e.tag == item.tag and e.get(key) == value]
        if len(found) != 1:
            differences.append({"path": path, "expected": 1, "actual": len(found)})
            return
        actual = found[0]
        for k, v in item.attrib.items():
            if not same(k, v, actual.get(k)):
                differences.append({"path": path, "field": k, "expected": v, "actual": actual.get(k)})
        for tag in sorted(TAGS):
            children = item.findall(tag)
            if len(children) != len(actual.findall(tag)):
                differences.append(
                    {
                        "path": path,
                        "field": tag,
                        "expected": len(children),
                        "actual": len(actual.findall(tag)),
                    }
                )
            for child in children:
                match(child, actual, path)

    names = ["part.xml", "pattern.connectionpoints.xml", "construction.xml"]
    require((folder / "part.xml").is_file(), "XML", "нет исходной карточки")
    for name in names:
        if (folder / name).exists():
            for record in ET.parse(folder / name).getroot():
                match(record, records, "")
    return {"match": not differences, "differences": differences, "xmlFiles": [str(f) for f in exports]}


def passport(report):
    checks = report["validation"]
    mesh = checks["geometry"]
    native = {
        "501": "Класс 501 в проекте без страниц",
        "import": "Импорт только EDZ в чистую базу",
        "placement": "Посадка, зазоры, монтажная поверхность и точка захвата",
        "layerDisplay": "Отображение ОУ и номеров после смены настроек слоёв",
        "autoConnect": "Перенумерация и автосоединение во всех вариантах",
        "routing": "Загрузка точек без локального шаблона и трассировка",
        "update": "Обновление в тестовой базе и синхронизация проекта",
        "reExport": "Сравнение обратного экспорта",
        "device": "Проверки P007001, P007002, P026055",
        "bom": "Спецификация, принадлежности и комплектность",
        "drill": "Вырезы и отверстия",
    }
    rows = [
        ("Шаблоны функций", checks["templates"]),
        ("Варианты многолинейного макроса", checks["variants"]),
        ("Отображаемые свойства «По слою»", checks["layerProperties"]),
        ("Точки 3D", checks["points"]),
        ("Точки с неполными данными проводников", len(checks["wireDataToReview"])),
        (
            "Геометрия",
            {"pending": "не проверено", "checked": "проверено по сетке EMA", "review": "требует проверки"}[
                mesh["status"]
            ],
        ),
        ("Проверенные направления выхода", mesh["rays"]),
    ]
    lines = [
        f"# {report['part']} · паспорт проверки",
        "",
        "## Автономная проверка",
        "",
        "| Параметр | Результат |",
        "|---|---|",
    ]
    if report.get("envelope"):
        rows.append(("Габаритная модель", "только Ш × В × Г, без детализации креплений и вводов"))
    lines.extend(f"| {key} | {value} |" for key, value in rows)
    lines += [
        "",
        f"Сверить по документации изготовителя — {checks['review']}.",
        "",
        f"SHA-256 EDZ — `{report['edzSHA256']}`.",
        "",
    ]
    for label, key in [("STEP", "stepSHA256"), ("EMA", "emaSHA256")]:
        if key in report:
            lines.append(f"SHA-256 {label} — `{report[key]}`.")
    lines += ["", "## Описание для спецификации", ""]
    note = checks.get("articleNote", "")
    if note:
        for entry in note.rstrip(";").split(";"):
            language, sep, value = entry.partition("@")
            lines.append(f"- {language} — {value}" if sep else f"- {entry}")
    else:
        lines.append("Поле P_ARTICLE_NOTE не заполнено.")
    if checks.get("coordinateSources"):
        lines += ["", "## Происхождение координат", ""]
        for item in checks["coordinateSources"]:
            origin = {True: "расчёт", False: "по источнику", None: "уточнить"}[item.get("estimated")]
            lines.append(
                f"- Позиция {item['pos']} — {origin}. {item.get('source') or 'Источник не указан.'}"
            )
    lines += [
        "",
        "## Приёмка EPLAN 2023",
        "",
        "Укажите сборку EPLAN, тестовую базу и дату испытания.",
        "Отметьте неприменимые пункты отдельно.",
        "",
        "| Проверка | Статус | Подтверждение |",
        "|---|---|---|",
    ]
    lines.extend(f"| {v} | не проверено | |" for v in native.values())
    return "\n".join(lines) + "\n"
