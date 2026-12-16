# GeoNoXT deployment changelog

## 2026-12-16 — Contenido asociado de 3D Tiles (#80)

El ZIP conservaba únicamente el JSON principal y las solicitudes relativas de
contenido devolvían 404. El parche `geonode-3dtiles-storage-content.patch`
se aplica después de `geonode-3dtiles-dataset-creation.patch` sobre la versión
GeoNode fijada en el lock. El módulo del overlay guarda los archivos referenciados
mediante Django Storage con sus nombres relativos. Rechaza referencias locales
fuera del directorio de subida. Se incluyen pruebas de contenido anidado y
recorrido de directorios. Pendiente validar una subida nueva en Cloud Run.

## 2026-12-16 — Miniaturas mediante la API común de almacenamiento

La revisión del historial encontró que `01145e6` intentó reconstruir claves
desde rutas y URLs antiguas, y que `thumb_size` aún consultaba el filesystem
cuando no encontraba el objeto. También se obtenía el nombre del thumbnail desde
la URL pública, que ahora identifica una ruta de la API.

Los parches de entrega y consumidores usan `StorageRef("media", clave)` y
`storage_access` para escribir, leer, comprobar y borrar. `thumbnail_path` es el
campo heredado de GeoNode que guarda la clave relativa devuelta por Django
Storage; nunca se abre como archivo del sistema. La configuración del alias
elige GCS en Cloud Run o `FileSystemStorage` en una VM. La URL pública se resuelve
por recurso y comprueba permisos. La regeneración solo informa éxito si cambió
la clave persistida. Los errores conservan la miniatura anterior.

La codificación de imágenes usa memoria y convierte transparencias a RGB antes
de guardar JPEG. Las referencias antiguas que no sean claves válidas requieren
regeneración; no se reinterpretan como rutas físicas. Pendiente verificar la
regeneración autenticada en Cloud Run después de integrar y desplegar.

## 2026-12-16 — Thumbnail delivery through Django Storage

Cloud Run logs for revision `geonoxt-dev-geonode-20c13bf4-b2cfcb` showed
thumbnail generation failing when `GoogleCloudStorage.url()` tried to sign a
URL using workload identity credentials, which have no private key. GeoNode
caught that failure, deleted its Thumbnail link, and the manager still reported
success; the old stored object could therefore remain while the API claimed it
had regenerated.

The maintained patch `geonode-thumbnail-storage-delivery.patch` uses the same
permission-checked GeoNoXT URL for both local `FileSystemStorage` and remote
Django storage, while the file bytes continue through the configured `media`
storage alias. Storage or image errors now propagate, the previous link remains
intact on failure, and the endpoint checks the persisted URL and object path
before returning success. The patch is ordered immediately after
`geonode-cloud-overlay.patch`, targets the GeoNode source selected by
`deployments/cloud-run/overlays/geonode-cloud-runtime/environment.lock.json`,
and adds API regressions proving thumbnail delivery does not call storage URL
signing. It remains to build, deploy, and verify on Cloud Run.

## 2026-12-15 — Release pin para corregir thumbnails en Cloud Run

Después de integrar la PR #42 (`3cfbdf72960864c813e103960a9cc4a3d9a80bb8`),
se alinea `environment.lock.json` para que los perfiles local y Cloud Run
construyan la misma fuente y usen la misma etiqueta GeoNoXT. La imagen se construyó localmente desde el contexto materializado y se publicó
en `us-central1-docker.pkg.dev/geonoxt-dev-1/geonoxt-dev-images/geonoxt`
con digest `sha256:e8b8ea7a7db63d2d5de627a5ba01d9e4609c20973a2569998eb3d19e73fd734a`.
El digest queda fijado en ambos perfiles. Antes del despliegue se volverá a
verificar el lock, el contexto materializado y el plan completo de OpenTofu.

## 2026-12-16 — Normalización de rutas heredadas de thumbnails

**Sustituido:** la entrega actual usa claves de Django Storage y elimina esta
normalización de rutas. Véase la entrada «Miniaturas mediante la API común de
almacenamiento».

La nueva revisión Cloud Run `geonoxt-dev-geonode-197533fa-b2cfcb` confirmó
que algunos recursos devolvían HTTP 500 en
`/api/v2/resources/<id>/thumbnail`: `StorageRef` rechazaba el valor histórico
de `thumbnail_path` como ruta insegura. Las URLs directas a objetos existentes
en `/uploaded/thumbs/...` sí respondían 200, por lo que regenerar el thumbnail
no corregía las filas que conservaban una URL o prefijo legado.

La vista ahora resuelve esas referencias al objeto relativo bajo el directorio
configurado `THUMBNAIL_LOCATION`, elimina prefijos de URL/ruta antiguos y
separadores repetidos, y convierte referencias inválidas o con `..` en 404.
La lectura sigue usando el alias Django Storage `media` y conserva la
autorización `view_resourcebase`. Se añaden regresiones para URLs históricas y
traversal. Pendiente: Actions, nuevo build local con lock verificado, despliegue
por OpenTofu y comprobación autenticada de todos los thumbnails.

## 2026-12-16 — Procedencia del build con miniaturas GCS

Tras integrar el PR #40 (`4b3f1989c41adddd8ace359ee0425c67c1bbcb7d`), se fija
ese commit como overlay GeoNoXT junto con la base `802bc75b` y GeoServer Cloud
`f7a4286`. La etiqueta `cloudrun-802bc75-f7a4286-4b3f198-20261216` se
sincroniza entre perfiles local y Cloud Run; el manifiesto
`sha256:a9f9949f1b54ab4ca88299e6211f99316cccada022770638fdc28f70ba6b9e19`
se fija en ambos y Cloud Run lo consume por digest. El lock verifier comprueba
la igualdad de tag/digest y que la procedencia del overlay sea ancestro del
checkout. El build y sus seis pruebas de almacenamiento pasaron antes de
publicar la imagen en Artifact Registry.

## 2026-12-15 — Miniaturas de medios en Cloud Run

