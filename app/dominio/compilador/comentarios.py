"""Textos en castellano que hacen que el script se explique solo (encabezado, comentarios por
bloque, paleta del mapa). Sin sintaxis de dialecto: cada dialecto antepone su prefijo de comentario."""
from app.dominio.avisos import NOTA_DNBR_CLASES, NOTA_DNBR_ESCALA, NOTA_SUPERFICIE
from app.dominio.catalogo import elevacion as _elev
from app.dominio.catalogo.sensores import descripcion_mascara
from app.dominio.catalogo.indices import POLARIDAD_INVERTIDA, cargar_catalogo
from app.dominio.compilador.plan import PlanCompilacion, TipoPaso
from app.dominio.receta import Composicion
from app.dominio.resumen_zona import ETIQUETAS as ETIQUETAS_RESUMEN
from app.dominio.receta import Salida as DestinoSalida

_COMPOSICION = {Composicion.MEDIANA: "mediana", Composicion.MEDIA: "media", Composicion.MAXIMO: "máximo",
                Composicion.MINIMO: "mínimo", Composicion.MOSAICO: "mosaico"}
_SALIDA = {DestinoSalida.DESCARGA: "descarga directa (GeoTIFF)", DestinoSalida.DRIVE: "exportación a Google Drive",
           DestinoSalida.PREVIEW: "vista previa en el mapa"}

# Paletas por defecto del script (asignación del proyecto: espejo simplificado de app/mapa/preview.py,
# que es UI y el dominio no puede importar). Hex sin '#', formato GEE.
_PALETAS = {
    "vegetation": ["FFFFFF", "CE7E45", "FCD163", "66A000", "207401", "056201", "011301"],
    "water": ["FFFFFF", "C6DBEF", "6BAED6", "2171B5", "08306B"],
    # NBR y afines: alto = vegetación sana (verde), bajo = quemado (marrón / negro-rojizo).
    "burn": ["3B0F0A", "8C2D04", "D98C3F", "F6E7A0", "A6D96A", "41AB5D", "006D2C"],
    "soil": ["FFF7EC", "FDD49E", "FC8D59", "B30000", "7F2704"],
    "snow": ["000000", "3182BD", "9ECAE1", "DEEBF7", "FFFFFF"],
}
_PALETA_GENERICA = ["440154", "3B528B", "21908C", "5DC863", "FDE725"]
_RANGO = {"vegetation": (0, 1), "water": (-0.5, 1), "burn": (-0.5, 1), "soil": (-0.5, 0.5)}  # resto: (-1, 1)
# ASIGNACIÓN DEL PROYECTO: rango de visualización de los índices que NO son normalizados (el dominio
# les daría [-1, 1] o [-0,5, 1] y toda la zona se vería de un solo color). Sale de la fórmula del
# catálogo (BAI = 1/((0,1-R)²+(0,06-N)²) vale ~10-20 en vegetación y cientos quemado; MIRBI = 10·S2 -
# 9,8·S1 + 2; S2REP = 705 + 35·(...) en nm). El dominio queda como respaldo.
_RANGO_INDICE = {"BAI": (0, 300), "MIRBI": (1, 4), "S2REP": (690, 740)}
_VIS_TERRENO = {
    "elevacion": (0, 3000, ["2E7D32", "8BC34A", "F2E08A", "C8A15A", "8D6E4B", "6D4C41", "FFFFFF"]),
    "pendiente": (0, 45, ["FFF7EC", "FDD49E", "FC8D59", "B30000", "7F2704"]),   # secuencial
    "orientacion": (0, 360, _PALETA_GENERICA),
    "sombreado": (0, 255, ["000000", "FFFFFF"]),
}


def vis_params(plan: PlanCompilacion, banda: str) -> tuple[float, float, list[str]]:
    """(min, max, paleta) razonables para previsualizar `banda` (índice o derivado de terreno)."""
    return vis_params_banda(banda, terreno=plan.paso(TipoPaso.TERRENO) is not None)


def vis_params_banda(banda: str, terreno: bool = False) -> tuple[float, float, list[str]]:
    """Igual que `vis_params` sin plan: lo usa el panel del mapa para su rango inicial, así
    coincide con el que pinta el script (única fuente: esta tabla)."""
    if terreno:
        return _VIS_TERRENO.get(banda, (0, 1, _PALETA_GENERICA))
    ind = cargar_catalogo().get(banda)
    dom = ind.application_domain if ind else ""
    mn, mx = _RANGO_INDICE.get(banda) or _RANGO.get(dom, (-1, 1))
    paleta = _PALETAS.get(dom, _PALETA_GENERICA)
    if dom == "burn" and banda in POLARIDAD_INVERTIDA:
        paleta = paleta[::-1]            # alto = quemado: marrón/negro-rojizo arriba
    return mn, mx, paleta


