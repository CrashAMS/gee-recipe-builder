# Generado con GEE Recipe Builder.
# Receta: elevación y derivados de terreno (elevacion, pendiente),
# modelo digital SRTM (30 m). Salida: tabla por polígono.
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
# SRTM (30 m)
dem = ee.Image('USGS/SRTMGL1_003').select('elevation')
dem = dem.rename('elevation')
# Derivados de terreno (ee.Terrain), con nombres de banda en español. Para otro derivado,
# editá la lista de bandas de select.
terreno = (ee.Terrain.products(dem)
           .select(['elevation', 'slope', 'aspect', 'hillshade'], ['elevacion', 'pendiente', 'orientacion', 'sombreado']))
img = terreno.select(['elevacion', 'pendiente']).clip(aoi)
# Estadísticas (media, mínimo, máximo, desvío y cantidad de píxeles) por cada polígono.
poligonos = ee.FeatureCollection({'type': 'FeatureCollection', 'features': [{'type': 'Feature', 'geometry': {'type': 'Polygon', 'coordinates': [[[-58.5, -34.6], [-58.49, -34.6], [-58.49, -34.59], [-58.5, -34.59], [-58.5, -34.6]]]}, 'properties': {'lote': 'L1', 'ha': 10.5}}, {'type': 'Feature', 'geometry': {'type': 'Polygon', 'coordinates': [[[-58.49, -34.6], [-58.48, -34.6], [-58.48, -34.59], [-58.49, -34.59], [-58.49, -34.6]]]}, 'properties': {'lote': 'L2', 'ha': 11.5}}]})
tabla = poligonos
tabla = img.select('elevacion').reduceRegions(
    collection=tabla,
    reducer=(ee.Reducer.mean()
             .combine(ee.Reducer.min(), sharedInputs=True)
             .combine(ee.Reducer.max(), sharedInputs=True)
             .combine(ee.Reducer.stdDev(), sharedInputs=True)
             .combine(ee.Reducer.count(), sharedInputs=True)
             .setOutputs(['elevacion_mean', 'elevacion_min', 'elevacion_max', 'elevacion_std', 'elevacion_n'])),
    scale=30)
tabla = img.select('pendiente').reduceRegions(
    collection=tabla,
    reducer=(ee.Reducer.mean()
             .combine(ee.Reducer.min(), sharedInputs=True)
             .combine(ee.Reducer.max(), sharedInputs=True)
             .combine(ee.Reducer.stdDev(), sharedInputs=True)
             .combine(ee.Reducer.count(), sharedInputs=True)
             .setOutputs(['pendiente_mean', 'pendiente_min', 'pendiente_max', 'pendiente_std', 'pendiente_n'])),
    scale=30)
tabla = tabla.select(['lote', 'ha', 'elevacion_mean', 'elevacion_min', 'elevacion_max', 'elevacion_std', 'elevacion_n', 'pendiente_mean', 'pendiente_min', 'pendiente_max', 'pendiente_std', 'pendiente_n'], None, False)
# Salida: la tabla se imprime en pantalla.
print(tabla.getInfo())