La revisión `geonoxt-dev-geonode-ac778dda-b2cfcb` devolvió 404 para las rutas
`/uploaded/thumbs/...jpg` aunque los objetos correspondientes existían en el
bucket `geonoxt-dev-1-geonoxt-dev-data`, bajo `uploaded/`. La vista protegida
buscaba esos objetos solo en `MEDIA_ROOT` local, que Cloud Run no monta. Se
cambia la lectura a través del alias Django Storage `media`, conservando la
comprobación de permisos por recurso y la caché privada. La captura también
mostró `/api/v2/resources/5/thumbnail`, ruta que no existe en la fuente
GeoNode fijada; se añade como alias de compatibilidad, con la misma
autorización. Las pruebas cubren esta ruta, lectura por storage, denegación de
recursos privados y objeto ausente; aplican al overlay GeoNoXT sobre la fuente
fijada en el lock. El test local no pudo ejecutarse en esta máquina porque no
hay `pytest` instalado; debe pasar en Actions antes de desplegar esta
corrección.

## 2026-12-15 — Arranque de Django y registro de PostgreSQL

El arranque en Cloud Run falló porque el parche Taskferry añadía
`django.contrib.postgres` a una base que ya lo registra. Se retira ese parche
obsoleto del orden de materialización y se elimina su archivo. El verificador
comprueba que el contexto final registre la aplicación una sola vez. La prueba
de arranque también detectó que el backend GCS carecía de sus bindings. Se
añade el cliente oficial google-cloud-storage 3.18.1 mediante un parche
ordenado después de los parches de dependencias existentes.

La prueba WSGI detectó que faltaba el directorio de estáticos de Cloud Run.
El parche de Dockerfile ejecuta collectstatic durante el build y el perfil
sirve los archivos comprimidos de WhiteNoise sin reescribir manifiestos.
El backend con manifiesto falló al resolver un sourcemap de underscore
ausente en la distribución. Se conservan intactos los assets de MapStore.

## 2026-12-15 — Resolución de Django y MapStore

El wheel fijado declara Django <5.3 y el proyecto requiere Django 6.1.3.
Se instala el wheel desde el parche del Dockerfile con --no-deps y se retira
la dependencia duplicada de pyproject. El verificador comprueba la referencia
y el modo de instalación en el contexto materializado.

## 2026-12-15 — MapStore en la imagen Cloud Run

Se actualiza el parche del Dockerfile para que la instalación posterior a
pyproject use el mismo wheel y SHA-256 del lock. El verificador comprueba ambas
referencias en el contexto materializado para impedir que el build instale
una versión anterior.

## 2026-12-15 — Procedencia de Cloud Run y MapStore

Se añade el lock de release en deployments/cloud-run/overlays y un verificador
para el contexto materializado. El perfil local de ejemplo y Cloud Run fijan
GeoServer Cloud 3517e317 (Actions 49404532276). ACL conserva el digest de la
revisión activa 00042-ngl: ese build no publica ACL. El wheel publicado de
MapStore 4410f320 se incorpora mediante un parche de dependencias porque el
parche anterior eliminaba esa dependencia. No se modifica el cliente.

La revisión activa agrupa nueve contenedores con maxScale=2 y concurrencia 4.
La suma de límites por instancia es 7,5 CPU y 8 GiB. Los pools pgconfig suman
15 y ACL usa 4 conexiones: hasta 38 conexiones por dos instancias, o 57 por
tres, antes de contar otros clientes. Cloud SQL tiene max_connections=160.
La evidencia consultada no justifica ampliar PostgreSQL. Separar servicios
requiere el root y estado OpenTofu originales y revisar el plan completo;
este cambio no modifica infraestructura ni demuestra comportamiento en runtime.


## 2026-12-14 — Publicación verificada de GeoTIFF como COG

El parche mantenido `geonode-cog-publication.patch` se aplica después de
`geonode-taskferry-upload-harvesting.patch` al GeoNode incluido en GeoNoXT
`cn-vg` (`3d1916d7aa6a0d0a64c082382e7257417f3dffe5`). Para los raster de GCS,
el overlay convierte con el driver COG de GDAL, comprueba
`IMAGE_STRUCTURE:LAYOUT=COG` antes de reemplazar el objeto durable y publica una
tienda COG con GeoServer. Al terminar de crear el asset, repunta la tienda al
objeto persistente; los reemplazos eliminan metadatos GeoServer sin purgar el
archivo de almacenamiento de Django. Los raster en almacenamiento local
conservan su flujo GeoTIFF.

El cambio actualiza también los hunks de empaquetado y Taskferry que habían
quedado anclados a contextos anteriores: el materializador ahora aplica todos
los parches al HEAD indicado. La materialización del contexto pasó localmente;
las pruebas unitarias y de GDAL requieren el entorno de GeoNode y aún deben
ejecutarse en CI/runtime antes del despliegue. El target de este parche es el
GeoNode archivado desde el HEAD de GeoNoXT, no un checkout upstream modificado.

## 2026-12-03 — Visor de datasets y acceso anónimo

MapStore `b50a79f11` (Actions `47067360516`) separa la comprobación de
permisos del inicio del editor de estilos. También recupera el catálogo si
vuelve a un callback OIDC obsoleto. Se desplegó el wheel oficial, verificado
por SHA-256, en `geonoxt-dev-geonode-mapstoreb50a79f` con el 100 % del tráfico.

`NOXT_MAPSTORE_OIDC_REQUIRE_LOGIN` controla si el catálogo inicia el login
interactivo. En Cloud Run de desarrollo la variable queda ausente. Un navegador
sin sesión mostró los cuatro recursos públicos y abrió el dataset
`prueba_ex_1` desde el catálogo sin el error de recursión. Las escrituras
GeoServer siguen exigiendo un Bearer válido en el cliente.

## 2026-12-03 — SLDService y MapStore en Cloud Run de desarrollo

