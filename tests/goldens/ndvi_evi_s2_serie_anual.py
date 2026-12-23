# Generado con GEE Recipe Builder.
# Receta: NDVI, EVI con COPERNICUS/S2_SR_HARMONIZED, del 2021-06-01 al 2023-03-01.
# Composición: media; con máscara de nubes. Salida: serie temporal (tabla y gráfico).
#
# Antes de correrlo, una sola vez:
#   pip install earthengine-api eemont
#   descomentá ee.Authenticate() la primera vez (abre el navegador para iniciar sesión)
# Necesitás un proyecto de Google Cloud con la API de Earth Engine habilitada
# (https://console.cloud.google.com/earth-engine); su ID va en ee.Initialize.
import ee, eemont

# ee.Authenticate()  # descomentala solo la primera vez
ee.Initialize(project="TU-PROYECTO-DE-CLOUD")  # reemplazá por el ID de tu proyecto de Cloud

# Zona de estudio: el recuadro de coordenadas (GeoJSON, lon/lat). Para otra zona, reemplazá las coordenadas.
aoi = ee.Geometry({'type': 'Polygon', 'coordinates': [[[-58.5, -34.6], [-58.4, -34.6], [-58.4, -34.5], [-58.5, -34.5], [-58.5, -34.6]]]})
# Colección de imágenes y período. Para otro período, cambiá las fechas de filterDate.
col = (ee.ImageCollection('COPERNICUS/S2_SR_HARMONIZED')
       .filterBounds(aoi)
       .filterDate('2021-06-01', '2023-03-01')
       # Descarta las escenas con más nubes que el umbral. Para ser más estricto, bajá el número.
       .filter(ee.Filter.lt('CLOUDY_PIXEL_PERCENTAGE', 30)))
# Máscara de nubes y sombras: deja sin dato los píxeles que el sensor marca como nube, sombra o (según el sensor) nieve. Convierte los valores crudos del sensor a reflectancia (o temperatura) real.
col = col.maskClouds()
# Qué saca esta máscara: Saca las nubes (probabilidad de nube de 60 % o más), sus sombras y la nieve o el hielo (SCL = 11). No saca bruma ni aerosoles.
def mascara_calidad(img):
    qa = img.select('SCL')
    return img.updateMask(qa.neq(11))
col = col.map(mascara_calidad)
col = col.scaleAndOffset()
# Calcula los índices espectrales. Para otro índice, cambiá el nombre en la lista.
col = col.spectralIndices(['NDVI', 'EVI'])
# Serie temporal: por período, la media de los píxeles de la zona, las escenas que la tocan (n_escenas, antes de la máscara de nubes) y el % de la zona con dato (pct_zona_con_dato). Para otros períodos, editá la lista.
periodos = [
    ('2021-06-01', '2022-01-01'),
    ('2022-01-01', '2023-01-01'),
    ('2023-01-01', '2023-03-01'),
]


def fila(ini, fin):
    sub = col.filterDate(ini, fin)
    n = sub.size()
    comp = sub.mean().select(['NDVI', 'EVI'])
    kw = dict(geometry=aoi, scale=10, maxPixels=1e9, tileScale=4)
    # pct_zona_con_dato = píxeles con dato tras la máscara / píxeles de la zona. Con poco porcentaje la media sale de una parte chica de la zona: no la compares con los períodos despejados.
    datos = ee.Dictionary(ee.Algorithms.If(n.gt(0), ee.Dictionary({
        'valores': comp.reduceRegion(reducer=ee.Reducer.mean(), **kw),
        'validos': comp.select('NDVI').reduceRegion(reducer=ee.Reducer.count(), **kw),
        'total': ee.Image.constant(1).clip(aoi).reduceRegion(reducer=ee.Reducer.count(), **kw),
    }), {}))
    valores = ee.Dictionary(datos.get('valores', {}))
    validos = ee.Number(ee.Dictionary(datos.get('validos', {})).get('NDVI', 0))
    total = ee.Number(ee.Dictionary(datos.get('total', {})).get('constant', 0))
    props = {'periodo_inicio': ini, 'periodo_fin': fin}
    props['NDVI_mean'] = ee.Algorithms.If(valores.contains('NDVI'), valores.get('NDVI'), None)
    props['EVI_mean'] = ee.Algorithms.If(valores.contains('EVI'), valores.get('EVI'), None)
    props['n_escenas'] = n   # escenas que tocan la zona, antes de la máscara de nubes
    props['pct_zona_con_dato'] = ee.Algorithms.If(total.gt(0), validos.divide(total).multiply(1000).round().divide(10), None)
    return ee.Feature(None, props)


serie = ee.FeatureCollection([fila(ini, fin) for ini, fin in periodos])
print(serie.getInfo())