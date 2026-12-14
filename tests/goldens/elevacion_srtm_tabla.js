var aoi = ee.Geometry({"type": "Polygon", "coordinates": [[[-58.5, -34.6], [-58.4, -34.6], [-58.4, -34.5], [-58.5, -34.5], [-58.5, -34.6]]]});
// SRTM (30 m)
var dem = ee.Image('USGS/SRTMGL1_003').select('elevation');
dem = dem.rename('elevation');
// Derivados de terreno (ee.Terrain), con nombres de banda en español
var terreno = ee.Terrain.products(dem)
  .select(['elevation', 'slope', 'aspect', 'hillshade'], ['elevacion', 'pendiente', 'orientacion', 'sombreado']);
var img = terreno.select(['elevacion', 'pendiente']).clip(aoi);
var poligonos = ee.FeatureCollection({"type": "FeatureCollection", "features": [{"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [[[-58.5, -34.6], [-58.49, -34.6], [-58.49, -34.59], [-58.5, -34.59], [-58.5, -34.6]]]}, "properties": {"lote": "L1", "ha": 10.5}}, {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [[[-58.49, -34.6], [-58.480000000000004, -34.6], [-58.480000000000004, -34.59], [-58.49, -34.59], [-58.49, -34.6]]]}, "properties": {"lote": "L2", "ha": 11.5}}]});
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
print(tabla);