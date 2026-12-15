// Generado con GEE Recipe Builder. Pegalo en https://code.earthengine.google.com y apretá Run.
// Receta: elevación y derivados de terreno (elevacion, pendiente),
// modelo digital SRTM (30 m). Salida: tabla por polígono.
// Modelo de superficie: incluye árboles y edificios; en zonas con bosque la pendiente se exagera en los bordes.

// Zona de estudio: el recuadro de coordenadas (GeoJSON, lon/lat). Para otra zona, reemplazá las coordenadas.
var aoi = ee.Geometry({"type": "Polygon", "coordinates": [[[-58.5, -34.6], [-58.4, -34.6], [-58.4, -34.5], [-58.5, -34.5], [-58.5, -34.6]]]});
// SRTM (30 m)
var dem = ee.Image('USGS/SRTMGL1_003').select('elevation');
dem = dem.rename('elevation');
// Derivados de terreno (ee.Terrain), con nombres de banda en español. Para otro derivado,
// editá la lista de bandas de select.
var terreno = ee.Terrain.products(dem)
  .select(['elevation', 'slope', 'aspect', 'hillshade'], ['elevacion', 'pendiente', 'orientacion', 'sombreado']);
var img = terreno.select(['elevacion', 'pendiente']).clip(aoi);
// Estadísticas (media, mínimo, máximo, desvío y cantidad de píxeles) por cada polígono.
var poligonos = ee.FeatureCollection({"type": "FeatureCollection", "features": [{"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [[[-58.5, -34.6], [-58.49, -34.6], [-58.49, -34.59], [-58.5, -34.59], [-58.5, -34.6]]]}, "properties": {"lote": "L1", "ha": 10.5}}, {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [[[-58.49, -34.6], [-58.48, -34.6], [-58.48, -34.59], [-58.49, -34.59], [-58.49, -34.6]]]}, "properties": {"lote": "L2", "ha": 11.5}}]});
var tabla = poligonos;
tabla = img.select('elevacion').reduceRegions({
  collection: tabla,
  reducer: ee.Reducer.mean()
      .combine({reducer2: ee.Reducer.min(), sharedInputs: true})
      .combine({reducer2: ee.Reducer.max(), sharedInputs: true})
      .combine({reducer2: ee.Reducer.stdDev(), sharedInputs: true})
      .combine({reducer2: ee.Reducer.count(), sharedInputs: true})
      .setOutputs(['elevacion_mean', 'elevacion_min', 'elevacion_max', 'elevacion_std', 'elevacion_n']),
  scale: 30
});
tabla = img.select('pendiente').reduceRegions({
  collection: tabla,
  reducer: ee.Reducer.mean()
      .combine({reducer2: ee.Reducer.min(), sharedInputs: true})
      .combine({reducer2: ee.Reducer.max(), sharedInputs: true})
      .combine({reducer2: ee.Reducer.stdDev(), sharedInputs: true})
      .combine({reducer2: ee.Reducer.count(), sharedInputs: true})
      .setOutputs(['pendiente_mean', 'pendiente_min', 'pendiente_max', 'pendiente_std', 'pendiente_n']),
  scale: 30
});
tabla = tabla.select(['lote', 'ha', 'elevacion_mean', 'elevacion_min', 'elevacion_max', 'elevacion_std', 'elevacion_n', 'pendiente_mean', 'pendiente_min', 'pendiente_max', 'pendiente_std', 'pendiente_n'], null, false);
// Muestra el resultado en el mapa. Para ver otra capa, cambiá el nombre de la banda;
// min y max fijan el rango de colores (son colores, no umbrales de severidad).
Map.centerObject(aoi);
Map.addLayer(img.select('elevacion'), {min: 0, max: 3000, palette: ['2E7D32', '8BC34A', 'F2E08A', 'C8A15A', '8D6E4B', '6D4C41', 'FFFFFF']}, 'elevacion');
// Salida: la tabla se imprime en la consola del Code Editor.
print(tabla);