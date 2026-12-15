// Generado con GEE Recipe Builder. Pegalo en https://code.earthengine.google.com y apretá Run.
// Receta: NDVI, EVI con COPERNICUS/S2_SR_HARMONIZED, del 2023-01-01 al 2023-12-31.
// Composición: mediana; con máscara de nubes. Salida: tabla por polígono.

// Biblioteca pública de índices espectrales (spectral); no hay que instalar nada.
var spectral = require('users/dmlmont/spectral:spectral');
// Función de máscara de nubes y sombras (se aplica más abajo).
function maskS2clouds(col){
  var s2Clouds = ee.ImageCollection('COPERNICUS/S2_CLOUD_PROBABILITY');
  var fil = ee.Filter.equals({leftField: 'system:index', rightField: 'system:index'});
  col = ee.ImageCollection(ee.Join.saveFirst('cloud_mask').apply(col, s2Clouds, fil));
  return col.map(function(img){
    var clouds = ee.Image(img.get('cloud_mask')).select('probability');
    img = img.addBands(clouds.gte(60).rename('CLOUD_MASK'));
    var notWater = img.select('SCL').neq(6);
    var darkPixels = img.select('B8').lt(0.15 * 1e4).multiply(notWater);
    var shadowAzimuth = ee.Number(90).subtract(ee.Number(img.get('MEAN_SOLAR_AZIMUTH_ANGLE')));
    var cloudProjection = img.select('CLOUD_MASK')
      .directionalDistanceTransform(shadowAzimuth, 100)
      .reproject({crs: img.select(0).projection(), scale: 10})
      .select('distance').mask();
    img = img.addBands(cloudProjection.multiply(darkPixels).rename('SHADOW_MASK'));
    var isCloudShadow = img.select('CLOUD_MASK').add(img.select('SHADOW_MASK')).gt(0)
      .focalMin(20, 'circle', 'meters').focalMax(50, 'circle', 'meters')
      .rename('CLOUD_SHADOW_MASK');
    var nieve = img.select('SCL').eq(11);
    return img.addBands(isCloudShadow).updateMask(isCloudShadow.not().and(nieve.not()));
  });
}
// Función que pasa los valores crudos a reflectancia/temperatura real.
function escalarS2(img){var b=['B1','B2','B3','B4','B5','B6','B7','B8','B8A','B9','B11','B12'];return img.addBands(img.select(b).multiply(0.0001),null,true);}
// Zona de estudio: el recuadro de coordenadas (GeoJSON, lon/lat). Para otra zona, reemplazá las coordenadas.
var aoi = ee.Geometry({"type": "Polygon", "coordinates": [[[-58.5, -34.6], [-58.4, -34.6], [-58.4, -34.5], [-58.5, -34.5], [-58.5, -34.6]]]});
// Colección de imágenes y período. Para otro período, cambiá las fechas de filterDate.
var col = ee.ImageCollection('COPERNICUS/S2_SR_HARMONIZED')
  .filterBounds(aoi)
  .filterDate('2023-01-01', '2023-12-31');
// Máscara de nubes y sombras: deja sin dato los píxeles que el sensor marca como nube, sombra o (según el sensor) nieve.
// Saca las nubes (probabilidad de nube de 60 % o más), sus sombras y la nieve o el hielo (SCL = 11). No saca bruma ni aerosoles.
col = maskS2clouds(col);
// Convierte los valores crudos del sensor a reflectancia (o temperatura) real.
col = col.map(escalarS2);
// Calcula los índices espectrales. Para otro índice, cambiá el nombre en la lista.
col = col.map(function(img){
  return spectral.computeIndex(img, ['NDVI', 'EVI'], {'B': img.select('B2'), 'N': img.select('B8'), 'R': img.select('B4')});
});
// Compone todas las imágenes del período en una sola. Para otro criterio, cambiá median() por mean(), max(), min() o sort('system:time_start').mosaic().
var img = col.median().clip(aoi);
// Estadísticas (media, mínimo, máximo, desvío y cantidad de píxeles) por cada polígono.
var poligonos = ee.FeatureCollection({"type": "FeatureCollection", "features": [{"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [[[-58.5, -34.6], [-58.49, -34.6], [-58.49, -34.59], [-58.5, -34.59], [-58.5, -34.6]]]}, "properties": {"lote": "L1", "ha": 10.5}}, {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [[[-58.49, -34.6], [-58.48, -34.6], [-58.48, -34.59], [-58.49, -34.59], [-58.49, -34.6]]]}, "properties": {"lote": "L2", "ha": 11.5}}]});
var tabla = poligonos;
tabla = img.select('NDVI').reduceRegions({
  collection: tabla,
  reducer: ee.Reducer.mean()
      .combine({reducer2: ee.Reducer.min(), sharedInputs: true})
      .combine({reducer2: ee.Reducer.max(), sharedInputs: true})
      .combine({reducer2: ee.Reducer.stdDev(), sharedInputs: true})
      .combine({reducer2: ee.Reducer.count(), sharedInputs: true})
      .setOutputs(['NDVI_mean', 'NDVI_min', 'NDVI_max', 'NDVI_std', 'NDVI_n']),
  scale: 10
});
tabla = img.select('EVI').reduceRegions({
  collection: tabla,
  reducer: ee.Reducer.mean()
      .combine({reducer2: ee.Reducer.min(), sharedInputs: true})
      .combine({reducer2: ee.Reducer.max(), sharedInputs: true})
      .combine({reducer2: ee.Reducer.stdDev(), sharedInputs: true})
      .combine({reducer2: ee.Reducer.count(), sharedInputs: true})
      .setOutputs(['EVI_mean', 'EVI_min', 'EVI_max', 'EVI_std', 'EVI_n']),
  scale: 10
});
tabla = tabla.select(['lote', 'ha', 'NDVI_mean', 'NDVI_min', 'NDVI_max', 'NDVI_std', 'NDVI_n', 'EVI_mean', 'EVI_min', 'EVI_max', 'EVI_std', 'EVI_n'], null, false);
// Muestra el resultado en el mapa. Para ver otro índice, cambiá el nombre de la banda;
// min y max fijan el rango de colores (son colores, no umbrales de severidad).
Map.centerObject(aoi);
Map.addLayer(img.select('NDVI'), {min: 0, max: 1, palette: ['FFFFFF', 'CE7E45', 'FCD163', '66A000', '207401', '056201', '011301']}, 'NDVI');
// Salida: crea una tarea de exportación (CSV a Drive). Después de Run, andá a la
// pestaña Tasks y apretá Run en la tarea.
Export.table.toDrive({collection: tabla, description: 'tabla_NDVI-EVI', fileFormat: 'CSV', selectors: ['lote', 'ha', 'NDVI_mean', 'NDVI_min', 'NDVI_max', 'NDVI_std', 'NDVI_n', 'EVI_mean', 'EVI_min', 'EVI_max', 'EVI_std', 'EVI_n']});