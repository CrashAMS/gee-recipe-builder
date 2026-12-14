# Generado con GEE Recipe Builder.
# Receta: NDVI con COPERNICUS/S2_SR_HARMONIZED, del 2023-01-01 al 2023-04-01.
# Composición: mediana; con máscara de nubes. Salida: serie temporal (tabla y gráfico).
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
       .filterDate('2023-01-01', '2023-04-01'))
# Máscara de nubes y sombras: deja sin dato los píxeles nublados. Convierte los valores crudos del sensor a reflectancia (o temperatura) real.
col = col.maskClouds().scaleAndOffset()
# Calcula los índices espectrales. Para otro índice, cambiá el nombre en la lista.
col = col.spectralIndices(['NDVI'])
# Serie temporal: un valor medio por período dentro de la zona. Para otros períodos, editá la lista.
periodos = [
    ('2023-01-01', '2023-02-01'),
    ('2023-02-01', '2023-03-01'),
    ('2023-03-01', '2023-04-01'),
]


def fila(ini, fin):
    sub = col.filterDate(ini, fin)
    n = sub.size()
    medias = ee.Dictionary(ee.Algorithms.If(n.gt(0), sub.median().select(['NDVI']).reduceRegion(
        reducer=ee.Reducer.mean(), geometry=aoi, scale=10, maxPixels=1e9), {}))
    props = {'periodo_inicio': ini, 'periodo_fin': fin}
    props['NDVI_mean'] = ee.Algorithms.If(medias.contains('NDVI'), medias.get('NDVI'), None)
    props['n_imagenes'] = n
    return ee.Feature(None, props)


serie = ee.FeatureCollection([fila(ini, fin) for ini, fin in periodos])
print(serie.getInfo())