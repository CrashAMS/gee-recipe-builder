// Generado con GEE Recipe Builder. Pegalo en https://code.earthengine.google.com y apretá Run.
// Receta: NBR con COPERNICUS/S2_SR_HARMONIZED, comparación antes (2023-01-01 al 2023-02-01) y después (2023-03-01 al 2023-04-01).
// Composición: mediana; con máscara de nubes. Salida: descarga directa (GeoTIFF).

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
    return spectral.computeIndex(img, ['NBR'], {'N': img.select('B8'), 'S2': img.select('B12')});
  });
  // Compone todas las imágenes del período en una sola. Para otro criterio, cambiá median() por mean(), max(), min() o sort('system:time_start').mosaic().
  return col.median().clip(aoi);
}
// Período antes: 2023-01-01 al 2023-02-01 (la fecha final no se incluye).
var antes = armarPeriodo('2023-01-01', '2023-02-01');
// Período después: 2023-03-01 al 2023-04-01.
var despues = armarPeriodo('2023-03-01', '2023-04-01');
// Compara los dos períodos: por cada índice, la imagen de antes, la de después y su diferencia.
// dNBR = NBR_antes - NBR_despues (convención del dNBR para quemado: positivo = más quemado; Key y Benson, 2006)
var img = ee.Image.cat([
  antes.select('NBR').rename('NBR_antes'),
  despues.select('NBR').rename('NBR_despues'),
  antes.select('NBR').subtract(despues.select('NBR')).rename('dNBR')
]);
// Muestra la diferencia del primer índice: blanco = sin cambio. Las capas de antes y después
// quedan apagadas; encendelas desde Layers para compararlas. Para ver otro índice, cambiá el nombre de la banda.
// dNBR = NBR antes - NBR después, con rango fijo -0,5 a 0,9 (no se ajusta a tu zona).
// Clases USGS/FIREMON (Key y Benson, 2006): < −0,25 rebrote alto · −0,25 a −0,10 rebrote bajo · −0,10 a 0,10 sin quemar · 0,10 a 0,27 severidad baja · 0,27 a 0,44 moderada-baja · 0,44 a 0,66 moderada-alta · > 0,66 alta.
// Las tablas publicadas suelen usar dNBR×1000; calibrado en bosques de EE. UU., validá con campo.
Map.centerObject(aoi);
Map.addLayer(antes.select('NBR'), {min: -0.5, max: 1, palette: ['3B0F0A', '8C2D04', 'D98C3F', 'F6E7A0', 'A6D96A', '41AB5D', '006D2C']}, 'NBR antes', false);
Map.addLayer(despues.select('NBR'), {min: -0.5, max: 1, palette: ['3B0F0A', '8C2D04', 'D98C3F', 'F6E7A0', 'A6D96A', '41AB5D', '006D2C']}, 'NBR después', false);
Map.addLayer(img.select('dNBR'), {min: -0.5, max: 0.9, palette: ['1A9850', '46AB71', '72BE93', '9FD1B4', 'CBE4D6', 'F7F7F7', 'EBE1DC', 'DFCAC1', 'D3B4A6', 'C79D8B', 'BC8770', 'B07055', 'A45A3A', '98431F', '8C2D04']}, 'dNBR');
// Salida: link de descarga directa (GeoTIFF, hasta ~32 MB). Aparece en la consola; para
// una zona más grande usá la salida a Drive o subí la escala (más metros por píxel).
var url = img.select(['NBR_antes', 'NBR_despues', 'dNBR']).getDownloadURL({scale: 10, region: aoi, format: 'GEO_TIFF'});
print(url);