GeoServer Cloud `1d23162e4` (Actions `47054757145`) aplicó el parche Maven
de `veogeo/` y publicó la imagen REST. Se importó el manifiesto AMD64 por
digest y se cambió solo el contenedor `restconfig`. La revisión
`geonoxt-dev-geoserver-rest1d23162` recibe el 100 % del tráfico. La revisión
candidata devolvió `capabilities` con la cuenta REST de GeoNode. WFS devolvió
un elemento de `prueba_ex_1` antes y después de activar la revisión.

MapStore `6c50c6768` (Actions `47027596428`) quedó fijado por SHA-256 en el
overlay de dependencias de GeoNode. El build normal recopila sus archivos
estáticos dentro de la imagen para WhiteNoise. La revisión
`geonoxt-dev-geonode-mapstore6c50c67` recibe el 100 % del tráfico.
El catálogo público identifica ese commit y el fragmento JavaScript
`2000.30b34cffda0f6873.chunk.js` responde 200 y coincide con el wheel.
Queda pendiente verificar el guardado desde el editor con una sesión de GeoNode.

## 2026-12-02 — Editor de estilos por GSXT en Cloud Run

El run de MapStore `46973296762` publicó el wheel de `040da7d2951d`
(SHA-256 `7a36cc59aeefb52a765369a5a90424d66592d7402121a861c3bb3ff4f755203a`).
Se actualizaron los dos pines de GeoNode. El wheel ya incluye la corrección de
selección del catálogo. Para validar el ajuste de `/ows`, se recompilaron los
estáticos desde ese mismo commit con el parche del repo de MapStore. WhiteNoise
sirve el bundle `gsxt-9aaf994db0db` desde la imagen GeoNode. Se comparó el
JavaScript servido con el archivo de la compilación.

En `geonoxt-dev-geonode-00026-xkh`, Firefox inició las lecturas del editor.
Versión, manifiesto, fuentes y capa devolvieron 200. El estilo devolvió 404 por
un enlace reescrito con `//rest`. La corrección de `gsxt_rest.py` consume la
barra junto al prefijo original y reescribe cada enlace una sola vez. Con
`geonoxt-dev-geonode-00027-vtr`, la capa, los metadatos del estilo y su
archivo SLD devolvieron 200. Abrir el editor obtuvo 201 al crear la vista
previa temporal. La actualización de esa vista devolvió 503 porque PostgreSQL
había agotado las conexiones disponibles.

SLDService devolvió 404 porque el `restconfig` activo de GeoServer Cloud no
incluía la extensión. Se publicó una imagen REST de desarrollo con los dos JAR
del overlay de GeoServer Cloud en `/opt/additional_libs/`. La revisión de
comprobación `geonoxt-dev-geoserver-00031-qos` no recibió tráfico general.
Cloud Run heredó la plantilla de una revisión fallida con un máximo de una
conexión pgconfig por contenedor. Se recuperaron la configuración CORS y el
límite de dos conexiones de `geonoxt-dev-geoserver-00019-lfm`. La única
diferencia entre las especificaciones de la revisión activa anterior y
`geonoxt-dev-geoserver-sld-activebase` es la imagen de `restconfig`
(`sha256:8eb32e7ef32bfe42397f993b1db2533f3b87f4be564895abe86004bb0e37c090`).
La candidata completó el arranque y la lectura WFS antes de pasar al 100 %
del tráfico. SLDService respondió 403 sin autenticación y 200 con el
documento `capabilities` al usar la cuenta REST que ya usa GeoNode.

Cloud SQL registró 34 conexiones con `max_connections=35` y agotó las
conexiones de usuario al consultar y actualizar el estilo. Se subió el
límite a 45 tras comprobar el uso reciente de memoria. La instancia
`db-f1-micro` reinició y volvió a `RUNNABLE`. La lectura WFS de
`prueba_ex_1` devolvió un elemento antes y después del despliegue. El
fragmento `2000.14b10d493c11acf4.chunk.js` que devolvió 500 a las 8:25 p. m.
volvió a responder 200 como JavaScript y coincide con el archivo compilado.
Queda por confirmar la llamada autenticada de SLDService y el guardado
definitivo. `ASYNC_SIGNALS=False` se revisará cuando el resto quede resuelto.

## 2026-12-02 — Despliegue del overlay de estilos de MapStore

El build manual de MapStore Actions `46959500694` terminó correctamente para el
commit `3ff5407c5b4c02fdb6be51fa01434fda856ce4dc`: aplicó el overlay, pasó lint
y pruebas, compiló el cliente y publicó el wheel con SHA-256
`30338169d0ca47556b3cd2758bf9e3ed5ff1b3ed420aba78c58593c3ea679e66`. Se
actualizaron las referencias activas al wheel en `pyproject.toml` y en el parche
de dependencias Django 6. La imagen `cloudrun-mapstore-3ff5407-20261202` quedó
publicada y desplegada en Cloud Run como revisión
`geonoxt-dev-geonode-00025-vhk`; recibe el 100% del tráfico y `/catalogue/`
respondió HTTP 200. El despliegue mantuvo la configuración existente de
Cloud Tasks y estáticos. No se modificó el camino WFS.

Pendiente de confirmación manual en la interfaz: que “Edit selected style” quede
habilitado y que crear, guardar y editar estilos funcione. `ASYNC_SIGNALS=False`
se conserva y queda apuntado para revisar al cerrar el resto de incidencias.


## 2026-11-29 — Pin del release actual de MapStore

El overlay de GeoNoXT instalaba el wheel `8a124bb…`, aunque ya existe el
release construido `mapstore-client-5.1.0.dev0-b06ec9cc5d64`. Se alinearon las
referencias del overlay de GeoNode y de la imagen Cloud Run al wheel publicado
por GeoNoXT, fijado por su SHA-256 de GitHub. Así el bundle servido por la
WebUI y el código que gestiona las llamadas autenticadas provienen del mismo
release aprobado; no se modifica el checkout upstream ni el repositorio del
cliente.

El materializador también dejó de aplicar una hunk `.gitignore` redundante: el
HEAD de GeoNode ya ignora `.env*` y conserva las excepciones aprobadas. La
regla existente cubre el mismo archivo local de Compose y el hunk anterior
fallaba contra esa versión actual del checkout.

