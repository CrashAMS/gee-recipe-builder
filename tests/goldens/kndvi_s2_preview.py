# Generado con GEE Recipe Builder.
# Receta: kNDVI con COPERNICUS/S2_SR_HARMONIZED, del 2023-01-01 al 2023-12-31.
# Composición: mediana; sin máscara de nubes. Salida: vista previa en el mapa.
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
# Convierte los valores crudos del sensor a reflectancia (o temperatura) real.
col = col.scaleAndOffset()
# Calcula los índices espectrales. Para otro índice, cambiá el nombre en la lista.
# kNDVI: tanh(NDVI²), la forma cerrada de Camps-Valls et al. (2021) con sigma = 0.5*(N+R)
col = col.map(lambda img: img.addBands(
    img.expression('tanh(((N - R) / (N + R)) ** 2)', {'N': img.select('B8'), 'R': img.select('B4')}).rename('kNDVI')))
# Compone todas las imágenes del período en una sola. Para otro criterio, cambiá median() por mean(), max(), min() o sort('system:time_start').mosaic().
img = col.median().clip(aoi)
# Salida: vista previa. img.select('kNDVI').getMapId(vis_params) -> tile URL

# Para ver el resultado en un mapa (opcional): pip install geemap, y luego
#   import geemap; m = geemap.Map(); m.centerObject(aoi); m.addLayer(img.select('kNDVI'), {}, 'kNDVI'); m