# Diferencia (comparación antes/después): rango fijo y simétrico alrededor de 0 por dominio (asignación
# del proyecto: las diferencias de índices rara vez pasan de ±0,5; el quemado llega a ±1) y paletas
# divergentes con el blanco en 0. Burn: positivo = quemado -> verde / blanco / marrón rojizo.
_RANGO_DIF = {"burn": 1.0}                      # resto: 0.5
_PALETA_DIF = ["B2182B", "F7F7F7", "1A9850"]    # baja (rojo) / sin cambio / sube (verde)
_PALETA_DIF_QUEMADO = ["1A9850", "F7F7F7", "8C2D04"]
# dNBR: rango asimétrico -0,5..0,9 (el rebrote llega a ~-0,5; la severidad alta pasa de 0,66). La paleta
# se arma con un color cada 0,1 para que el blanco caiga en 0 y no en el centro del rango.
RANGO_DNBR = (-0.5, 0.9)


def _mezcla(c1: str, c2: str, t: float) -> str:
    a = [int(c1[k:k + 2], 16) for k in (0, 2, 4)]
    b = [int(c2[k:k + 2], 16) for k in (0, 2, 4)]
    return "".join(f"{round(x + (y - x) * t):02X}" for x, y in zip(a, b))


def paleta_dnbr() -> list[str]:
    """Paleta del dNBR con el blanco en 0: 15 colores, uno cada 0,1 entre -0,5 y 0,9."""
    verde, blanco, marron = _PALETA_DIF_QUEMADO
    mn, mx = RANGO_DNBR
    pasos = round((mx - mn) / 0.1)
    salida = []
    for k in range(pasos + 1):
        v = mn + k * 0.1
        salida.append(_mezcla(verde, blanco, (v - mn) / -mn) if v < 0 else _mezcla(blanco, marron, v / mx))
    return salida


def vis_diferencia(banda: str) -> tuple[float, float, list[str]]:
    """(min, max, paleta) del mapa de `dX` para el índice `banda` (sin la 'd'): rango fijo del dominio,
    nunca percentiles de la zona (el ruido sin cambio no debe verse como cambio fuerte)."""
    if banda == "NBR":
        return RANGO_DNBR[0], RANGO_DNBR[1], paleta_dnbr()
    ind = cargar_catalogo().get(banda)
    dom = ind.application_domain if ind else ""
    if banda in _RANGO_INDICE:        # no normalizados (dBAI, dMIRBI, dS2REP): ±mitad del rango del índice
        mn, mx = _RANGO_INDICE[banda]
        r = (mx - mn) / 2
    else:
        r = _RANGO_DIF.get(dom, 0.5)
    return -r, r, (_PALETA_DIF_QUEMADO if dom == "burn" else _PALETA_DIF)


def comentario_dnbr() -> list[str]:
    """Líneas de comentario (sin prefijo) con las clases del dNBR para el script."""
    return [NOTA_DNBR_CLASES, NOTA_DNBR_ESCALA]


def texto_diferencia(indice: str, antes_menos_despues: bool) -> str:
    """Cómo se calculó la diferencia de un índice (va como comentario en el script)."""
    if antes_menos_despues:
        return (f"d{indice} = {indice}_antes - {indice}_despues (convención del dNBR para quemado: "
                "positivo = más quemado; Key y Benson, 2006)")
    return f"d{indice} = {indice}_despues - {indice}_antes (positivo = el índice subió)"


def _destino(plan: PlanCompilacion) -> str:
    if plan.paso(TipoPaso.SERIE):
        return "serie temporal (tabla y gráfico)"
    if plan.paso(TipoPaso.TABLA):
        return "tabla por polígono"
    return _SALIDA[plan.paso(TipoPaso.SALIDA).tipo]


def resumen(plan: PlanCompilacion) -> list[str]:
    """2-3 líneas: qué calcula la receta."""
    fuente = plan.paso(TipoPaso.FUENTE)
    terreno = plan.paso(TipoPaso.TERRENO)
    if terreno:
        dem = _elev.DEMS[terreno.dem]
        return [f"Receta: elevación y derivados de terreno ({', '.join(terreno.derivados)}),",
                f"modelo digital {dem.rotulo}. Salida: {_destino(plan)}.",
                f"{NOTA_SUPERFICIE}"]
    fechas = plan.paso(TipoPaso.FILTRO_FECHAS)
    indices = plan.paso(TipoPaso.INDICES).nombres
    red = plan.paso(TipoPaso.REDUCTOR)
    serie = plan.paso(TipoPaso.SERIE)
    comp = _COMPOSICION[serie.reductor if serie else red.composicion]
    cuando = (f"comparación antes ({fechas.inicio} al {fechas.fin}) y después ({fechas.inicio_2} al {fechas.fin_2})"
              if fechas.inicio_2 else f"del {fechas.inicio} al {fechas.fin}")
    return [f"Receta: {', '.join(indices)} con {fuente.coleccion}, {cuando}.",
            f"Composición: {comp}"
            f"{'; con máscara de nubes' if plan.paso(TipoPaso.MASCARA) else '; sin máscara de nubes'}. "
            f"Salida: {_destino(plan)}."]


