// Generado con GEE Recipe Builder. Pegalo en https://code.earthengine.google.com y apretá Run.
// Receta: NDVI, EVI con COPERNICUS/S2_SR_HARMONIZED, del 2021-06-01 al 2023-03-01.
// Composición: media; con máscara de nubes. Salida: serie temporal (tabla y gráfico).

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
  .filterDate('2021-06-01', '2023-03-01')
  .filter(ee.Filter.lt('CLOUDY_PIXEL_PERCENTAGE', 30));  // Descarta las escenas con más nubes que el umbral. Para ser más estricto, bajá el número.
// Máscara de nubes y sombras: deja sin dato los píxeles que el sensor marca como nube, sombra o (según el sensor) nieve.
// Saca las nubes (probabilidad de nube de 60 % o más), sus sombras y la nieve o el hielo (SCL = 11). No saca bruma ni aerosoles.
col = maskS2clouds(col);
// Convierte los valores crudos del sensor a reflectancia (o temperatura) real.
col = col.map(escalarS2);
// Calcula los índices espectrales. Para otro índice, cambiá el nombre en la lista.
col = col.map(function(img){
  return spectral.computeIndex(img, ['NDVI', 'EVI'], {'B': img.select('B2'), 'N': img.select('B8'), 'R': img.select('B4')});
});
// Serie temporal: por período, la media de los píxeles de la zona, las escenas que la tocan (n_escenas, antes de la máscara de nubes) y el % de la zona con dato (pct_zona_con_dato). Para otros períodos, editá la lista.
var periodos = [
  ['2021-06-01', '2022-01-01'],
  ['2022-01-01', '2023-01-01'],
  ['2023-01-01', '2023-03-01']
];
var serie = ee.FeatureCollection(periodos.map(function(p){
  var sub = col.filterDate(p[0], p[1]);
  var n = sub.size();
  var comp = sub.mean().select(['NDVI', 'EVI']);
  // pct_zona_con_dato = píxeles con dato tras la máscara / píxeles de la zona. Con poco porcentaje la media sale de una parte chica de la zona: no la compares con los períodos despejados.
  var datos = ee.Dictionary(ee.Algorithms.If(n.gt(0), ee.Dictionary({
    valores: comp.reduceRegion({reducer: ee.Reducer.mean(), geometry: aoi, scale: 10, maxPixels: 1e9, tileScale: 4}),
    validos: comp.select('NDVI').reduceRegion({reducer: ee.Reducer.count(), geometry: aoi, scale: 10, maxPixels: 1e9, tileScale: 4}),
    total: ee.Image.constant(1).clip(aoi).reduceRegion({reducer: ee.Reducer.count(), geometry: aoi, scale: 10, maxPixels: 1e9, tileScale: 4})
  }), {}));
  var valores = ee.Dictionary(datos.get('valores', {}));
  var validos = ee.Number(ee.Dictionary(datos.get('validos', {})).get('NDVI', 0));
  var total = ee.Number(ee.Dictionary(datos.get('total', {})).get('constant', 0));
  var props = {periodo_inicio: p[0], periodo_fin: p[1]};
  props['NDVI_mean'] = ee.Algorithms.If(valores.contains('NDVI'), valores.get('NDVI'), null);
  props['EVI_mean'] = ee.Algorithms.If(valores.contains('EVI'), valores.get('EVI'), null);
  props.n_escenas = n;   // escenas que tocan la zona, antes de la máscara de nubes
  props.pct_zona_con_dato = ee.Algorithms.If(total.gt(0), validos.divide(total).multiply(1000).round().divide(10), null);
  return ee.Feature(null, props);
}));
print(serie);
print(ui.Chart.feature.byFeature(serie, 'periodo_inicio', ['NDVI_mean', 'EVI_mean']));
// Muestra el resultado en el mapa. Para ver otro índice, cambiá el nombre de la banda;
// min y max fijan el rango de colores (son colores, no umbrales de severidad).
Map.centerObject(aoi);
Map.addLayer(col.mean().select('NDVI'), {min: 0, max: 1, palette: ['FFFFFF', 'CE7E45', 'FCD163', '66A000', '207401', '056201', '011301']}, 'NDVI');