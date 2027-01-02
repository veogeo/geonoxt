# Laboratorio de contenido CDMX

Escenario sintético y didáctico: seis zonas, seis estaciones, dos PDF,
un mapa, dos GeoStories y dos tableros. Los datos no describen riesgos reales.

El flujo `content-lab.yml` se ejecuta tras un PR fusionado en `cn-vg`
que modifica estos archivos. Utiliza la imagen desplegada de GeoNoXT y
la tarea aislada `geonoxt-content-lab` en Cloud Run. La tarea comparte la
red privada, identidad y configuración de almacenamiento del servicio.
El código se ejecuta dentro de Cloud Run; no descarga datos al equipo.

La carga reutiliza los recursos identificados por nombre y propietario,
espera las importaciones asíncronas y actualiza los documentos MapStore
del laboratorio. Verifica registros, archivos vinculados, estilos,
respuestas de las API y solicitudes WFS y WMS directas con JWT. La verificación WPS pertenece al flujo de exportaciones.
Los estilos de tres niveles se aplican únicamente a las capas del laboratorio.
Los mensajes CONTENT_LAB y STYLE_LAB y los errores están en los registros
de la tarea. Chrome comprueba las páginas públicas y las superficies de mapa
de las historias y tableros.

Seguimiento: https://github.com/veogeo/geonoxt/issues/121

## Secuencia de ResourceBase

El flujo comprueba la secuencia antes de escribir contenido y después de cada
despliegue. `resource_sequence.py` lee el máximo de la tabla y el siguiente ID
de PostgreSQL. Si el siguiente ID puede colisionar, la carga se detiene con los
valores observados. La prueba de despliegue reproduce el desfase y su reparación
en una tabla temporal, y comprueba una alta real revertida.

La reparación requiere una intervención explícita. Investigue primero el
origen y detenga importadores y escritores externos que preasignen IDs. En una
ventana de mantenimiento ejecute en el shell Django, dentro del trabajo de
Cloud Run, la concatenación de `resource_sequence.py` y
`repair-resource-sequence.py`. La función adquiere un bloqueo de escritura con
`NOWAIT`, vuelve a leer los valores y adelanta la secuencia solo si está
atrasada. Si el bloqueo falla, no se modifica la secuencia. PostgreSQL conserva
los efectos de `setval` aunque la transacción se revierta. Después ejecute
`resource_sequence.py` junto con `preflight-resource-sequence.py` y compruebe
una alta revertida mediante la verificación de despliegue. Las secuencias con
incremento o caché distintos de uno, o con ciclo, requieren revisión manual.

El historial disponible del incidente #150 no identifica al escritor original.
Las cargas del laboratorio usan el ORM o las API para asignar IDs. Las
restauraciones externas y las inserciones con ID explícito deben comprobar la
secuencia al terminar y conservar su registro de ejecución.

## Exportaciones raster

Tras desplegar, `cloud-run-on-merge.yml` ejecuta `verify-raster.py` en
Cloud Run sobre el raster sintético. Solicita una vista de 64 × 64 con
reproyección de EPSG:4326 a EPSG:3857 y abre COG, NetCDF clásico y NetCDF-4
con GDAL. Comprueba dimensiones, proyección, estructura COG y cabeceras.
WCS 2 permite solicitar la vista con subset, scaleSize y outputCrs.
La prueba crea el raster una sola vez y reutiliza el recurso.

La verificación vectorial se ejecuta también después del despliegue.
El archivo `wps-cache-refresh.json` solicita renovar una revisión WPS con
la misma imagen fijada en el lock cuando cambia el marcador. Se usa para
recuperar fuentes JDBC descartadas tras cambios de catálogo; la ejecución
posterior comprueba GeoPackage. Cambiar el marcador requiere revisar el
digest y la versión contra el lock.

## Revisión de contenido y presentación

