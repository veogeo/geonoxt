# Inventario de acceso a archivos en GeoNoXT

Revisado sobre `audit-sources/geonoxt`; ese checkout se mantiene sin cambios.
Las adaptaciones se expresan en `patches/geonoxt-storage-integration.patch`,
el paquete Python y `source/`. La configuración de Django/GDAL/GeoServer para
Cloud Run está en el Terraform del workspace, `deployments/cloud-run/main.tf`,
fuera del paquete y del patch de GeoNoXT.

## Mapa de flujos y estado

| Flujo / call-site | Contrato original | Integración en overlay | Estado y límite |
| --- | --- | --- | --- |
| `LocalAsset.location` y handler local | Lista JSON de rutas; clonar, reemplazar, borrar y descargar mediante manager/path | Persiste URI `storage://alias/key`; creación, clonado, reemplazo, borrado y download usan `StorageAccess` | Implementado para objetos; assets compuestos se guardan como conjunto de objetos bajo prefijo. La migración de datos legacy cubre archivos individuales, no directorios/sidecars. |
| Documentos, `documents/views.py` | Vista guardaba archivo temporal y requería `.path()` | Entrega `UploadedFile` directamente al handler de assets | Implementado; mantiene compatibilidad de nombre/extensión por el modelo/handler. |
| Proxy, `proxy/views.py` y `proxy_lib_tags.py` | Existencia comprobada con `storage_manager`; ZIP se construía desde directorio local | Comprueba por alias/key y handler ZIP lee streams de Storage a un ZIP temporal acotado | Implementado; no conserva `Content-Length` calculado por `ZipStream`; el ZIP se genera en disco temporal durante la respuesta. |
| `documents/tasks.py` | Acceso con `.path()` a asset y archivos intermedios para Pillow/PDF | Lee mediante Storage; los consumidores de filename reciben `local_path()` dentro de contexto | Implementado en flujo de thumbnail del documento; requiere validar límites/formatos en runtime. |
| EXIF | Abre `doc.files[0]` como path absoluto | Resuelve referencia y materializa temporalmente cuando EXIF requiere filename | Implementado para referencia de archivo; evita persistir la ruta temporal. |
| `ResourceBase.upload_files` | Guardaba copias con el manager y retornaba paths en `files` | Escribe con alias `media`, guarda URI lógica | Implementado en escritura; se mantienen lectores legacy donde los modelos exponen metadatos. Revisar integraciones externas que consuman `files` como ruta. |
| Miniaturas generales (`save_thumbnail`, `thumbs/utils.py`) | URL, existe, tamaño, listado y borrado vía manager | Usa alias `media`; la API de miniaturas transmite desde el storage configurado con una URL estable, y los errores de escritura no se silencian | Implementado. Los patches Cloud Run `geonoxt-cloud-runtime-storage.patch`, `geonoxt-thumbnail-storage.patch` y `geonoxt-thumbnail-errors.patch` se aplican en ese orden. |
| Miniatura desde `geonode.utils` | `storage_manager.open()` para miniatura/url | Lee mediante `StorageAccess` y URI lógica | Implementado en patch. |
| Limpieza de archivos huérfanos layers/documents | `listdir()` sobre carpetas convencionales | Selecciona referencias en DB y usa listado solo si el backend lo ofrece | Implementado para evitar que el listing sea requisito general; deben conservarse referencias/paths legacy durante transición. |
| `harvesting.download_resource_file` | Retornaba `Path` de archivo guardado por manager | Guarda en alias `datasets` y retorna `StorageRef` | Integrado, pero no tiene callers en el checkout revisado. Consumidores externos deben adoptar el tipo; no persistir el `StorageRef` sin incluirlo en el modelo/tarea apropiado. |
| Upload API y staging de petición | Copiaba uploads por `StorageManager` a temp y persistía paths en `ExecutionRequest` | `RequestFileStage` crea un directorio privado por petición; el upload se copia a Django Storage antes de encolar. `ExecutionRequest.files` guarda URI; los bytes se borran del staging al responder. | Implementado; conserva filename local solo durante validación y detección de handler dentro de la petición. |
| Reemplazo de metadata ISO, `layers/api/views.py` | `StorageManager` copiaba el multipart a un directorio temporal y entregaba el path a `parse_metadata`/`update_resource` | `RequestFileStage` copia el `UploadedFile` a un directorio privado de la petición y lo elimina en `finally` | Implementado; el XML se procesa sin persistir una ruta temporal y el contrato HTTP no cambia. |
| Tareas de importación y workers | El worker recibía paths del request/worker anterior y esos paths podían no existir en otra instancia | `UpdateTaskClass`/`UpdateDynamicTaskClass` materializan refs a una carpeta privada propia; el orquestador presenta paths solo en memoria y vuelve a persistir archivos extraídos/derivados antes de actualizar JSON o encolar subtareas. | Implementado para tareas registradas de importación/publicación. No hay path temporal durable ni compartido entre workers. |
| ZIP, XLSX, sidecars y VRT | Extracción y conversión escribían a disco y podían guardar esos paths en JSON/tareas | El staging de tarea replica las keys preservando la jerarquía; paths derivados se guardan como nuevas refs dentro de `imports/<execution>/...`; las referencias temporales se limpian al completar, fallar o parcialmente fallar. | Implementado para el flujo del importer; materializa el conjunto completo por debajo del límite configurado. |
| Handlers vector/raster | `ogr.Open`, `gdal.Open`, extracción y `temp_vrt_file` requieren filesystem | Se mantienen filenames locales dentro de cada worker para compatibilidad. Raster usa `gdal_dataset`: intenta VSI configurado y cae al staging actual si el driver no abre VSI. `ogr2ogr` recibe refs en la firma y las materializa en su propio worker. | Transición resuelta entre workers. La ingestión vectorial aún usa filesystem de trabajo por operación; no se habilitó escritura VSI ni VSI para todo formato/handler. |
| Publicación raster GeoServer | REST payload recibía path desde `LocalAsset.location` | Traduce alias/key a URI de GeoServer configurada | Implementado en patch. Cloud Run mapea datasets a `/mnt/geoserver-data`; GeoServer Java lee por GCSFuse read-only. |
| Archivos históricos en `ASSETS_ROOT` | Referencias absolutas bajo directorio persistente histórico | Alias `legacy_assets`; lector de compatibilidad y mount con `only-dir=assets` | Implementado para lectura Cloud Run, permisos prefijados por Managed Folder. Nuevas escrituras usan `datasets`. |
| Backup/restore | Backup de directorios locales | Manifest de referencias a assets, `ResourceBase.files`, `thumbnail_path`; copia bytes y comprueba SHA-256 en restore | Implementado para esos objetos. No sustituye la restauración de DB ni respalda referencias que no resuelvan a un alias de Storage. |
| Migración de `LocalAsset` | Migración legacy local entre roots | Comando nuevo hace copia verificada, manifest, dry-run y rollback de referencias | Implementado para archivos individuales locales o en alias Storage. No borra fuente al copiar; revisar manifest y tener backup de DB. |
| GDAL `/vsigs/` en Cloud Run | Sin mapeo alias→VSI | Configuración explícita `VEOGEO_STORAGES_VSI`, bucket dedicado y `CPL_MACHINE_IS_GCE=YES` | Configurado, no validado con el binario GDAL/identidad del runtime. Solo lectura y datasets alias. |
| GeoServer Cloud Run | Servicio Java necesita archivos legibles por cada microservicio que abre fuentes | Montaje GCSFuse de datasets read-only; montaje legacy separado y limitado a `assets/` | Configurado en infraestructura; no se ejecutó plan/despliegue ni lectura real. No es adaptador Java multi-cloud. |
| Estáticos | GeoNode/WhiteNoise | Sin cambios | Fuera del alcance del módulo. |

