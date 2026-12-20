"""Geometry checks for the single-body Mesh3dX 2 profile used by the local converter."""

import math

PREFIX = "#,1,1{33,2,16,1>{}{}"


def mesh(text):
    tokens = iter(text[len(PREFIX) : -1].split(","))

    def integer():
        return int(next(tokens))

    def verify(ok):
        if not ok:
            raise ValueError("MESH: неверная структура Mesh3dX")

    def point():
        p = tuple(map(float, next(tokens).split("/")))
        verify(len(p) == 3 and all(math.isfinite(x) for x in p))
        return p

    try:
        high, n = integer(), integer()
        verify(n >= 4 and text.endswith("}"))
        vertices = [point() for _ in range(n)]
        verify(integer() == 0)
        faces = []
        handles = {}
        for _ in range(integer()):
            verify(integer() == 84)
            integer()
            integer()
            verify(next(tokens) == "*")
            count = integer()
            verify(count > 0)
            for _ in range(count):
                face = []
                for _ in range(3):
                    i, h = integer(), integer()
                    verify(0 <= i < n and 0 < h <= high and handles.setdefault(i, h) == h)
                    face.append(i)
                faces.append(face)
            verify(integer() == count)
            for _ in range(6 * count):
                verify(integer() == 4294967295)
            for _ in range(integer()):
                integer()
                for _ in range(integer()):
                    verify(0 <= integer() < n)
        for _ in range(integer()):
            point()
            for _ in range(4):
                integer()
        verify(faces and len(handles) == n and integer() == n)
        for i in range(n):
            verify(integer() == handles[i])
        verify(next(tokens, None) is None)
    except (StopIteration, OverflowError, KeyError) as err:
        raise ValueError("MESH: неполные данные") from err
    low = tuple(map(min, zip(*vertices)))
    positions = [tuple(x - y for x, y in zip(v, low)) for v in vertices]
    return tuple(map(max, zip(*positions))), [tuple(positions[i] for i in f) for f in faces]


def sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def check_exit(triangles, label, origin, vector):
    length = math.hypot(*vector)
    if not length or not math.isfinite(length):
        raise ValueError(f"VECTOR: {label}")
    direction = tuple(n / length for n in vector)
    behind = False
    for a, b, c in triangles:
        edge, other = sub(b, a), sub(c, a)
        p = cross(direction, other)
        det = dot(edge, p)
        if abs(det) < 1e-10:
            continue
        rel = sub(origin, a)
        u = dot(rel, p) / det
        if not -1e-8 <= u <= 1 + 1e-8:
            continue
        q = cross(rel, edge)
        v = dot(direction, q) / det
        if v < -1e-8 or u + v > 1 + 1e-8:
            continue
        distance = dot(other, q) / det
        if distance > 0.03:
            raise ValueError(
                f"BLOCKED: {label}, по направлению вывода есть поверхность на {distance:.3f} мм"
            )
        behind = True
    return behind


def geometry(model, dims, rays):
    pending = {"status": "pending", "rays": 0}
    if model is None:
        return pending
    streams = [
        s.text
        for s in model.findall("MacroVariant[@MacroFuncType='10']//Stream")
        if (s.text or "").startswith(PREFIX)
    ]
    if len(streams) != 1 or model.get("SourceProject"):
        return pending
    extents, triangles = mesh(streams[0])
    if any(abs(x - y) > 0.03 for x, y in zip(extents, dims)):
        raise ValueError(f"MESH: габариты EMA {extents} и карточки {dims} расходятся")
    review = [key for key, xyz, vec in rays if not check_exit(triangles, key, xyz, vec)]
    return {
        "status": "review" if review else "checked",
        "rays": len(rays),
        "extentsMm": extents,
        "triangles": len(triangles),
        "noSurfaceBehind": review,
    }
