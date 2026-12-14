# Generado con GEE Recipe Builder.
# Receta: NDVI, EVI, NDWI con COPERNICUS/S2_SR_HARMONIZED, del 2023-01-01 al 2023-12-31.
# Composición: mediana; con máscara de nubes. Salida: exportación a Google Drive.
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
# Máscara de nubes y sombras: deja sin dato los píxeles nublados. Convierte los valores crudos del sensor a reflectancia (o temperatura) real.
col = col.maskClouds().scaleAndOffset()
# Calcula los índices espectrales. Para otro índice, cambiá el nombre en la lista.
col = col.spectralIndices(['NDVI', 'EVI', 'NDWI'], g=2.6)
# Compone todas las imágenes del período en una sola. Para otro criterio, cambiá median() por mean(), max(), min() o mosaic().
img = col.median().clip(aoi)
# Salida: exportación a Google Drive; el avance se ve en https://code.earthengine.google.com (Tasks).
task = ee.batch.Export.image.toDrive(image=img.select(['NDVI', 'EVI', 'NDWI']), region=aoi, scale=10, description='NDVI-EVI-NDWI')
task.start()

# Para ver el resultado en un mapa (opcional): pip install geemap, y luego
#   import geemap; m = geemap.Map(); m.centerObject(aoi); m.addLayer(img.select('NDVI'), {}, 'NDVI'); m