## Qué significa “Storage API primero”

La API de Django resuelve persistencia común, streaming, nombre, existencia y
URL. No garantiza que un consumidor admita un stream: GDAL, GeoServer, Pillow,
un extractor ZIP o un proceso externo pueden exigir filename, acceso aleatorio,
sidecars o un filesystem visible. En esos puntos el adapter elige, en orden
configurado por el consumidor, VSI de lectura compatible, ruta local del
backend o materialización limitada y contextual. No hay un fallback que guarde
silenciosamente en `/tmp`.

```mermaid
flowchart TD
    REF["StorageRef(alias, key)"] --> STORAGE["Django Storage"]
    REF --> GDAL["GDAL reader"]
    STORAGE --> STREAM["open/save stream"]
    GDAL --> VSI["VSI explícito, lectura"]
    GDAL --> MATERIALIZE["local_path contextual"]
    STORAGE --> MATERIALIZE
    VSI --> SOURCE["Fuente remota"]
    STREAM --> SOURCE
    MATERIALIZE --> TEMP["Temporal limitado y limpiado"]
```

## `StorageManager`: usos conservados y por qué

El manager no se mantiene como autoridad ni como abstracción de proveedor. La
subida principal ya no lo usa: request staging está aislado y el handoff al
worker usa refs. Todavía hay usos de compatibilidad en `resource/manager.py`
para XML y en `upload/handlers/base.py` para validación/extracción que requiere
filename. El método `copy_original_file()` de raster referencia al manager,
pero el checkout no tiene callers. Los paths de ZIP, sidecars y `ogr2ogr` ahora
son staging transitorio de cada worker, no estado durable ni datos que se
envían entre workers. El endpoint de metadata ISO ya usa `RequestFileStage` y
limpia su temporal al final de la petición.

