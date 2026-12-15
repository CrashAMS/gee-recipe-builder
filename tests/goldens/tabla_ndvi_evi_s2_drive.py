# Generado con GEE Recipe Builder.
# Receta: NDVI, EVI con COPERNICUS/S2_SR_HARMONIZED, del 2023-01-01 al 2023-12-31.
# Composición: mediana; con máscara de nubes. Salida: tabla por polígono.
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
       .filterDate('2023-01-01', '2023-12-31'))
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
# Compone todas las imágenes del período en una sola. Para otro criterio, cambiá median() por mean(), max(), min() o sort('system:time_start').mosaic().
img = col.median().clip(aoi)
# Estadísticas (media, mínimo, máximo, desvío y cantidad de píxeles) por cada polígono.
poligonos = ee.FeatureCollection({'type': 'FeatureCollection', 'features': [{'type': 'Feature', 'geometry': {'type': 'Polygon', 'coordinates': [[[-58.5, -34.6], [-58.49, -34.6], [-58.49, -34.59], [-58.5, -34.59], [-58.5, -34.6]]]}, 'properties': {'lote': 'L1', 'ha': 10.5}}, {'type': 'Feature', 'geometry': {'type': 'Polygon', 'coordinates': [[[-58.49, -34.6], [-58.48, -34.6], [-58.48, -34.59], [-58.49, -34.59], [-58.49, -34.6]]]}, 'properties': {'lote': 'L2', 'ha': 11.5}}]})
tabla = poligonos
tabla = img.select('NDVI').reduceRegions(
    collection=tabla,
    reducer=(ee.Reducer.mean()
             .combine(ee.Reducer.min(), sharedInputs=True)
             .combine(ee.Reducer.max(), sharedInputs=True)
             .combine(ee.Reducer.stdDev(), sharedInputs=True)
             .combine(ee.Reducer.count(), sharedInputs=True)
             .setOutputs(['NDVI_mean', 'NDVI_min', 'NDVI_max', 'NDVI_std', 'NDVI_n'])),
    scale=10)
tabla = img.select('EVI').reduceRegions(
    collection=tabla,
    reducer=(ee.Reducer.mean()
             .combine(ee.Reducer.min(), sharedInputs=True)
             .combine(ee.Reducer.max(), sharedInputs=True)
             .combine(ee.Reducer.stdDev(), sharedInputs=True)
             .combine(ee.Reducer.count(), sharedInputs=True)
             .setOutputs(['EVI_mean', 'EVI_min', 'EVI_max', 'EVI_std', 'EVI_n'])),
    scale=10)
tabla = tabla.select(['lote', 'ha', 'NDVI_mean', 'NDVI_min', 'NDVI_max', 'NDVI_std', 'NDVI_n', 'EVI_mean', 'EVI_min', 'EVI_max', 'EVI_std', 'EVI_n'], None, False)
# Salida: exporta un CSV a Google Drive (avance en https://code.earthengine.google.com, Tasks).
task = ee.batch.Export.table.toDrive(collection=tabla, description='tabla_NDVI-EVI', fileFormat='CSV', selectors=['lote', 'ha', 'NDVI_mean', 'NDVI_min', 'NDVI_max', 'NDVI_std', 'NDVI_n', 'EVI_mean', 'EVI_min', 'EVI_max', 'EVI_std', 'EVI_n'])
task.start()