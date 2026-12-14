# Generado con GEE Recipe Builder.
# Receta: NBR con COPERNICUS/S2_SR_HARMONIZED, comparación antes (2023-01-01 al 2023-02-01) y después (2023-03-01 al 2023-04-01).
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
# Colección de imágenes de la zona. Las fechas se filtran dentro de armar_periodo, una vez por período.
base = (ee.ImageCollection('COPERNICUS/S2_SR_HARMONIZED')
        .filterBounds(aoi))

# Arma la imagen de un período (fechas, nubes, máscara, escala, índices y composición). Se usa dos veces: antes y después.
def armar_periodo(inicio, fin):
    col = base.filterDate(inicio, fin)  # para otro período, cambiá las fechas de las dos llamadas de más abajo
    # Máscara de nubes y sombras: deja sin dato los píxeles nublados. Convierte los valores crudos del sensor a reflectancia (o temperatura) real.
    col = col.maskClouds().scaleAndOffset()
    # Calcula los índices espectrales. Para otro índice, cambiá el nombre en la lista.
    col = col.spectralIndices(['NBR'])
    # Compone todas las imágenes del período en una sola. Para otro criterio, cambiá median() por mean(), max(), min() o mosaic().
    return col.median().clip(aoi)

# Período antes: 2023-01-01 al 2023-02-01 (la fecha final no se incluye).
antes = armar_periodo('2023-01-01', '2023-02-01')
# Período después: 2023-03-01 al 2023-04-01.
despues = armar_periodo('2023-03-01', '2023-04-01')

# Compara los dos períodos: por cada índice, la imagen de antes, la de después y su diferencia.
# dNBR = NBR_antes - NBR_despues (convención del dNBR para quemado: positivo = más quemado; Key y Benson, 2006)
img = ee.Image.cat([
    antes.select('NBR').rename('NBR_antes'),
    despues.select('NBR').rename('NBR_despues'),
    antes.select('NBR').subtract(despues.select('NBR')).rename('dNBR'),
])
# Salida: link de descarga directa (GeoTIFF, hasta ~32 MB); pegalo en el navegador.
url = img.select(['NBR_antes', 'NBR_despues', 'dNBR']).getDownloadURL({'scale': 10, 'region': aoi, 'format': 'GEO_TIFF'})
print(url)

# Para ver el resultado en un mapa (opcional): pip install geemap, y luego
#   import geemap; m = geemap.Map(); m.centerObject(aoi); m.addLayer(img.select('dNBR'), {}, 'dNBR'); m