La función `copy_original_file()` del raster handler también referencia al
manager, pero el checkout no contiene callers; puede eliminarse al limpiar ese
handler. El upload handler base y el acceso de XML del resource manager son
compatibilidad de staging local; no representan rutas persistidas ni cruzan
workers.

## Riesgos y restricciones operativas

- Cambiar `ResourceBase.files` a URI puede afectar consumidores externos que
  esperen paths; verificar API, scripts y clientes que no están en este
  checkout.
- El migrador no trata shapefile/rasters con sidecars como una transacción
  conjunta. Debe conservarse el original y migrar solo objetos individuales
  hasta definir el manifiesto lógico de cada formato compuesto.
- `Storage.save()` puede cambiar el nombre solicitado. El paquete informa el
  nombre real; la migración exige que el backend respete la clave objetivo.
- Reemplazo mediante API genérica de Storage no es atómico en todos los
  backends. Las claves versionadas son preferibles a sobrescribir objetos en
  uso por GeoServer.
- La compatibilidad Cloud Run depende de GCSFuse mounts, roles mínimos,
  `only-dir=assets`, identidad de ejecución y configuración GDAL. Terraform no
  demuestra por sí mismo que GDAL o todos los microservicios pueden leer.
- La ruta GCS y VSI es una configuración concreta de despliegue. El paquete
  sigue agnóstico; S3/u otros backends necesitarán su propia configuración VSI
  si la build de GDAL incluye handler y auth compatibles.

## Decisiones de inventario

1. Nuevas referencias durables apuntan a alias Django y key; una ruta temporal
   nunca se persiste.
2. `datasets`, `media` y `legacy_assets` son aliases separados por clase de
   dato y compatibilidad histórica.
3. VSI es una capacidad explícita, hoy solo de lectura; no una deducción
   automática del nombre del backend.
4. El local filesystem es un backend válido en VM/producción cuando el
   volumen es persistente. El paquete no requiere una cuenta cloud.
5. GeoServer se resuelve en su runtime independiente: hoy, bucket GCS
   montado read-only en Cloud Run; no comparte código Python.
6. No se realizan migraciones de esquema. El campo string existente guarda
   URIs y el lector temporal entiende rutas históricas.