def texto_composicion(plan: PlanCompilacion) -> str:
    """Comentario del bloque de composición; con mosaico explica qué fecha toma cada píxel."""
    serie = plan.paso(TipoPaso.SERIE)
    comp = serie.reductor if serie else plan.paso(TipoPaso.REDUCTOR).composicion
    extra = (" Mosaico: para cada píxel, el dato válido más reciente; distintos píxeles pueden ser de "
             "distintas fechas." if comp is Composicion.MOSAICO else "")
    return BLOQUES["composicion"] + extra


def texto_mascara(plan: PlanCompilacion) -> str:
    """Qué saca y qué no la máscara de la colección del plan ("" si no hay máscara)."""
    return descripcion_mascara(plan.paso(TipoPaso.FUENTE).coleccion) if plan.paso(TipoPaso.MASCARA) else ""


def usa_eemont(plan: PlanCompilacion) -> bool:
    return plan.paso(TipoPaso.TERRENO) is None


def comentario_cobertura(resumen: str) -> str:
    return ("pct_zona_con_dato = píxeles con dato tras la máscara / píxeles de la zona. Con poco porcentaje la "
            f"{ETIQUETAS_RESUMEN[resumen].lower()} sale de una parte chica de la zona: no la compares con los "
            "períodos despejados.")


def comentario_serie(resumen: str) -> str:
    return BLOQUES["serie"].format(resumen=ETIQUETAS_RESUMEN[resumen].lower())

# Comentarios por bloque (sin prefijo). Clave = bloque.
BLOQUES = {
    "aoi": "Zona de estudio: el polígono que dibujaste o cargaste (GeoJSON, lon/lat). Para otra zona, reemplazá las coordenadas.",
    "aoi_rect": "Zona de estudio: el recuadro de coordenadas (GeoJSON, lon/lat). Para otra zona, reemplazá las coordenadas.",
    "coleccion": "Colección de imágenes y período. Para otro período, cambiá las fechas de filterDate.",
    "nubes": "Descarta las escenas con más nubes que el umbral. Para ser más estricto, bajá el número.",
    "mascara": "Máscara de nubes y sombras: deja sin dato los píxeles que el sensor marca como nube, sombra o (según el sensor) nieve.",
    "escala": "Convierte los valores crudos del sensor a reflectancia (o temperatura) real.",
    "indices": "Calcula los índices espectrales. Para otro índice, cambiá el nombre en la lista.",
    "composicion": "Compone todas las imágenes del período en una sola. Para otro criterio, cambiá median() por mean(), max(), min() o sort('system:time_start').mosaic().",
    "periodo": "Arma la imagen de un período (fechas, nubes, máscara, escala, índices y composición). Se usa dos veces: antes y después.",
    "diferencia": "Compara los dos períodos: por cada índice, la imagen de antes, la de después y su diferencia.",
    "serie": "Serie temporal: por período, la {resumen} de los píxeles de la zona, las escenas que la tocan (n_escenas, antes de la máscara de nubes) y el % de la zona con dato (pct_zona_con_dato). Para otros períodos, editá la lista.",
    "tabla": "Estadísticas (media, mínimo, máximo, desvío y cantidad de píxeles) por cada polígono.",
    "terreno": "Pendiente, orientación y sombreado se derivan de la elevación.",
}


COMENTARIO_ORIENTACION = (
    "La orientación es un ángulo: no se promedia como número (350° y 10° darían 180°). Se resume con la media "
    "circular (grados, 0 a 360) y R, la longitud media del vector (0 a 1: cerca de 1 = todas miran al mismo "
    "lado; cerca de 0 = dispersas).")
COMENTARIO_ORIENTACION_PLANA = (
    f"La orientación queda sin dato donde la pendiente es menor a {_elev.PENDIENTE_MIN_ORIENTACION}° "
    "(zona plana: no tiene orientación).")


def comentario_aoi(geometria: dict) -> str:
    """Comentario de la zona de estudio: un rectángulo alineado a los ejes (el recuadro de
    coordenadas) no es "el polígono que dibujaste o cargaste"."""
    return BLOQUES["aoi_rect" if _es_recuadro(geometria) else "aoi"]


def _es_recuadro(geometria: dict) -> bool:
    try:
        if geometria.get("type") != "Polygon" or len(geometria["coordinates"]) != 1:
            return False
        anillo = geometria["coordinates"][0]
        if len(anillo) != 5 or anillo[0] != anillo[-1]:
            return False
        xs = sorted({p[0] for p in anillo})
        ys = sorted({p[1] for p in anillo})
        if len(xs) != 2 or len(ys) != 2:
            return False
        return all(p[0] in xs and p[1] in ys for p in anillo)
    except (KeyError, TypeError, IndexError):
        return False


def texto_mapa(plan: PlanCompilacion) -> str:
    """Primera línea del comentario de `Map.addLayer`: índice o capa según la fuente."""
    otro = "otra capa" if plan.paso(TipoPaso.TERRENO) else "otro índice"
    return f"Muestra el resultado en el mapa. Para ver {otro}, cambiá el nombre de la banda;"


NOTA_MAPA_APAGADO = ("Mapa desactivado (vista previa apagada en la app): mostrar esta capa usa cómputo de tu "
                     "cuota de Earth Engine, más con cada zoom o paneo. Sacale las {marca} para verla.")