La imagen GeoNode debe reconstruirse y recrear solo los servicios `django`,
`celery` y `taskferry-scheduler` en Compose; para Cloud Run se requiere una
nueva imagen y revisión cuando se solicite ese despliegue.

## 2026-11-30 — Reparación de GeoServer Cloud y publicación de MapStore en Cloud Run

Las peticiones WMS/WFS que abrían la capa `geonode_data` fallaban porque el
datastore `geonode:geonode_data` persistido en GeoServer tenía una credencial
distinta a la conexión vigente `GEODATABASE_URL`. Se actualizó únicamente el
campo `passwd` del datastore mediante la API REST de GeoServer; una lectura
WFS `GetFeature` posterior devolvió HTTP 200 y un `FeatureCollection`. El rol
PostgreSQL no se modificó. Para evitar repetir la divergencia, se creó una
nueva versión del secreto dedicado `geonode_geodata-db-password` con la misma
credencial ya comprobada en esa conexión. No se registró el valor en archivos,
salida de comandos ni este changelog.

La revisión GeoNode ya incluía el release MapStore
`mapstore-client-5.1.0.dev0-b06ec9cc5d64`, pero el volumen de estáticos en
Cloud Storage todavía apuntaba a `8a124bb…`; por eso el navegador continuaba
cargando el bundle anterior. Se respaldaron los objetos que cambiaban bajo
`_codex_backups/mapstore/20261129/`, se publicaron los 938 archivos del nuevo
bundle en la raíz correcta `static/mapstore/dist/` y se actualizó
`static/mapstore/version.txt` al final. Se conservaron los objetos estáticos
anteriores; solo se retiró la carpeta anidada temporal creada durante la copia.
La comprobación posterior dio HTTP 200 para `/catalogue/` y el bundle JS, con
la versión `b06ec9c` y el mismo SHA-256 que el archivo incluido en la imagen.

### Medición de Cloud Run y siguiente paso arquitectónico

El servicio GeoServer Cloud sigue en una revisión con nueve contenedores
(`acl`, `gateway`, `gwc`, `restconfig`, `wcs`, `webui`, `wfs`, `wms`, `wps`),
sin cambios de escalado. En las 194 ventanas de memoria alineadas de las
últimas 24 horas, el consumo conjunto promedió 7.36 GiB, llegó a p95 7.98 GiB
y alcanzó 8.00 GiB, el límite total configurado. La métrica de arranque del
servicio tuvo 54 observaciones en siete días: mediana 141 s, p95 161 s y máximo
224 s. La serie oficial de utilización de memoria de esa revisión confirma el
hallazgo: p95 99.84%, máximo 99.97%. El desglose por contenedor coloca a WebUI
y WMS entre los mayores consumidores, seguidos por GWC y REST Config; esos
p95 independientes no son ventanas simultáneas y no se deben sumar entre sí.
Esto confirma que la revisión actual deja muy poco margen de memoria y que el
arranque de la unidad completa es lento.

La primera separación a evaluar es el plano de datos WMS/WFS/WCS/WPS detrás
del gateway, con un servicio Cloud Run por procesador y escalado independiente.
Antes de desplegar esa topología hay que configurar destinos de gateway y
descubrimiento estables entre servicios, además de mantener compartidos
pgconfig, ACL y Pub/Sub. Conviene dejar GWC junto al gateway hasta definir una
caché persistente compartida; webui y restconfig pueden separarse después como
plano de administración. Esta sesión no creó servicios, no cambió límites ni
escalado, y no ejecutó pruebas de carga.

## 2026-11-30 — Refresco del montaje estático de Cloud Run

La captura de Firefox mostraba chunks JavaScript de MapStore respondiendo como
HTML/404, lo que provocaba errores de MIME y `NS_ERROR_CORRUPTED_CONTENT`.
Los objetos existían en el bucket, tenían el MIME JavaScript correcto y sus
hashes coincidían con el bundle `b06ec9c`; la revisión GeoNode en ejecución
conservaba una vista de directorio GCSFuse anterior a la publicación de esos
objetos. Se creó una revisión con la misma imagen y configuración para volver
a montar el bucket. No cambiaron CPU, memoria ni escalado. El chunk que
fallaba y otros tres chunks muestreados respondieron HTTP 200 con el contenido
exacto. El navegador debe recargar la página sin caché para olvidar las
respuestas fallidas anteriores.

La miniatura de `municipios_cdmx` existía en el bucket bajo `uploaded/thumbs/`,
pero la imagen Cloud Run no tenía el alias Nginx que Compose usa para
`/uploaded/`. Se agregó al overlay de GeoNoXT el selector
`NOXT_MEDIA_SERVING_MODE`: `nginx` mantiene el alias de VM/Compose y `django`
expone desde el mismo `MEDIA_ROOT` las rutas `/uploaded/...` cuando Nginx no
está delante de la aplicación. Compose deja `nginx` como valor predeterminado;
Cloud Run se configuró con `django`. No se copiaron, movieron ni cambiaron los
objetos del bucket.

Se publicó una capa de imagen basada en el digest exacto de la GeoNode/MapStore
activa y que reemplaza solamente `urls_gsxt_overlay.py` y
`settings_gsxt_overlay.py` del overlay. La revisión candidata
`geonoxt-dev-geonode-00013-nus` respondió HTTP 200 para la miniatura, `/catalogue/`
y un chunk JavaScript que había fallado. La miniatura tuvo 38,290 bytes y
coincidió byte por byte con el objeto del bucket. Tras esas verificaciones se
promovió la revisión al 100% del tráfico. Mantiene 1 CPU, 2 GiB, `minScale=0`,
`maxScale=1` y el montaje GCSFuse existente.

Queda pendiente `/gsxt/pdf/info.json`: el proxy GeoNoXT lo reenvía correctamente,
pero GeoServer Cloud responde que no existe `/pdf/info.json`. GeoServer
documenta esa ruta como la capacidad estándar de su Printing Module; por tanto,
la integración requiere que GeoServer Cloud incluya y publique ese módulo en
su WebUI/gateway y genere su configuración. MapStore no necesita cambio si se
mantiene la función de impresión; solo habría que desactivarla en MapStore si
se decide no soportarla.

