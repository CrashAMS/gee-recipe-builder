# gee-recipe-builder

> Desktop app that builds Google Earth Engine recipes from a guided form and generates the script for you (JavaScript or Python).
> The interface and the documentation are in Spanish.

**gee-recipe-builder** es una app de escritorio que arma una receta completa de
**Google Earth Engine** a partir de un formulario guiado: índice espectral →
sensor → zona de estudio → fechas → máscara de nubes → composición → salida.
Siempre te muestra el script generado (JavaScript **o** Python, a elección) y,
si querés, lo ejecuta por vos.

Earth Engine es muy potente, pero casi todo está detrás de código. Esta
herramienta busca abrirlo a quienes saben *qué* quieren medir pero no *cómo*
escribirlo: agrónomos, ecólogos, biólogos, estudiantes, cualquiera que trabaje
con teledetección.

> **Estado:** versión temprana, hecha por una sola persona. El flujo principal
> funciona de punta a punta, pero todavía falta camino (ver [Estado](#estado)).

![Demo: elegir un índice, dibujar la zona, ver la vista previa y pasar el script a Python](docs/demo.gif)

![Vista previa de NDVI sobre campos al este de Pergamino (Sentinel-2, dic 2023 – ene 2024)](docs/screenshot.png)

![Serie temporal mensual de NDVI para la misma zona (jul 2023 – jun 2024)](docs/screenshot-serie.png)

## Dos niveles de uso

1. **Sin cuenta de Earth Engine.** Armás la receta en el formulario y te llevás
   el script comentado, en JavaScript o Python, para pegarlo en el
   [Code Editor](https://code.earthengine.google.com/) o correrlo vos.
2. **Con cuenta de Earth Engine y un proyecto de Google Cloud.** Además, la app
   ejecuta la receta por vos: vista previa en el mapa, descarga de GeoTIFF,
   export a Drive, serie temporal y tabla por polígono.

Para ser honestos: para obtener un resultado real (una imagen, un número) hace
falta una cuenta de Earth Engine en algún lado; el Code Editor también la pide.
Sin cuenta, la app sirve para armar la receta, entender qué hace cada paso y
copiar el script.

## Qué hace

- **Primero el índice** — elegís un índice espectral y la app te dice qué
  sensores lo soportan (según las bandas que necesita el índice y las que
  ofrece cada sensor).
- **Cualquier índice del catálogo** — usa el catálogo vendorizado de
  [awesome-spectral-indices](https://github.com/awesome-spectral-indices/awesome-spectral-indices),
  incluidos los índices con kernel (kNDVI, kEVI, …).
- **Cualquier sensor óptico** soportado por [eemont](https://github.com/davemlz/eemont)
  (familias Sentinel-2, Landsat 4–9 y MODIS).
- **Encontrar índices rápido** — búsqueda por sigla o nombre, filtro por área de
  aplicación y combinación de varios índices en una misma receta (una salida
  multibanda).
- **Modo elevación** — receta de DEM (Copernicus GLO-30 o SRTM, 30 m) con
  elevación, pendiente, orientación y sombreado como bandas; sin fechas ni
  máscara de nubes.
- **Zona de estudio flexible** — cargás un shapefile (`.shp`/`.zip`) o un
  GeoJSON, la dibujás en el mapa o escribís un rectángulo. Los archivos
  proyectados o mal formados se detectan al cargar, con un mensaje claro.
- **Tres productos** — una imagen compuesta, una **serie temporal** (media
  o mediana de la zona por período, con gráfico y exportación a CSV) o una **tabla de
  estadísticas por polígono** (CSV local o Drive).
- **Comparación antes / después** — comparás dos períodos (por ejemplo, antes y
  después de un incendio) y obtenés cada índice en ambos más la diferencia
  (dNBR con la convención estándar de severidad de quemado), con una paleta
  divergente centrada en 0.
- **Vista previa legible** — paletas con estiramiento por percentiles, leyenda
  con el rango real de valores, control manual de rango y opacidad, y mapa base
  satelital.
- **Sin sorpresas antes de ejecutar** — estimación del tamaño (píxeles/MB, con
  sugerencia de usar Drive si la descarga directa sería muy grande), conteo de
  escenas y un error temprano y accionable cuando el rango de fechas no tiene
  imágenes utilizables.
- **Visor de script en vivo** — el JavaScript/Python generado se actualiza
  mientras armás la receta, con un selector entre los dos lenguajes. Lo copiás
  al Code Editor o dejás que la app lo ejecute.
- **Ejecución por vos** (nivel 2) — descarga síncrona de un `.tif` real al
  disco, export asíncrono a Google Drive / Cloud Storage, o una capa de vista
  previa sobre el mapa interactivo integrado.

### Vista previa y cuota de cómputo

La vista previa **no es en vivo**: se actualiza a mano con el botón
**«Actualizar vista previa»**. Cada actualización usa cómputo de tu cuota de
Earth Engine (más con períodos largos o áreas grandes), así que se puede
**desactivar** con la casilla «Vista previa»; desactivada, no hace ninguna
llamada a Earth Engine.

En el menú del proyecto (el chip de Earth Engine del encabezado) hay un
**contador aproximado de cómputo del mes** y un acceso a la página de cuotas de
Earth Engine en Google Cloud. Tras cada actualización de la vista previa se
muestra además el cómputo aproximado de esa vez. Los valores son estimaciones,
no la facturación oficial.

## Estado

| Capacidad | Estado |
|---|---|
| Núcleo de dominio (resolución índice→sensor, lectura de zonas, compilación de recetas a JS/Python) | Hecho, con tests que no tocan GEE |
| Autenticación con GEE y descarga síncrona de `.tif` | Funciona de punta a punta |
| Interfaz Qt (formulario index-first + visor de script) | Funcional |
| Mapa interactivo (dibujo de zona + vista previa manual del índice) | Hecho |
| Export asíncrono a Google Drive / Cloud Storage | Hecho |
| Recetas multi-índice, serie temporal, estadísticas por polígono | Hecho |
| Recetas de elevación (GLO-30 / SRTM, pendiente, orientación, sombreado) | Hecho (imagen y tabla por polígono) |
| Comparación antes / después (dos períodos, diferencia por índice, vista previa divergente) | Hecho |
| Tema oscuro, visor de script con colores, leyenda del mapa | Hecho |
| Contador aproximado de cómputo y acceso a cuotas | Hecho |

La traducción central «intención → script» está cubierta por tests *golden* que
no necesitan conexión a GEE ni internet, así que corren en cualquier lado.

## Descarga

La forma más rápida de probarla en Windows, sin instalar Python:

1. Entrá a [Releases](https://github.com/CrashAMS/gee-recipe-builder/releases)
   y bajá el `.zip` de Windows (pesa ~300 MB comprimido).
2. Descomprimí **la carpeta entera** donde quieras.
3. Abrí `gee-recipe-builder.exe`.

Windows SmartScreen va a avisar en el primer arranque, porque el ejecutable no
está firmado.

La app no se actualiza sola. Al abrirla consulta el último release publicado en
GitHub y, si hay uno más nuevo, muestra un aviso arriba con el link de descarga:
bajás el zip nuevo y reemplazás la carpeta. La consulta no envía ningún dato tuyo.

## Requisitos

- Python **3.11+** (solo para la instalación con Python)
- Para ejecutar recetas (nivel 2): una cuenta de **Google Earth Engine** y un
  proyecto de Google Cloud con la API de Earth Engine habilitada
  ([registrarse](https://earthengine.google.com/)). Para solo armar y copiar el
  script no hace falta.

## Instalación con Python (alternativa)

```bash
git clone https://github.com/CrashAMS/gee-recipe-builder.git
cd gee-recipe-builder
pip install -e .
```

## Ejecutar

```bash
python -m app
```

En el primer arranque, la app te guía por la autenticación de Earth Engine
(OAuth en el navegador) y te pide el id de tu proyecto de Cloud.

## Ejecutable de Windows (build propio)

Si preferís generar vos el ejecutable, podés armar una app de Windows
autónoma, sin intérprete ni `pip install` en la máquina de destino:

```bash
powershell -ExecutionPolicy Bypass -File packaging\build.ps1 -Zip
```

Eso produce `dist\gee-recipe-builder\gee-recipe-builder.exe`. Con doble clic se
ejecuta. El flag `-Zip` además escribe `dist\gee-recipe-builder-win64.zip`,
listo para pasárselo a otra persona: lo descomprime donde quiera y abre el `.exe`.

Notas:

- **Distribuí la carpeta entera, no solo el `.exe`.** Es un build *onedir* de
  PyInstaller: el ejecutable necesita la carpeta `_internal\` que está al lado.
  Es a propósito: el mapa interactivo corre sobre QtWebEngine, y un build de un
  solo archivo volvería a extraer ~500 MB de Chromium en cada arranque.
- **Tamaño:** ~750 MB descomprimido en ~1.340 archivos, casi todo Qt/Chromium. El
  spec poda lo que los hooks meten y la app nunca lee (módulos QML, traducciones
  de Qt, copias offline de las APIs de Google): menos archivos que el antivirus
  escanea en la primera apertura.
- **Pantalla de carga:** el `.exe` muestra un splash apenas se abre y lo cierra
  cuando aparece la ventana. La imagen sale de `packaging/generar_splash.py`.
- **La autenticación de Earth Engine no cambia.** El build no incluye
  credenciales; el primer arranque hace el flujo OAuth en el navegador y guarda
  el resultado en tu perfil de usuario, igual que con `python -m app`.
- **Smoke test del binario** — verifica que el bundle congelado pueda cargar el
  catálogo de índices, los recursos del mapa y el stack de GDAL:
  ```bash
  dist\gee-recipe-builder\gee-recipe-builder.exe --smoke
  ```
  Imprime (y escribe en `grb-smoke.log`) `SMOKE OK`, con código de salida 0.
- **Si el `.exe` se cierra sin mensaje,** reconstruilo con una consola asociada
  para ver el traceback: `packaging\build.ps1 -Console`.
- Windows SmartScreen avisa en el primer arranque: el binario no está firmado.

## Correr los tests

```bash
pip install -e ".[dev]"
pytest tests/
```

Los tests de dominio corren sin conexión: no hace falta cuenta de GEE.

## Cómo está hecho

`gee-recipe-builder` es a propósito una **capa delgada** sobre librerías
open source maduras; no reimplementa matemática de teledetección. Se apoya en:

- [earthengine-api](https://github.com/google/earthengine-api) — el cliente oficial de GEE
- [eemont](https://github.com/davemlz/eemont) — índices espectrales, máscara de nubes, escalado
- [ee_extra](https://github.com/r-earthengine/ee_extra) — despacho por sensor/plataforma
- [awesome-spectral-indices](https://github.com/awesome-spectral-indices/awesome-spectral-indices) — el catálogo de índices
- [PySide6](https://doc.qt.io/qtforpython/) — la interfaz de escritorio
- [GeoPandas](https://geopandas.org/) / [Shapely](https://shapely.readthedocs.io/) — lectura de zonas de estudio

La estructura separa una **capa de dominio pura** (`app/dominio/`, sin runtime
de GEE ni red) de la **integración con GEE** (`app/gee/`), la **interfaz**
(`app/ui/`) y el **mapa interactivo** (`app/mapa/`).

## Contribuir

Es un proyecto joven y el feedback se agradece mucho: abrí un issue si
encontrás un error, si te falta un sensor o índice que todavía no está
conectado, o si tenés una idea. Si querés aportar código, abrí primero un issue
para alinear el alcance.

## Licencia

[MIT](LICENSE) © Álvaro Morales
