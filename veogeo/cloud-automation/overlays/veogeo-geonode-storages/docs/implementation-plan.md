# Implementación, integración pendiente y runbook

## Estado de entrega

El módulo Python y su overlay GeoNoXT están implementados en este workspace.
`apply-overlay.sh` aplica el patch y materializa el paquete, integrador y
management commands en un checkout destino. Incluyen referencias lógicas,
operaciones Django Storage, acceso por VSI configurable, materialización
contextual, integraciones de media/assets, backup/restore y migración de assets
individuales. La configuración Cloud Run de Django/GDAL y GeoServer vive por
separado en `deployments/cloud-run/main.tf`. Los cambios de aplicación se
mantienen como patch/código overlay; no se aplicaron sobre
`audit-sources/geonoxt` ni se desplegaron.

La integración no está lista para producción. El flujo principal de importación
ya persiste los uploads antes de encolar y cada worker materializa sus propios
inputs; los handlers de GeoNode aún requieren staging local dentro de la tarea.
Falta validar el contrato con backends e imágenes reales, especialmente los
formatos compuestos/sidecars, las tareas distribuidas y el acceso de
GeoServer. La configuración Cloud Run no prueba por sí sola esas rutas.

## Diagrama de flujo esperado

```mermaid
flowchart LR
    UPLOAD["Upload / remote source"] --> REF["StorageRef durable"]
    REF --> STORE["Django STORAGES"]
    REF --> INGEST["Ingest worker"]
    INGEST --> VSI["GDAL VSI, si aplica"]
    INGEST --> TMP["Staging contextual para ZIP/sidecars"]
    REF --> PUBLISH["Publicación GeoNoXT"]
    PUBLISH --> GEOSERVER["GeoServer independiente"]
    GEOSERVER --> MOUNT["URI remota o mount persistente"]
```

Una tarea asíncrona debe transportar `StorageRef`/alias+key. El worker abre la
referencia y crea cualquier staging en su propia instancia; nunca depende de un
path generado en otra instancia.

## Implementado

### Paquete `veogeo-geonode-storages`

- `StorageRef` serializable con validación de alias/key y URI `storage://`.
- `StorageAccess` resuelve aliases con `django.core.files.storage.storages`.
- Open, save, delete, exists, size, URL y listado cuando el backend lo admite.
- `replace()` con staging/copia de respaldo; la documentación advierte que la
  API genérica no promete atomicidad en todos los proveedores.
- `local_path()` usa el path del backend local o materializa remotamente con
  límite configurado, permisos privados y cleanup en `finally`.
- `gdal_vsi_uri()` requiere mapping explícito, solo permite lectura. `gdal_dataset()`
  prefiere VSI configurado y puede usar materialización como ruta de acceso
  local cuando no hay mapping.
- `geoserver_uri()` traduce mappings independientes de Django. No implementa
  protocolo Java ni proveedor cloud.

### Overlay GeoNoXT

- `LocalAssetHandler` para streams, paths locales de entrada, objetos de
  storage, clonación, reemplazo, descarga y archivos compuestos bajo prefijo.
- Referencias `storage://` con alias `datasets`, `media` y
  `legacy_assets`; resolución acotada de rutas históricas.
- Subida de documentos sin `storage_manager.path()`.
- Thumbnails de documentos/general, EXIF, utilidades de miniatura, URL,
  tamaño, borrado y limpieza seleccionada mediante `StorageAccess`.
- `ResourceBase.files` guarda URI del alias `media` al subir nuevos archivos.
- Proxy descarga ZIP leyendo streams del storage; temporal limitado por
  `VEOGEO_STORAGES_MAX_MATERIALIZE_BYTES`.
- Upload API escribe los archivos multipart en `STORAGES` antes de encolar y
  coloca referencias durables en `ExecutionRequest`, no paths de request.
- Las tareas de importación seleccionadas envuelven la ejecución en un
  contexto privado por worker. Este materializa las referencias de entrada,
  persiste archivos derivados antes de que otra tarea los consuma y limpia el