Durante la publicación, el shell interpretó incorrectamente los dos puntos de
la primera etiqueta y subió una imagen `latest` a un nombre de repositorio
equivocado. Se eliminó ese artefacto antes de desplegarlo. El servicio activo
no recibió esa imagen; la etiqueta correcta se publicó y es la que usa la
revisión promovida.

## 2026-11-30 — Verificación de MapStore y Compose VM

Las rutas de los 12 chunks JavaScript visibles en las capturas volvieron a responder
HTTP 200 con `text/javascript` en la revisión activa de Cloud Run. `/catalogue/`
también respondió 200 y `static/mapstore/version.txt` identifica el release
`mapstore-client-5.1.0.dev0-b06ec9cc5d64`. GeoNode sigue con
`NOXT_MEDIA_SERVING_MODE=django`, `minScale=0` y `maxScale=1`; no fue necesario
cambiar ni reconstruir MapStore.

En el Compose local, `NOXT_MEDIA_SERVING_MODE` está ausente y por tanto usa el
valor predeterminado `nginx`. Un `HEAD` interno a un archivo existente bajo
`/uploaded/` respondió 200. El 502 actual de la página no lo causa esa ruta:
GeoNode no tiene uWSGI escuchando porque ACL, gateway y los demás servicios de
GeoServer Cloud están detenidos. El entrypoint de GeoNode espera ACL y sincroniza
las reglas antes de iniciar uWSGI; el Compose integrado ya declara esa
dependencia de salud. La recuperación requiere arrancar el conjunto integrado
con las nuevas imágenes de GeoServer Cloud, no quitar la espera ni tocar los
volúmenes o las bases.

La candidata Cloud Run `f568` sigue sin tráfico porque WebUI no arranca al
intentar cargar `InstrumentedAppender`. La corrección del bean se publicó en
GeoServer Cloud `cn-vg` como `7bacd5a`; el build manual de esa revisión sigue
pendiente.

## 2026-11-30 — Build #39, corrección real de Printing y medidas

GeoServer Cloud build #39 pasó la suite completa en amd64 y arm64 y publicó
sus manifiestos multi-arquitectura desde el commit 206e494. Se copiaron a
Artifact Registry únicamente los ocho servicios que consume Cloud Run, con
tags ligados al commit; no se modificó la imagen ACL 3.0.5 existente.

La revisión candidata geonoxt-dev-geoserver-cnvg206e494 importó las nuevas
imágenes, pero falló el startup probe de WebUI por
loggingMetricsConfigurator / InstrumentedAppender. La revisión estable
geonoxt-dev-geoserver-00012-vlx conserva el 100% del tráfico. La inspección
de la imagen publicada localizó el bean en
print-lib-2.5.2.jar!/mapfish-spring-application-context.xml; el guard anterior
había editado gs-printing, que no contiene el bean cargado. Por eso el build
pasó aunque la candidata repitió el fallo.

La corrección se hizo exclusivamente en el overlay de GeoServer Cloud:
patch-printing-metrics.py ahora modifica y valida el JAR print-lib real. La
prueba puntual con un JAR de fixture pasó. El cambio se publicó en cn-vg como
dcbef624f. Falta un nuevo build manual y después repetir la revisión candidata
y la validación de Compose.

Cloud Run sigue con el release MapStore
mapstore-client-5.1.0.dev0-b06ec9cc5d64. Los 12 chunks señalados respondieron
200 con MIME JavaScript; el chunk válido del plugin save está bajo
dist/js/plugins/. El 404 de dist/js/save-plugin sin plugins/ fue producido por
la sonda directa a esa ruta incorrecta y no por la carga normal de la página.
La miniatura vigente bajo /uploaded respondió 200; no hay 404 recientes de
/uploaded en la revisión GeoNode activa.

En los registros de GeoServer de las últimas 24 horas de la revisión estable
aparecen 6 PUT REST de estilos con 200, 5 PUT de capas con 200 y 15 POST WFS
con 200. El p95 de las escrituras de estilo fue ~505 ms; los POST WFS,
~4.45 s. Una actualización de capa tuvo 144 s y las demás fueron rápidas.
El log no guarda cuerpos XML, así que no permite distinguir una transacción
WFS de una consulta POST ni demostrar qué encabezado de autorización usó el
navegador.

La revisión estable contiene nueve contenedores, 7.5 vCPU y 8 GiB agregados,
con minScale=0 y maxScale=1. En 302 muestras de un minuto, la métrica
agregada oficial de memoria tuvo p50=98%, p95=100% y máximo=100%. Los valores
brutos desglosados por contenedor no se suman de forma coherente con los
límites individuales; no se usan para dimensionar el split. No se cambió el
escalado ni se desplegó una separación de servicios.

El Compose local sigue sin poder validarse: los contenedores GeoServer Cloud
están detenidos y el entrypoint de GeoNode espera a ACL antes de iniciar
uWSGI. Se arrancarán los servicios integrados con la nueva imagen cuando el
build manual esté disponible. El workflow manual aún requiere acceso a Firefox;
el Mac volvió a bloquearse y el navegador interno no tiene sesión de GitHub.


## 2026-11-30 — Estado real del Compose al continuar la validación

La consulta de solo lectura a Docker confirma que el servicio Django integrado está
unhealthy y que el entrypoint falla repetidamente porque no resuelve el host
`acl` (`Could not resolve host: acl`). El contenedor GeoServer Cloud `acl` y el
resto de sus servicios están detenidos desde hace unas ocho horas; Nginx y las
bases de datos siguen arriba y saludables. Esto explica el 502 de `/catalogue/`:
la aplicación no termina el arranque mientras no esté disponible la ACL. No se
reinició ni recreó ningún servicio en esta comprobación.

