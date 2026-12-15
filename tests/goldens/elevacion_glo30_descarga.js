// Generado con GEE Recipe Builder. Pegalo en https://code.earthengine.google.com y apretá Run.
// Receta: elevación y derivados de terreno (elevacion, pendiente, orientacion, sombreado),
// modelo digital Copernicus GLO-30 (30 m). Salida: descarga directa (GeoTIFF).
// Modelo de superficie: incluye árboles y edificios; en zonas con bosque la pendiente se exagera en los bordes.

// Zona de estudio: el recuadro de coordenadas (GeoJSON, lon/lat). Para otra zona, reemplazá las coordenadas.
var aoi = ee.Geometry({"type": "Polygon", "coordinates": [[[-58.5, -34.6], [-58.4, -34.6], [-58.4, -34.5], [-58.5, -34.5], [-58.5, -34.6]]]});
// Copernicus GLO-30 (30 m): mosaico de tiles sobre la zona de estudio
var tiles = ee.ImageCollection('COPERNICUS/DEM/GLO30_2024_1');
var dem = tiles.filterBounds(aoi).select('DEM').mosaic()
  .setDefaultProjection(tiles.first().select('DEM').projection());
dem = dem.rename('elevation');
// Derivados de terreno (ee.Terrain), con nombres de banda en español. Para otro derivado,
// editá la lista de bandas de select.
var terreno = ee.Terrain.products(dem)
  .select(['elevation', 'slope', 'aspect', 'hillshade'], ['elevacion', 'pendiente', 'orientacion', 'sombreado']);
// La orientación queda sin dato donde la pendiente es menor a 2° (zona plana: no tiene orientación).
terreno = terreno.addBands(terreno.select('orientacion').updateMask(terreno.select('pendiente').gte(2)), null, true);
var img = terreno.select(['elevacion', 'pendiente', 'orientacion', 'sombreado']).clip(aoi);
// Muestra el resultado en el mapa. Para ver otra capa, cambiá el nombre de la banda;
// min y max fijan el rango de colores (son colores, no umbrales de severidad).
Map.centerObject(aoi);
Map.addLayer(img.select('elevacion'), {min: 0, max: 3000, palette: ['2E7D32', '8BC34A', 'F2E08A', 'C8A15A', '8D6E4B', '6D4C41', 'FFFFFF']}, 'elevacion');
// Salida: link de descarga directa (GeoTIFF, hasta ~32 MB). Aparece en la consola; para
// una zona más grande usá la salida a Drive o subí la escala (más metros por píxel).
var url = img.select(['elevacion', 'pendiente', 'orientacion', 'sombreado']).getDownloadURL({scale: 30, region: aoi, format: 'GEO_TIFF'});
print(url);