directorio local al terminar, incluso ante error.
- Las tareas paralelas vectoriales transportan referencias en sus parámetros.
  La integración GDAL VSI intenta lectura de metadatos raster y usa el mismo
  staging local como fallback si la ruta VSI no sirve.
- Harvesting guarda en el alias datasets y retorna `StorageRef`. No se
  encontraron callers internos en el checkout fuente; consumidores fuera del
  checkout deben actualizarse antes de integrar.
- Backup/restore exporta referencias gestionadas con tamaño/checksum.
- Comando de migración de `LocalAsset` con dry-run, copia verificada, manifest
  y rollback de referencias. Preserva los archivos fuente.

### Configuración Cloud Run y GeoServer (Terraform del workspace)

- En Cloud Run, `default`/`media` y `legacy_assets` usan Django
  `GoogleCloudStorage` sobre el bucket `application_data` con sus prefijos
  históricos; `datasets` usa un bucket GCS dedicado. GeoNoXT accede a ambos
  buckets mediante Django Storage y no monta GCSFuse.
- Mapping GDAL `/vsigs/` para datasets y `CPL_MACHINE_IS_GCE=YES`, usando la
  identidad del servicio.
- GeoServer Cloud recibe datasets de solo lectura por GCSFuse para las rutas
  Java que exigen filesystem; una ruta histórica monta únicamente `assets/`.
  Esos mounts pertenecen a GeoServer Cloud, no a GeoNoXT.
- Separación de permisos writer (GeoNoXT) y reader (GeoServer) para datasets.
- No hay cambio en WhiteNoise ni en almacenamiento de estilos estáticos.

### Pruebas automatizadas y humo Cloud Run

- `packages/veogeo-geonode-storages/tests/` cubre validación/serialización de
  referencias, operaciones Django Storage, reemplazo con rollback, staging
  privado, límites de materialización, temporales GDAL y el handoff de archivos
  por referencia entre contextos de worker.
- El comando `check_veogeo_storage` comprueba escritura/lectura/checksum/borrado
  en el alias elegido. Opcionalmente abre un raster por GDAL/VSI y compara un
  archivo visible para GeoServer con su objeto en Storage.
- El comando se ejecuta dentro del runtime ya desplegado, con la imagen y la
  identidad existentes; no crea un servicio ni un Cloud Run Job adicional.
  Para verificar GeoServer, usa el mount de solo lectura ya configurado en
  `VEOGEO_STORAGES_GEOSERVER`; para exigir `/vsigs/`, pasa un raster real con
  `--gdal-ref` y `--require-vsi`.
- No se agrega un endpoint HTTP de diagnóstico ni un recurso de despliegue
  auxiliar. El comando escribe y elimina un objeto único bajo
  `.veogeo-healthcheck/` en el alias indicado.

## Trabajo necesario antes de integración productiva

1. **Acordar el contrato de datos existentes.** Inventariar `LocalAsset.location`,
   `ResourceBase.files`, miniaturas y todos los objetos referenciados; agrupar
   shapefile/rasters/ZIP/3D Tiles en unidades compuestas con claves y checksums.
2. **Validar el flujo distribuido.** Ejecutar importaciones con al menos dos
   workers/instancias independientes y confirmar que cada tarea obtiene sus
   archivos desde `STORAGES`, persiste derivados y no requiere compartir
   directorios temporales. Verificar éxito, excepción, retry y cancelación.
3. **Cerrar formatos compuestos.** Validar ZIP, XLSX, shapefile con sidecars,
   VRT y raster en local y en cada backend remoto soportado. El staging por
   tarea conserva los nombres relativos; VSI se limita a combinaciones de
   driver y operación verificadas.
4. **Resolver formatos de GeoServer.** Por formato y servicio, validar el
   mapping de fuente, GCSFuse/URI remota, lectura aleatoria, caching, reinicios,
   escalado horizontal y permisos. La solución de hoy es específica de Cloud
   Run/GCS, no multi-cloud.