La raíz `/uploaded/` responde 403 al solicitar el directorio sin una ruta de
archivo. Esa respuesta no prueba que una miniatura esté denegada: la lista del
directorio no debe exponerse. Queda por solicitar un archivo real de la base local
cuando GeoNode vuelva a estar saludable. En Django 6.1.3, la vista estática
inspeccionada no impone una condición de `DEBUG`; el Compose deja
`NOXT_MEDIA_SERVING_MODE` sin definir y el valor seguro predeterminado sigue siendo
`nginx`. Cloud Run usa `django` explícitamente.

El siguiente paso técnico depende del nuevo build manual de GeoServer Cloud para
`dcbef624f17b6e7d6c09864f698503dc4670475a`: probar la corrección de Printing en
una revisión candidata sin tráfico, y después levantar solo los servicios
integrados necesarios con esa imagen para completar OGC, REST, `/pdf/info.json`,
OIDC, CORS y el archivo `/uploaded/` real. La revisión estable de Cloud Run no se
ha cambiado y conserva `minScale=0` / `maxScale=1`.

## 2026-11-30 — Verificación de /uploaded en VM y Cloud Run

Se probó una miniatura real del volumen local en los dos modos configurables.
Con `NOXT_MEDIA_SERVING_MODE` sin definir, Django conserva el valor
predeterminado `nginx` y la petición por el alias de Nginx respondió 200 con
`image/jpeg`. En un proceso de prueba configurado como `django`, la ruta de
GeoNoXT leyó ese mismo archivo desde `MEDIA_ROOT` y respondió también 200 con
`image/jpeg`. No se escribió ni movió ningún archivo de medios.

Se añadió `test_uploaded_media_serving.py` al overlay. Sus dos casos cubren que
el modo Nginx deje la entrega a Nginx y que el modo Django registre y sirva
`/uploaded/` desde `MEDIA_ROOT`, incluso con `DEBUG=False`. Corrieron en el
contenedor Django 6.1.3: 2 pruebas pasaron sin acceso a la base. La primera
versión del test atravesaba el middleware global de GeoNode y consultaba la base;
se ajustó para resolver e invocar directamente la vista del overlay, por lo que
la prueba quedó rápida y aislada.
## 2026-11-30 — Entrega de thumbnails con permisos

La primera ruta Cloud Run para `/uploaded/` leía directamente desde `MEDIA_ROOT`
sin comprobar permisos. Eso podía exponer la miniatura de un recurso privado y
las pruebas previas solo comprobaban lectura del archivo, no autorización. Se
cambió el overlay para que Cloud Run y Compose usen la misma vista de GeoNoXT:
localiza el `ResourceBase` por `thumbnail_path`, comprueba
`view_resourcebase`, responde 404 si no hay permiso y evita cachés compartidas.
Nginx de Compose ya no publica el directorio con `alias`; conserva la URL y la
reenvía a GeoNode para aplicar la misma comprobación. Los assets de datasets y
documentos siguen entregándose por los endpoints con permisos de GeoNode.

La comprobación de lectura ahora distingue una miniatura registrada y
autorizada, una privada/no autorizada y un archivo sin relación con un recurso.
Falta ejecutar las pruebas en el contenedor activo y validar la configuración
real de Nginx; el Docker socket no estuvo accesible desde esta sesión.



## 2026-12-02 — Cloud Run entrega estáticos desde la imagen

El usuario ya había definido que WhiteNoise debía servir los estáticos. La
configuración Cloud Run anterior apuntaba `STATIC_ROOT` al volumen GCSFuse y el
bootstrap podía ejecutar `invoke statics`. La persistencia de
`mapstore/version.txt` hizo que una revisión con una wheel nueva continuara
sirviendo el bundle anterior. La regla corregida es recopilar los estáticos en
el build local de la imagen bajo `/usr/src/geonode/staticfiles/`, servirlos con
WhiteNoise y dejar GCSFuse solo para medios subidos y Assets. El modo
`NOXT_STATIC_COLLECT_MODE=image` evita que la tarea `statics` escriba durante el
arranque o bootstrap; Compose no define ese modo y conserva su enrutamiento
local existente. No copiar el bundle al bucket como solución temporal.