Los PDF se crean mediante el importador con action=document_upload y permisos
de lectura y descarga públicos solo para los documentos sintéticos del laboratorio.
La estructura de mapa de GeoStory expone layers y center directamente en
resources[].data. Las historias incluyen portada, texto, mapa inmersivo,
imagen, banner y carrusel. Los tableros usan layouts adaptables y widgets de
mapa y texto. La verificación comprueba tipo, archivo, permisos y vista de los
documentos; Chrome revisa las páginas de historias y tableros.

## Verificación de la publicación de diciembre

- GeoNoXT: revisión activa `geonoxt-dev-geonode-00120-nw6`, imagen `sha256:fe75da1e805e63551b4a1eba4d336f158b4147080a94f2cb05735b2e89c0c84d`.
- MapStore Client `87c91bee5f8bfe84cdc78a3f0b8ab533eefa0a49`, rueda `cdf79991473b300773ae98a4df7779d28ccbeea042e81cf206eea77b51a408ce`; MapStore2 `de200ae0bce68bd24e146e84acd981d48115e5ea`. La procedencia completa está en environment.lock.json.
- Chrome en GitHub Actions: `node deployments/cloud-run/content-lab/browser-check.mjs` y `CHECK_CATALOGUE_STRICT=1 node deployments/cloud-run/content-lab/catalogue-diagnostic.mjs`. [Resultado](https://github.com/veogeo/geonoxt/actions/runs/50531248261): cinco mapas, menú de formatos, primer toque y miniaturas sin errores. La última carga fría tardó 3,0 s; otra tardó 31,2 s. No se aisló la causa de esa demora.
- `verify-raster.py` se repitió en Cloud Run tras un timeout. [Ejecución](https://console.cloud.google.com/run/jobs/executions/details/us-central1/geonoxt-content-lab-b7fwk?project=166414900085): COG, NetCDF y NetCDF-4 respondieron 200; GDAL comprobó formato, tamaño y EPSG:3857.
- Los documentos se importaron como documentos PDF con permisos y portadas guardadas. Los datos son sintéticos. La aceptación de #26 y #121 sigue pendiente del usuario.

## Creación por tipo

El importador recibe los documentos con document_upload y los datasets con
upload. Los mapas se crean o actualizan mediante /api/v2/maps y sus capas
se enlazan mediante maplayers. El indicador local de MapLayer se ajusta
después porque no está expuesto en el serializador. Las historias y los
tableros usan /api/v2/geoapps con resource_type geostory o dashboard.
Los endpoints de recursos generales sirven para consultar el catálogo.
Se conservan los identificadores existentes para mantener los enlaces.
La tarea valida los tipos, las capas y los datos devueltos por las APIs.

## Conexiones de catálogo durante exportaciones WFS

WFS admite varias solicitudes simultáneas y algunas lecturas de catálogo
necesitan una segunda conexión durante la inicialización de EPSG. El perfil
de capacidad asigna al pool WFS dos conexiones por solicitud concurrente.
El flujo de despliegue valida el presupuesto SQL y actualiza solo el entorno
del servicio WFS cuando cambia el límite. La configuración Terraform usa el
mismo perfil de `sizing/profiles.json`.

La verificación de exportaciones registra los reintentos de fallos transitorios
de conexión. Un formato inválido o un error persistente sigue haciendo fallar
el despliegue. Los formatos se verifican con la capa sintética y JWT.

## Perfil autenticado y WPS en la aceptación desplegada

La aceptación de Chrome crea una cuenta temporal de usuario normal en el job
`geonoxt-content-lab`. El runner guarda la contraseña aleatoria fuera de los
logs y la borra al terminar. La prueba inicia sesión en el sitio desplegado,
abre el perfil de esa cuenta sin recursos y valida la petición JSON:API v4,
su propietario, filtros, paginación y ausencia de `NaN`, errores de carga y
llamadas legacy. El paso final elimina la cuenta y quita sus variables del job,
también cuando falla la comprobación del navegador.

La comprobación del menú de exportación registra cada respuesta o fallo de
`DescribeProcess` con ruta, estado, error de red y si una solicitud posterior
de la misma operación e identificador la recuperó. El despliegue exige una respuesta WPS exitosa,
los formatos avanzados esperados y que los fallos anteriores tengan una
recuperación posterior.
