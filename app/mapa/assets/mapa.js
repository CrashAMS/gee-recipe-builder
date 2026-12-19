let map, bridge = null, capaAOI = null, capaBBox = null, capaPreview = null, controlLeyenda = null;
// Opacidad de la capa del preview (0–1). Default 0.85 = `_OPACIDAD_PREVIEW_DEFAULT` de
// ventana_principal.py; la cambia el slider vía setOpacidadPreview().
let opacidadPreview = 0.85;

function initMapa() {
  // worldCopyJump: al panear cruzando el antimeridiano el mapa salta a la copia principal,
  // así una zona dibujada no sale con longitudes fuera de ±180 (que el dominio rechaza).
  map = L.map('map', { worldCopyJump: true }).setView([-34.6, -58.4], 5);
  // Base satelital (Esri World Imagery, sin API key) por default; OSM queda como
  // alternativa para ver caminos y nombres de lugares.
  const satelital = L.tileLayer(
    'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
    { maxZoom: 19, attribution: 'Imágenes © Esri, Maxar, Earthstar Geographics' });
  const calles = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',
                             { maxZoom: 19, attribution: '© OpenStreetMap' });
  satelital.addTo(map);
  L.control.layers({ 'Satélite': satelital, 'Calles (OpenStreetMap)': calles }, null,
                   { position: 'topright' }).addTo(map);

  // Solo polígono y rectángulo para AOI (decisión #11)
  map.pm.addControls({
    position: 'topleft',
    drawPolygon: true, drawRectangle: true,
    drawMarker: false, drawPolyline: false, drawCircle: false,
    drawCircleMarker: false, drawText: false,
    editMode: true, dragMode: false, cutPolygon: false, removalMode: true,
  });

  map.on('pm:create', (e) => {
    if (capaAOI) map.removeLayer(capaAOI);   // una sola AOI viva (decisión #11)
    capaAOI = e.layer;
    emitirAOI(capaAOI);
    capaAOI.on('pm:edit', () => emitirAOI(capaAOI));  // re-emitir al editar vértices
  });
  map.on('pm:remove', () => { capaAOI = null; if (bridge) bridge.aoi_borrada(); });

  // Establecer canal (post-load; el bridge queda listo para los eventos)
  new QWebChannel(qt.webChannelTransport, (channel) => { bridge = channel.objects.bridge; });
}

function emitirAOI(layer) {
  const geometria = layer.toGeoJSON().geometry;   // extraer .geometry (DEC 5)
  if (bridge) bridge.polygon_drawn(JSON.stringify(geometria));
}

// ── Python→JS (via runJavaScript) ──
// Rectángulo del modo "Bounding box" (ingreso manual): capa aparte de la AOI dibujada.
function mostrarBBox(oeste, sur, este, norte) {
  if (!map) return;
  if (capaBBox) map.removeLayer(capaBBox);
  const limites = [[sur, oeste], [norte, este]];
  capaBBox = L.rectangle(limites, { color: '#3388ff', weight: 2, interactive: false }).addTo(map);
  map.fitBounds(limites, { maxZoom: 14 });
}
function limpiarBBox() {
  if (!map) return;
  if (capaBBox) { map.removeLayer(capaBBox); capaBBox = null; }
}
// Una sola imagen (data URL PNG) sobre los límites del AOI: zoom/paneo son locales, sin pedidos a EE.
// limites = [[sur, oeste], [norte, este]]
function cargarPreview(urlImagen, limites, vis) {
  if (!map) return;
  if (capaPreview) map.removeLayer(capaPreview);
  capaPreview = L.imageOverlay(urlImagen, limites, { opacity: opacidadPreview, interactive: false }).addTo(map);
  if (vis) mostrarLeyenda(vis); else limpiarLeyenda();
}
function limpiarPreview() {
  if (!map) return;
  if (capaPreview) { map.removeLayer(capaPreview); capaPreview = null; }
  limpiarLeyenda();
}
function setOpacidadPreview(porcentaje) {
  opacidadPreview = Math.max(0, Math.min(100, Number(porcentaje))) / 100;
  if (capaPreview) capaPreview.setOpacity(opacidadPreview);
}
// vis = {min, max, palette: [colores CSS ya normalizados en Python],
//        titulo?: string (banda), nota?: string, nota_aviso?: bool}
function mostrarLeyenda(vis) {
  if (!map) return;
  limpiarLeyenda();   // idempotente: una sola leyenda viva
  controlLeyenda = L.control({ position: 'bottomright' });
  controlLeyenda.onAdd = function () {
    const div = L.DomUtil.create('div', 'leyenda-preview');
    if (vis.titulo) {
      const titulo = L.DomUtil.create('div', 'leyenda-titulo', div);
      titulo.textContent = vis.titulo;
    }
    const colores = (vis.palette && vis.palette.length > 1) ? vis.palette : ['#ffffff', '#008000'];
    const barra = L.DomUtil.create('div', 'leyenda-barra', div);
    barra.style.background = 'linear-gradient(to right, ' + colores.join(', ') + ')';
    const etiquetas = L.DomUtil.create('div', 'leyenda-etiquetas', div);
    const fmt = (v) => String(Number(Number(v).toFixed(3)));
    etiquetas.innerHTML = '<span>' + fmt(vis.min) + '</span><span>' + fmt(vis.max) + '</span>';
    if (vis.nota) {
      const nota = L.DomUtil.create('div', vis.nota_aviso ? 'leyenda-nota aviso' : 'leyenda-nota', div);
      nota.textContent = vis.nota;
    }
    L.DomEvent.disableClickPropagation(div);
    return div;
  };
  controlLeyenda.addTo(map);
}
function limpiarLeyenda() {
  if (controlLeyenda) { controlLeyenda.remove(); controlLeyenda = null; }
}

document.addEventListener('DOMContentLoaded', initMapa);