El Actions run [`46811377613`](https://github.com/veogeo/geonoxt-mapstore-client/actions/runs/46811377613)
publicó la wheel MapStore del commit `ef0faf20374deca0ee13dd1a7aa820136d64d2b6`
(SHA-256 `eb1cb55e9bdd566feb9ae2d411ea33c5a52023bb4f011cfb521e74377bec3421`).
La revisión Cloud Run `geonoxt-dev-geonode-00020-88q` usaba una imagen con esa
wheel, pero su HTML seguía enlazando el `client_version` anterior desde el
volumen. Por lo tanto, las capturas posteriores de WFS-T, Bearer y StyleEditor
siguen siendo fallas observadas, pero no verifican ese bundle nuevo. El 2 de
diciembre se construyó localmente la imagen
`cloudrun-static-whitenoise-20261202` desde este checkout. Una prueba Compose
aislada de WhiteNoise devolvió HTTP 200 con el `version.txt` del commit
`ef0faf20374d`; la misma etiqueta se publicó en Artifact Registry con digest
`sha256:99caa8c62573eced2826a74f1841f545ca6715c7836048d5d8bcd9e1d84c50cc` y se
desplegó en la revisión `geonoxt-dev-geonode-00021-6kt`, que sirve el 100% del
tráfico. El endpoint `/static/mapstore/version.txt` y `/catalogue/` responden
HTTP 200 en el dominio que usa Firefox; el HTML apunta a `ef0faf20374d` y los
bundles cargan con HTTP 200. `STATIC_ROOT` está en la imagen, mientras GCSFuse
sigue montado solo en `/mnt/volumes/statics` para medios/Assets. Falta validar
WFS-T con Bearer en una edición autenticada y guardar/reabrir estilos; no se ha
hecho una transacción de escritura en la sesión de verificación.

## 2026-12-02 — Wheel MapStore actualizado desde overlay

El run manual de Actions [`46935458067`](https://github.com/veogeo/geonoxt-mapstore-client/actions/runs/46935458067)
aplicó el overlay y completó lint, pruebas, compilación del cliente, empaquetado
y publicación. Publicó el commit `2770b8e40d69969b964e295f652402dba00f052d`
como [release `mapstore-client-manual-5.1.0.dev0-2770b8e40d69`](https://github.com/veogeo/geonoxt-mapstore-client/releases/tag/mapstore-client-manual-5.1.0.dev0-2770b8e40d69);
el wheel tiene SHA-256
`5aaf6925d12070c9a2d50e1567303947eaf2ea6327dc587c12810325cc1a0daa`.
Se actualizó la dependencia en `pyproject.toml` y en el overlay Django 6 del
Dockerfile. El fix de aplicación del overlay tolera diferencias de espacios y
finales de línea de `apps.py`; no modifica el submódulo MapStore. Esta publicación
no confirma todavía el funcionamiento en vivo: después de construir y desplegar
GeoNode, hay que comprobar en Firefox la cabecera Bearer, una edición WFS-T y
guardar/reabrir un estilo.

## 2026-12-02 — El build 2770b8 no incluye la corrección del arranque

La revisión Cloud Run `geonoxt-dev-geonode-00022-2th` sirve el bundle
`2770b8e40d69969b964e295f652402dba00f052d`, pero Firefox se queda en el spinner
por `TypeError: u.call is not a function` dentro de `gn-catalogue.js`. El run
manual [`46935458067`](https://github.com/veogeo/geonoxt-mapstore-client/actions/runs/46935458067)
publicó exactamente ese commit; GitHub confirmó que terminó lint, pruebas,
compilación y publicación, pero ese resultado no contiene la corrección posterior.
La causa localizada en el overlay es asumir que `headers.get` siempre se puede
llamar. Se protegió con una comprobación de tipo y se agregó un caso de regresión
en `veogeo/src/client/js/noxt/oidc/GeoServerAuth.js` y
`veogeo/src/client/js/noxt/oidc/__tests__/GeoServerAuth-test.js`. El cambio está
publicado en `cn-vg` como commit `85dbbf4e7`; todavía requiere ejecutar el workflow
manual para producir un wheel nuevo.

No actualizar el pin de `pyproject.toml` ni construir/desplegar GeoNode contra
el wheel `2770b8`: es el bundle que reproduce el error y no permite validar WFS-T
ni StyleEditor. Solo después de publicar y verificar el wheel del commit
`85dbbf4e7` se debe actualizar el pin de GeoNode, construir la imagen y repetir
la comprobación autenticada de Bearer, edición WFS-T y guardar/reabrir estilos.

## 2026-12-15 — Root OpenTofu de Cloud Run versionado

Se incorporan los recursos existentes al repositorio y se enlazan las imágenes
al lock de release. El estado y los planes se conservan fuera de Git. El root
original y su estado coinciden con GCP según los planes de diagnóstico. La
validación del root incorporado mostró 0 altas, 3 cambios en sitio y 0 bajas.
La separación de WMS y WFS en servicios escalables sigue pendiente de una
migración de rutas, ya que el despliegue actual comparte localhost.

## 2026-12-15 — GeoServer Cloud build f7a4286 fijado para Cloud Run

El Actions run [49657994725](https://github.com/veogeo/geoserver-cloud/actions/runs/49657994725)
terminó correctamente para el commit `f7a4286ec2f30df0fbecde22d6f1ae46eb7eea78`.
Sus jobs amd64 y arm64 y la publicación multi-arquitectura finalizaron bien.
El lock fija ahora este commit y sus ocho imágenes por digest en GHCR y en
Artifact Registry. El flujo mantenido `build-and-push.sh` reflejó las imágenes
a `us-central1-docker.pkg.dev/geonoxt-dev-1/geonoxt-dev-images`; los digests de
ambos registros constan en `environment.lock.json`. Esto acredita build y
procedencia, no una verificación de runtime. El perfil local y Cloud Run quedan
sincronizados con el mismo tag. El pin de GeoNoXT apunta al merge `802bc75`.

## 2026-12-16 — Thumbnail storage release

Pinned the merged GeoNoXT overlay at `cc9ece09ce0d47fcf818641a8f600d42b53cf6c2` for the shared local and Cloud Run profiles. Built with the maintained script and published the resulting image to Artifact Registry as `sha256:c776ae69124a4943b57c2175db5ffa5a80199696cc854249a89d7b5dd9c808b8`. GeoServer and MapStore inputs remain pinned to their existing releases.

## 2026-12-16 — Taskferry upload storage context

The Cloud Run vector and raster upload tests exposed storage URIs reaching
file consumers. Taskferry calls the task wrapper directly, bypassing the legacy
task class call hooks. The final overlay patch
`geonode-taskferry-upload-storage-context.patch` stages Django Storage inputs
for each upload task and persists task-local files before dispatching the next
task. It targets the pinned GeoNode source after the Taskferry and storage
patches. Rollback and error callbacks retain their existing execution path.
Verify by materializing the overlay, checking the wrapper and running vector
and COG uploads in Cloud Run.

## 2026-12-16 — Upload storage release

Release of PR #48, overlay commit `1092bf13ca687d4feefed3332eb2acb91c8c97c3`.
The local build passed overlay materialization and the lock verifier. Both
profiles now pin `sha256:387e40599fa9da77f42f8a43975d371ccd7a40e4106f8d97e1604bcc2b3810eb`
in Artifact Registry. Cloud Run upload verification remains required.

## 2026-12-16 — Vector callbacks and COG publication checks

Cloud Run upload tests exposed an unused Taskferry chord result passed as the
execution ID for vector and empty-dataset callbacks (#50). The final
`geonode-vector-cog-publication-check.patch` removes that argument injection
at the two callers. It also checks the actual named COG coverage and its
declared SRS after publication (#51), using the GeoServer REST response.
The patch targets the pinned GeoNode source after the storage-context patch.
Verify by materializing the overlay and repeating vector and raster uploads
against Cloud Run.

## 2026-12-16 — Vector and COG release

PR #52 is pinned at `a682b1ef8d7071548eed9a09abdbede00dca4ef4`.
The maintained local build and lock verification passed. Both profiles use
Artifact Registry digest `sha256:1f9ca577945ef50d4e3c7cd635246ac2d2db03a672fbe2338c3d1a27dc457553`.
Runtime verification remains required.

## 2026-12-16 — Upload continuation and remote service errors

The Cloud Run vector tests exposed a legacy unused task argument in
`import_next_step` (#55). The final
`geonode-taskferry-callback-service-errors.patch` binds that argument for this
callback and reports remote registration failures on the form (#53). It applies
after the vector/COG publication patch to the pinned GeoNode source. Verify
with the callback regression, overlay materialization and Cloud Run uploads.

## 2026-12-16 — Upload callback release

PR #56 is pinned at `def4fc921ee134bbd779238b32d2db5a747614f5`.
The maintained local build produced Artifact Registry image
`sha256:16910a6c458dfe838332ab5ce19d28a81c927e27657b83da76d0cd1bf1398aba`.
Both profiles use this release. Cloud Run runtime verification follows.

## 2026-12-16 — Remote GeoNode WMS capabilities

Cloud Run registration of a GeoNode returned a handler where WMS capabilities
were expected (#58). The final
`geonode-remote-geonode-wms-capabilities.patch` parses and caches the advertised
WMS endpoint, removing standard query parameters case-insensitively. It also
uses normal TLS verification for endpoint discovery and accepts JSON content
types with a charset. Apply after the callback/service error patch. Verify
with the capabilities regression and a Cloud Run GeoNode registration.

## 2026-12-16 — GeoNode remote capabilities release

PR #59 is pinned at `78746e51154d6e3d68ca997d04288a3b53c316a2`.
The maintained local build produced Artifact Registry image
`sha256:194cca78cd49021522b8c5818d63cf646e69bdbafce56da6ea44d9355e266d09`.
Both profiles use this release. Runtime verification follows.

## 2026-12-16 — WMS factory result release

PR #62 is pinned at `493bee895a67a06ebab5b72d7b64dd21878ae56b`.
The maintained build produced Artifact Registry digest
`sha256:b6763b959e8f952a2db1abdb0c2f1b698aef3e9ac6b8732ef510875ae695b323`.
Both profiles use this release. The WMS factory tuple is unpacked.

## 2026-12-16 — GeoNode handler cache serialization

Cloud Run registration failed because OWSLib stores unpickleable lxml elements
in capabilities (#64). The existing remote GeoNode overlay now drops parsed
capabilities only from serialized state and reconstructs them lazily after a
cache read. Verify with the pickle round-trip regression and Cloud Run registration.

## 2026-12-16 — GeoNode cache release

PR #65 merged at 441af8022dfde96d7318fcc758b8e943ee6e5390. The local build and registry push produced sha256:e2c1324260305adc75c6dba5e96d0de4e388a8afd63cbf635a81e082d9ef26ae. Both profiles pin this image. Verify registration in Cloud Run.

## 2026-12-16 — Large remote GeoNode capabilities

The external stable demo returned a 38.7 MB WMS document in 56.9 seconds,
exceeding the factory default of 30 seconds (#67). The GeoNode overlay now
uses a bounded 120-second timeout configurable via GEONODE_REMOTE_WMS_TIMEOUT.
Verify the setting in the regression and retry the external registration.

## 2026-12-16 — Remote timeout release

PR #68 merged at 266dabf409234a681d917198c93448cdd7ccc04b. Both profiles pin locally built image sha256:35578d854ac989f769d51bff72e2aaeff7f06d345ce5ddea94b6ef8e2f72b292. Retry external GeoNode in Cloud Run.

## 2026-12-16 — Durable harvesting dispatch

Cloud Run external GeoNode discovery queued 951 batches while the selected
import remained pending (#70). The Taskferry default expires entry tasks after
30 seconds, so queue delays can discard a session without starting it. The
existing harvesting overlay now disables expiry for all session entry tasks.
The session state still controls cancellation. Verify the three dispatch modes
with `geonode.harvesting.test_taskferry_dispatch` and a delayed Cloud Run import.

## 2026-12-16 — Harvest dispatch release

PR #71 merged at f93c12e61354ac54c8a7551649b6d566c2bb326d. Both profiles pin the locally built and published image sha256:1b9b9d9e9f0cfa4db13d0c05b2c4d28dd759c6c3e171a381f25747eea288c57b. Cloud Run verification follows.

## 2026-12-16 — 3D Tiles dataset creation

Cloud Run ZIP and URL uploads created ResourceBase rows without Dataset
children (#73), leaving the detail viewer loading. The final overlay
`geonode-3dtiles-dataset-creation.patch` selects Dataset for both handlers.
Verify both delegation regressions, then upload and open both modalities in
Cloud Run. Existing orphaned test resources are left untouched.

## 2026-12-16 — 3D Tiles release

PR #74 merged at 6f8f55d7cdb5c236d885ee6280a7cbe55138bbb2. Both profiles pin the local build published as sha256:0e679de7766cc0d2f58a13a07c82dffb4b7ab1b94e76b80cecb19f917b9a6d48. Cloud Run verification follows.

## 2026-12-16 — MapStore viewer routes

MapStore PR #2 preserves 3D Tiles and COG viewer subtypes in detail URLs (#76). Pin wheel 6f198208c14b and synchronize both profiles. Verify the materialized dependency and deployed viewer.

The verified local build was pushed to Artifact Registry as sha256:e97bb29fc3838709b5dbb4623f2325da5f0cf8e0547eff62507c568a4b67699e.

## 2026-12-16 — 3D camera correction

MapStore PRs #3–#5 skip 2D extent fitting for Cesium, fixing the null map-size error (#78). Wheel build 49778576727 passed lint, tests and compile. Pin 8a7f21605f37 in both profiles.

Artifact Registry image sha256:11eeb73ce3c23fbd799c070b5bd9bcb2e621dfdf9826418580ff0c7138a0e3a1.
