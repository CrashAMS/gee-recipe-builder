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
# Serie temporal: un valor medio por período dentro de la zona. Para otros períodos, editá la lista.
periodos = [
    ('2021-06-01', '2022-01-01'),
    ('2022-01-01', '2023-01-01'),
    ('2023-01-01', '2023-03-01'),
]


def fila(ini, fin):
    sub = col.filterDate(ini, fin)
    n = sub.size()
    medias = ee.Dictionary(ee.Algorithms.If(n.gt(0), sub.mean().select(['NDVI', 'EVI']).reduceRegion(
        reducer=ee.Reducer.mean(), geometry=aoi, scale=10, maxPixels=1e9), {}))
    props = {'periodo_inicio': ini, 'periodo_fin': fin}
    props['NDVI_mean'] = ee.Algorithms.If(medias.contains('NDVI'), medias.get('NDVI'), None)
    props['EVI_mean'] = ee.Algorithms.If(medias.contains('EVI'), medias.get('EVI'), None)
    props['n_imagenes'] = n
    return ee.Feature(None, props)


serie = ee.FeatureCollection([fila(ini, fin) for ini, fin in periodos])
print(serie.getInfo())