5. **Cerrar el inventario de usos heredados.** El endpoint de actualización de
   metadatos ISO ya usa staging privado del overlay. Los usos restantes están
   limitados a compatibilidad de XML y validación/extracción local en handlers
   que aún requieren filenames; no son rutas durables ni se transfieren entre
   workers.
6. **Validar esquema y consumidores externos.** URI en `ResourceBase.files` y
   `LocalAsset.location` mantiene tipo string/lista pero puede cambiar
   respuestas observadas por clientes externos; inventariarlos antes del corte.
7. **Validar backup/restore y migración completa.** Incluir base de datos,
   objetos, assets compuestos, checksums, reanudación, rollback y período de
   retención del origen.
8. **Validar local persistente y cada backend remoto seleccionado.** Local es
   un perfil válido de producción si el volumen tiene persistencia y
   disponibilidad compartida acorde con el despliegue. El directorio local del
   contenedor sin volumen no es persistencia.

## Runbook para migrar assets individuales

El migrador actual no elimina el objeto fuente. El backup de DB y objetos debe
ser consistente y verificable antes de ejecutar el corte.

1. Revisar la configuración efectiva de aliases y permisos de lectura/escritura.
2. Hacer snapshot/backup de la DB y origen de archivos.
3. Ejecutar `migrate_asset_storage --dry-run --manifest <ruta>` y revisar
   conteos/rutas. El dry-run escribe un manifest separado con sufijo
   `.dry-run`.
4. Migrar un conjunto pequeño con `--asset-id`, comprobar las referencias y
   lecturas desde Django/GeoServer, luego migrar lotes mayores.
5. Conservar el manifest real y el origen. No borrar fuentes como parte de
   este comando.
6. Para rollback, ejecutar el comando con `--rollback --manifest <ruta>` y
   validar que cada valor anterior sigue disponible. El rollback quita la
   referencia nueva y sus objetos migrados.

Los directorios y conjuntos con sidecars quedan fuera de este runbook hasta
tener migración transaccional por conjunto.

## Criterios de aceptación de la siguiente integración

- Ninguna ruta temporal cruza una frontera de worker ni queda en un modelo.
- Los datos durables se resuelven por alias/key; filesystem local funciona con
  un volumen persistente sin credenciales cloud.
- GDAL usa VSI solo para combinaciones validadas de driver, formato, auth y
  operación. Se comprueba lectura aleatoria y temporales internos.
- ZIP, shapefile, VRT y otros conjuntos mantienen todos sus miembros y nombres
  relativos al importar, publicar, descargar y respaldar.
- Los objetos quedan accesibles tras restart/escalado y GeoServer no depende
  del disco efímero de una instancia Django.
- Permisos separan datasets, media y assets históricos; no se registran
  secretos ni URLs firmadas en referencias/logs.
- Migración/rollback preserva origen, tamaño/checksum y referencias de DB.
- Patch se aplica limpio al commit upstream elegido; el checkout fuente sigue
  sin modificaciones locales.

## Validaciones realizadas en este workspace

La verificación `git apply --check` confirmó que el patch aplica sobre el
checkout fuente actual, que mantiene solamente el cambio local previo en
`pyproject.toml`. `tofu fmt -check` pasó para la configuración de Cloud Run.
La suite automatizada no se pudo ejecutar: Django y pytest no están instalados,
la red está deshabilitada y Django no existe en la caché local. El socket Docker
no es accesible. `gcloud --configuration=geonoxt-dev-deploy auth list` tampoco
pudo abrir la base de credenciales por permisos del workspace. `tofu validate`
no pudo iniciar el provider Google local (error de protocolo del plugin), así
que el bloque nuevo requiere validación en el entorno OpenTofu habitual. No se
ejecutó un plan, despliegue ni Cloud Run Job. Para cerrar la validación se debe
correr la suite en el entorno GeoNoXT, reconstruir/publicar la imagen con este
overlay, habilitar el smoke job, validar/aplicar OpenTofu y ejecutarlo con una
referencia raster para GDAL y otra de dataset para GeoServer.
