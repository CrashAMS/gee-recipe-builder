# Generado con GEE Recipe Builder.
# Receta: NDVI, MNDWI con COPERNICUS/S2_SR_HARMONIZED, comparación antes (2023-01-01 al 2023-02-01) y después (2023-03-01 al 2023-04-01).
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
# Colección de imágenes de la zona. Las fechas se filtran dentro de armar_periodo, una vez por período.
base = (ee.ImageCollection('COPERNICUS/S2_SR_HARMONIZED')
        .filterBounds(aoi))

# Arma la imagen de un período (fechas, nubes, máscara, escala, índices y composición). Se usa dos veces: antes y después.
def armar_periodo(inicio, fin):
    col = base.filterDate(inicio, fin)  # para otro período, cambiá las fechas de las dos llamadas de más abajo
    n = col.size().getInfo()
    print('Imágenes entre', inicio, 'y', fin, ':', n)
    if n == 0:
        raise ValueError(f'No hay imágenes entre {inicio} y {fin}: ampliá las fechas, la zona o el umbral de nubes.')
    # Máscara de nubes y sombras: deja sin dato los píxeles que el sensor marca como nube, sombra o (según el sensor) nieve. Convierte los valores crudos del sensor a reflectancia (o temperatura) real.
    col = col.maskClouds()
    # Qué saca esta máscara: Saca las nubes (probabilidad de nube de 60 % o más), sus sombras y la nieve o el hielo (SCL = 11). No saca bruma ni aerosoles.
    def mascara_calidad(img):
        qa = img.select('SCL')
        return img.updateMask(qa.neq(11))
    col = col.map(mascara_calidad)
    col = col.scaleAndOffset()
    # Calcula los índices espectrales. Para otro índice, cambiá el nombre en la lista.
    col = col.spectralIndices(['NDVI', 'MNDWI'])
    # Compone todas las imágenes del período en una sola. Para otro criterio, cambiá median() por mean(), max(), min() o sort('system:time_start').mosaic().
    return col.median().clip(aoi)

# Período antes: 2023-01-01 al 2023-02-01 (la fecha final no se incluye).
antes = armar_periodo('2023-01-01', '2023-02-01')
# Período después: 2023-03-01 al 2023-04-01.
despues = armar_periodo('2023-03-01', '2023-04-01')

# Compara los dos períodos: por cada índice, la imagen de antes, la de después y su diferencia.
# dNDVI = NDVI_despues - NDVI_antes (positivo = el índice subió)
# dMNDWI = MNDWI_despues - MNDWI_antes (positivo = el índice subió)
img = ee.Image.cat([
    antes.select('NDVI').rename('NDVI_antes'),
    despues.select('NDVI').rename('NDVI_despues'),
    despues.select('NDVI').subtract(antes.select('NDVI')).rename('dNDVI'),
    antes.select('MNDWI').rename('MNDWI_antes'),
    despues.select('MNDWI').rename('MNDWI_despues'),
    despues.select('MNDWI').subtract(antes.select('MNDWI')).rename('dMNDWI'),
])
# Salida: exportación a Google Drive; el avance se ve en https://code.earthengine.google.com (Tasks).
task = ee.batch.Export.image.toDrive(image=img.select(['NDVI_antes', 'NDVI_despues', 'dNDVI', 'MNDWI_antes', 'MNDWI_despues', 'dMNDWI']), region=aoi, scale=10, description='comparacion_NDVI-MNDWI')
task.start()

# Para ver el resultado en un mapa (opcional): pip install geemap, y luego
#   import geemap; m = geemap.Map(); m.centerObject(aoi); m.addLayer(img.select('dNDVI'), {}, 'dNDVI'); m