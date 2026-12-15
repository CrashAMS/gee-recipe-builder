// Generado con GEE Recipe Builder. Pegalo en https://code.earthengine.google.com y apretá Run.
// Receta: NDVI, MNDWI con COPERNICUS/S2_SR_HARMONIZED, comparación antes (2023-01-01 al 2023-02-01) y después (2023-03-01 al 2023-04-01).
// Composición: mediana; con máscara de nubes. Salida: exportación a Google Drive.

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
// Colección de imágenes de la zona. Las fechas se filtran dentro de armarPeriodo, una vez por período.
var base = ee.ImageCollection('COPERNICUS/S2_SR_HARMONIZED')
  .filterBounds(aoi);
// Arma la imagen de un período (fechas, nubes, máscara, escala, índices y composición). Se usa dos veces: antes y después.
function armarPeriodo(inicio, fin) {
  var col = base.filterDate(inicio, fin);  // Para otro período, cambiá las fechas de las dos llamadas de más abajo.
  var n = col.size();
  print('Imágenes en', inicio, '→', fin, n);
  n.evaluate(function(v){ if (v === 0) { print('ERROR: no hay imágenes entre ' + inicio + ' y ' + fin + '. Ampliá las fechas, la zona o el umbral de nubes.'); } });
  // Máscara de nubes y sombras: deja sin dato los píxeles que el sensor marca como nube, sombra o (según el sensor) nieve.
  // Saca las nubes (probabilidad de nube de 60 % o más), sus sombras y la nieve o el hielo (SCL = 11). No saca bruma ni aerosoles.
  col = maskS2clouds(col);
  // Convierte los valores crudos del sensor a reflectancia (o temperatura) real.
  col = col.map(escalarS2);
  // Calcula los índices espectrales. Para otro índice, cambiá el nombre en la lista.
  col = col.map(function(img){
    return spectral.computeIndex(img, ['NDVI', 'MNDWI'], {'G': img.select('B3'), 'N': img.select('B8'), 'R': img.select('B4'), 'S1': img.select('B11')});
  });
  // Compone todas las imágenes del período en una sola. Para otro criterio, cambiá median() por mean(), max(), min() o sort('system:time_start').mosaic().
  return col.median().clip(aoi);
}
// Período antes: 2023-01-01 al 2023-02-01 (la fecha final no se incluye).
var antes = armarPeriodo('2023-01-01', '2023-02-01');
// Período después: 2023-03-01 al 2023-04-01.
var despues = armarPeriodo('2023-03-01', '2023-04-01');
// Compara los dos períodos: por cada índice, la imagen de antes, la de después y su diferencia.
// dNDVI = NDVI_despues - NDVI_antes (positivo = el índice subió)
// dMNDWI = MNDWI_despues - MNDWI_antes (positivo = el índice subió)
var img = ee.Image.cat([
  antes.select('NDVI').rename('NDVI_antes'),
  despues.select('NDVI').rename('NDVI_despues'),
  despues.select('NDVI').subtract(antes.select('NDVI')).rename('dNDVI'),
  antes.select('MNDWI').rename('MNDWI_antes'),
  despues.select('MNDWI').rename('MNDWI_despues'),
  despues.select('MNDWI').subtract(antes.select('MNDWI')).rename('dMNDWI')
]);
// Muestra la diferencia del primer índice: blanco = sin cambio. Las capas de antes y después
// quedan apagadas; encendelas desde Layers para compararlas. Para ver otro índice, cambiá el nombre de la banda.
Map.centerObject(aoi);
Map.addLayer(antes.select('NDVI'), {min: 0, max: 1, palette: ['FFFFFF', 'CE7E45', 'FCD163', '66A000', '207401', '056201', '011301']}, 'NDVI antes', false);
Map.addLayer(despues.select('NDVI'), {min: 0, max: 1, palette: ['FFFFFF', 'CE7E45', 'FCD163', '66A000', '207401', '056201', '011301']}, 'NDVI después', false);
Map.addLayer(img.select('dNDVI'), {min: -0.5, max: 0.5, palette: ['B2182B', 'F7F7F7', '1A9850']}, 'dNDVI');
// Salida: crea una tarea de exportación a Google Drive. Después de Run, andá a la
// pestaña Tasks (arriba a la derecha) y apretá Run en la tarea.
Export.image.toDrive({image: img.select(['NDVI_antes', 'NDVI_despues', 'dNDVI', 'MNDWI_antes', 'MNDWI_despues', 'dMNDWI']), region: aoi, scale: 10, description: 'comparacion_NDVI-MNDWI'});