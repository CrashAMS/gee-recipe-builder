# Generado con GEE Recipe Builder.
# Receta: elevación y derivados de terreno (elevacion, pendiente, orientacion, sombreado),
# modelo digital Copernicus GLO-30 (30 m). Salida: descarga directa (GeoTIFF).
# Modelo de superficie: incluye árboles y edificios; en zonas con bosque la pendiente se exagera en los bordes.
#
# Antes de correrlo, una sola vez:
#   pip install earthengine-api
#   descomentá ee.Authenticate() la primera vez (abre el navegador para iniciar sesión)
# Necesitás un proyecto de Google Cloud con la API de Earth Engine habilitada
# (https://console.cloud.google.com/earth-engine); su ID va en ee.Initialize.
import ee

# ee.Authenticate()  # descomentala solo la primera vez
ee.Initialize(project="TU-PROYECTO-DE-CLOUD")  # reemplazá por el ID de tu proyecto de Cloud

# Zona de estudio: el recuadro de coordenadas (GeoJSON, lon/lat). Para otra zona, reemplazá las coordenadas.
aoi = ee.Geometry({'type': 'Polygon', 'coordinates': [[[-58.5, -34.6], [-58.4, -34.6], [-58.4, -34.5], [-58.5, -34.5], [-58.5, -34.6]]]})
# Copernicus GLO-30 (30 m): mosaico de tiles sobre la zona de estudio
tiles = ee.ImageCollection('COPERNICUS/DEM/GLO30_2024_1')
dem = (tiles.filterBounds(aoi).select('DEM').mosaic()
       .setDefaultProjection(tiles.first().select('DEM').projection()))
dem = dem.rename('elevation')
# Derivados de terreno (ee.Terrain), con nombres de banda en español. Para otro derivado,
# editá la lista de bandas de select.
terreno = (ee.Terrain.products(dem)
           .select(['elevation', 'slope', 'aspect', 'hillshade'], ['elevacion', 'pendiente', 'orientacion', 'sombreado']))
# La orientación queda sin dato donde la pendiente es menor a 2° (zona plana: no tiene orientación).
terreno = terreno.addBands(terreno.select('orientacion').updateMask(terreno.select('pendiente').gte(2)), None, True)
img = terreno.select(['elevacion', 'pendiente', 'orientacion', 'sombreado']).clip(aoi)
# Salida: link de descarga directa (GeoTIFF, hasta ~32 MB); pegalo en el navegador.
url = img.select(['elevacion', 'pendiente', 'orientacion', 'sombreado']).getDownloadURL({'scale': 30, 'region': aoi, 'format': 'GEO_TIFF'})
print(url)

# Para ver el resultado en un mapa (opcional): pip install geemap, y luego
#   import geemap; m = geemap.Map(); m.centerObject(aoi); m.addLayer(img.select('elevacion'), {}, 'elevacion'); m