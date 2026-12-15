// Generado con GEE Recipe Builder. Pegalo en https://code.earthengine.google.com y apretá Run.
// Receta: NDVI con MODIS/061/MOD09GA, del 2023-01-01 al 2023-12-31.
// Composición: mediana; con máscara de nubes. Salida: descarga directa (GeoTIFF).

// Biblioteca pública de índices espectrales (spectral); no hay que instalar nada.
var spectral = require('users/dmlmont/spectral:spectral');
// Función de máscara de nubes y sombras (se aplica más abajo).
function maskModisGA(img){var qa=img.select('state_1km');var m=qa.bitwiseAnd(3).eq(0).and(qa.bitwiseAnd(1<<2).eq(0)).and(qa.rightShift(8).bitwiseAnd(3).lte(1));return img.updateMask(m);}
// Función que pasa los valores crudos a reflectancia/temperatura real.
function escalarModisGA(img){var b=['sur_refl_b01','sur_refl_b02','sur_refl_b03','sur_refl_b04','sur_refl_b06','sur_refl_b07'];return img.addBands(img.select(b).multiply(0.0001),null,true);}
// Zona de estudio: el recuadro de coordenadas (GeoJSON, lon/lat). Para otra zona, reemplazá las coordenadas.
var aoi = ee.Geometry({"type": "Polygon", "coordinates": [[[-58.5, -34.6], [-58.4, -34.6], [-58.4, -34.5], [-58.5, -34.5], [-58.5, -34.6]]]});
// Colección de imágenes y período. Para otro período, cambiá las fechas de filterDate.
var col = ee.ImageCollection('MODIS/061/MOD09GA')
  .filterBounds(aoi)
  .filterDate('2023-01-01', '2023-12-31');
// Máscara de nubes y sombras: deja sin dato los píxeles que el sensor marca como nube, sombra o (según el sensor) nieve.
// Saca las nubes (también las mixtas), las sombras y los cirros de nivel medio o alto (estado de calidad del producto). No saca nieve.
col = col.map(maskModisGA);
// Convierte los valores crudos del sensor a reflectancia (o temperatura) real.
col = col.map(escalarModisGA);
// Calcula los índices espectrales. Para otro índice, cambiá el nombre en la lista.
col = col.map(function(img){
  return spectral.computeIndex(img, ['NDVI'], {'N': img.select('sur_refl_b02'), 'R': img.select('sur_refl_b01')});
});
// Compone todas las imágenes del período en una sola. Para otro criterio, cambiá median() por mean(), max(), min() o sort('system:time_start').mosaic().
var img = col.median().clip(aoi);
// Muestra el resultado en el mapa. Para ver otro índice, cambiá el nombre de la banda;
// min y max fijan el rango de colores (son colores, no umbrales de severidad).
Map.centerObject(aoi);
Map.addLayer(img.select('NDVI'), {min: 0, max: 1, palette: ['FFFFFF', 'CE7E45', 'FCD163', '66A000', '207401', '056201', '011301']}, 'NDVI');
// Salida: link de descarga directa (GeoTIFF, hasta ~32 MB). Aparece en la consola; para
// una zona más grande usá la salida a Drive o subí la escala (más metros por píxel).
var url = img.select('NDVI').getDownloadURL({scale: 10, region: aoi, format: 'GEO_TIFF'});
print(url);