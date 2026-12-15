// Generado con GEE Recipe Builder. Pegalo en https://code.earthengine.google.com y apretá Run.
// Receta: kNDVI con COPERNICUS/S2_SR_HARMONIZED, del 2023-01-01 al 2023-12-31.
// Composición: mediana; sin máscara de nubes. Salida: vista previa en el mapa.

// Biblioteca pública de índices espectrales (spectral); no hay que instalar nada.
var spectral = require('users/dmlmont/spectral:spectral');
// Función que pasa los valores crudos a reflectancia/temperatura real.
function escalarS2(img){var b=['B1','B2','B3','B4','B5','B6','B7','B8','B8A','B9','B11','B12'];return img.addBands(img.select(b).multiply(0.0001),null,true);}
// Zona de estudio: el recuadro de coordenadas (GeoJSON, lon/lat). Para otra zona, reemplazá las coordenadas.
var aoi = ee.Geometry({"type": "Polygon", "coordinates": [[[-58.5, -34.6], [-58.4, -34.6], [-58.4, -34.5], [-58.5, -34.5], [-58.5, -34.6]]]});
// Colección de imágenes y período. Para otro período, cambiá las fechas de filterDate.
var col = ee.ImageCollection('COPERNICUS/S2_SR_HARMONIZED')
  .filterBounds(aoi)
  .filterDate('2023-01-01', '2023-12-31');
// Convierte los valores crudos del sensor a reflectancia (o temperatura) real.
col = col.map(escalarS2);
// Calcula los índices espectrales. Para otro índice, cambiá el nombre en la lista.
col = col.map(function(img){
  // kNDVI = tanh(NDVI²): la forma cerrada de Camps-Valls et al. (2021) con sigma = 0.5*(N+R).
  img = img.addBands(img.expression('tanh(((N - R) / (N + R)) ** 2)', {N: img.select('B8'), R: img.select('B4')}).rename('kNDVI'));
  return img;
});
// Compone todas las imágenes del período en una sola. Para otro criterio, cambiá median() por mean(), max(), min() o sort('system:time_start').mosaic().
var img = col.median().clip(aoi);
// Muestra el resultado en el mapa. Para ver otro índice, cambiá el nombre de la banda;
// min y max fijan el rango de colores (son colores, no umbrales de severidad).
Map.centerObject(aoi);
Map.addLayer(img.select('kNDVI'), {min: -1, max: 1, palette: ['440154', '3B528B', '21908C', '5DC863', 'FDE725']}, 'kNDVI');