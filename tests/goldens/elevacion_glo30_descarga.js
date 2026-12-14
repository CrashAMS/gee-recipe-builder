var aoi = ee.Geometry({"type": "Polygon", "coordinates": [[[-58.5, -34.6], [-58.4, -34.6], [-58.4, -34.5], [-58.5, -34.5], [-58.5, -34.6]]]});
// Copernicus GLO-30 (30 m): mosaico de tiles sobre el AOI
var tiles = ee.ImageCollection('COPERNICUS/DEM/GLO30_2024_1');
var dem = tiles.filterBounds(aoi).select('DEM').mosaic()
  .setDefaultProjection(tiles.first().select('DEM').projection());
dem = dem.rename('elevation');
// Derivados de terreno (ee.Terrain), con nombres de banda en español
var terreno = ee.Terrain.products(dem)
  .select(['elevation', 'slope', 'aspect', 'hillshade'], ['elevacion', 'pendiente', 'orientacion', 'sombreado']);
var img = terreno.select(['elevacion', 'pendiente', 'orientacion', 'sombreado']).clip(aoi);
var url = img.select(['elevacion', 'pendiente', 'orientacion', 'sombreado']).getDownloadURL({scale: 30, region: aoi, format: 'GEO_TIFF'});
print(url);