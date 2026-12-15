# Generado con GEE Recipe Builder.
# Receta: NDVI con LANDSAT/LC08/C02/T1_L2, del 2023-01-01 al 2023-12-31.
# Composición: mediana; con máscara de nubes. Salida: descarga directa (GeoTIFF).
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
col = (ee.ImageCollection('LANDSAT/LC08/C02/T1_L2')
       .filterBounds(aoi)
       .filterDate('2023-01-01', '2023-12-31')
       # Descarta las escenas con más nubes que el umbral. Para ser más estricto, bajá el número.
       .filter(ee.Filter.lt('CLOUD_COVER', 30)))
# Máscara de nubes y sombras: deja sin dato los píxeles que el sensor marca como nube, sombra o (según el sensor) nieve. Convierte los valores crudos del sensor a reflectancia (o temperatura) real.
col = col.maskClouds()
# Qué saca esta máscara: Saca las nubes, los bordes de nube (nube dilatada), las sombras y la nieve, y los cirros en Landsat 8 y 9 (QA_PIXEL, bits 1 a 5). No saca bruma ni aerosoles.
def mascara_calidad(img):
    qa = img.select('QA_PIXEL')
    return img.updateMask(qa.bitwiseAnd(1 << 1).eq(0).And(qa.bitwiseAnd(1 << 2).eq(0)).And(qa.bitwiseAnd(1 << 3).eq(0)).And(qa.bitwiseAnd(1 << 4).eq(0)).And(qa.bitwiseAnd(1 << 5).eq(0)))
col = col.map(mascara_calidad)
col = col.scaleAndOffset()
# Calcula los índices espectrales. Para otro índice, cambiá el nombre en la lista.
col = col.spectralIndices(['NDVI'])
# Compone todas las imágenes del período en una sola. Para otro criterio, cambiá median() por mean(), max(), min() o sort('system:time_start').mosaic().
img = col.median().clip(aoi)
# Salida: link de descarga directa (GeoTIFF, hasta ~32 MB); pegalo en el navegador.
url = img.select('NDVI').getDownloadURL({'scale': 10, 'region': aoi, 'format': 'GEO_TIFF'})
print(url)

# Para ver el resultado en un mapa (opcional): pip install geemap, y luego
#   import geemap; m = geemap.Map(); m.centerObject(aoi); m.addLayer(img.select('NDVI'), {}, 'NDVI'); m