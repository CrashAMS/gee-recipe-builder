"""Condiciones de máscara de calidad por colección: UNA sola fuente para el script JS, el script
Python y el ejecutor de la app (paridad dura entre los tres). Sin Qt ni GEE.

Revisión de dominio, F1:
- Landsat C2 (QA_PIXEL): bits 1 (nube dilatada), 2 (cirro), 3 (nube), 4 (sombra) y 5 (nieve).
  ee_extra solo mira 2, 3 y 4.
- MODIS GA/A1/Q1: el estado de nube (bits 0-1) y de cirro (bits 8-9) son campos de 2 bits; la
  tabla de QA de MOD09 (`state_1km`) marca 01 = nublado, 10 = mixto, 11 = sin asignar, y para
  cirro 00 = ninguno, 01 = pequeño, 10 = promedio, 11 = alto. Se deja pasar nube == 00 y cirro <= 01.
  AQUÍ SE APARTA A PROPÓSITO de ee_extra, que solo prueba el bit bajo de cada campo y deja pasar
  las nubes mixtas y los cirros promedio.
- Sentinel-2 SR (con banda SCL): además de la probabilidad de nube, se saca SCL = 11 (nieve/hielo).
  El TOA no tiene SCL: queda como estaba.
En Python y en el ejecutor se aplican DESPUÉS de `maskClouds()` de eemont (que es un subconjunto:
la intersección da lo mismo que el JS).

Condición = ("bit", n) bit n en 0 · ("campo", shift, mascara, op, valor) · ("valor", op, valor).
"""
from __future__ import annotations

Condicion = tuple

_LANDSAT_C2 = ("QA_PIXEL", tuple(("bit", n) for n in (1, 2, 3, 4, 5)))
_MODIS = {"GA": "state_1km", "A1": "StateQA", "Q1": "State"}


def _modis(banda: str):
    return (banda, (("campo", 0, 3, "eq", 0), ("bit", 2), ("campo", 8, 3, "lte", 1)))


def condiciones(cid: str) -> tuple[str, tuple[Condicion, ...]] | None:
    """(banda de calidad, condiciones que debe cumplir un píxel válido) o None si la colección
    no necesita máscara adicional."""
    if cid in ("COPERNICUS/S2_SR", "COPERNICUS/S2_SR_HARMONIZED"):
        return ("SCL", (("valor", "neq", 11),))
    if cid.startswith("LANDSAT/") and "/C02/" in cid:
        return _LANDSAT_C2
    if cid.startswith("MODIS/") and cid.rsplit("/", 1)[-1][:3] in ("MOD", "MYD"):
        producto = cid.rsplit("/", 1)[-1][5:]            # 'MOD09GA' -> 'GA'
        if producto in _MODIS:
            return _modis(_MODIS[producto])
    return None


def _termino(c: Condicion, v: str, js: bool) -> str:
    if c[0] == "bit":
        return f"{v}.bitwiseAnd({'1<<' if js else '1 << '}{c[1]}).eq(0)"
    if c[0] == "campo":
        _, shift, mask, op, val = c
        despl = f".rightShift({shift})" if shift else ""
        return f"{v}{despl}.bitwiseAnd({mask}).{op}({val})"
    return f"{v}.{c[1]}({c[2]})"


def expresion(cid: str, v: str = "qa", js: bool = True) -> str | None:
    """Condición combinada como texto (`.and(` en JS, `.And(` en Python) sobre la variable `v`."""
    spec = condiciones(cid)
    if spec is None:
        return None
    y = "and" if js else "And"
    partes = [_termino(c, v, js) for c in spec[1]]
    return partes[0] + "".join(f".{y}({p})" for p in partes[1:])


def funcion_js(nombre: str, cid: str) -> str:
    """Definición JS compacta (una línea) de la máscara de una colección Landsat C2 / MODIS."""
    banda, _ = condiciones(cid)
    return (f"function {nombre}(img){{var qa=img.select('{banda}');"
            f"var m={expresion(cid, 'qa', True)};return img.updateMask(m);}}")


def lineas_python(cid: str, sangria: str = "") -> list[str]:
    """Líneas Python que aplican la máscara a `col` (tras `maskClouds()`); [] si no corresponde."""
    spec = condiciones(cid)
    if spec is None:
        return []
    return [f"{sangria}def mascara_calidad(img):",
            f"{sangria}    qa = img.select({spec[0]!r})",
            f"{sangria}    return img.updateMask({expresion(cid, 'qa', False)})",
            f"{sangria}col = col.map(mascara_calidad)"]


def aplicar_ee(img, cid: str):
    """Misma máscara sobre una ee.Image (ejecutor de la app). Duck typing: no importa `ee`."""
    spec = condiciones(cid)
    if spec is None:
        return img
    qa = img.select(spec[0])
    m = None
    for c in spec[1]:
        if c[0] == "bit":
            t = qa.bitwiseAnd(1 << c[1]).eq(0)
        elif c[0] == "campo":
            _, shift, mask, op, val = c
            x = qa.rightShift(shift) if shift else qa
            t = getattr(x.bitwiseAnd(mask), op)(val)
        else:
            t = getattr(qa, c[1])(c[2])
        m = t if m is None else m.And(t)
    return img.updateMask(m)
