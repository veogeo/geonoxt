# veogeo-geonode-storages

Overlay implementado para que GeoNoXT use Django `STORAGES` como autoridad de
persistencia de archivos y seleccione el mecanismo de acceso que requiere cada
consumidor. La distribución Python se llama `veogeo-geonode-storages` y se
importa como `veogeo_geonode_storages`. Los proveedores (filesystem, S3, GCS u
otro compatible) los configura Django; este paquete no duplica drivers.

Los cambios de GeoNoXT viven en el patch del overlay. La configuración de
lectura de GeoServer vive en la parte de infraestructura Cloud Run y es
independiente del paquete Python. No se modifica el checkout fuente
`audit-sources/geonoxt`.

## Diseño

```mermaid
flowchart TB
    GN["GeoNoXT"] --> MOD["veogeo-geonode-storages"]
    MOD --> REF["StorageRef alias/key"]
    MOD --> API["Django STORAGES"]
    MOD --> VSI["GDAL VSI explícito"]
    MOD --> TMP["Path local contextual"]
    API --> LOCAL["Filesystem persistente"]
    API --> REMOTE["Backend remoto Django"]
    GN --> PUB["Publicación"]
    PUB --> GS["GeoServer"]
    GS --> MOUNT["Fuente GCS read-only montada"]
```

- Las referencias durables son `storage://alias/key`; no guardan rutas de
  contenedor ni credenciales.
- El paquete ofrece operaciones estándar (`open`, `save`, `delete`, `exists`,
  `size`, URL/listado cuando el backend lo admite), materialización temporal
  acotada y resolutores explícitos para GDAL y GeoServer.
- VSI está implementado como capacidad configurable de lectura. No se
  habilitaron escrituras GDAL remotas ni se afirma que todo formato/driver
  funcione con VSI.
- Cuando una biblioteca necesita un filename, `local_path()` devuelve una ruta
  persistente del backend local o materializa un objeto remoto dentro de un
  contexto que elimina el temporal.
- El perfil local usa `FileSystemStorage` sobre volúmenes Docker locales. En
  Cloud Run, GeoNoXT usa Django `GoogleCloudStorage` para `default`, `media`,
  `datasets` y `legacy_assets`; no monta buckets como filesystem.
- GeoServer Java no usa Django Storage ni este paquete. En Cloud Run monta por
  GCSFuse, en solo lectura, el bucket de datasets y la ruta de assets históricos
  que necesita para abrir fuentes por filesystem. Esos mounts son exclusivos de
  GeoServer Cloud.
- Los estáticos quedan fuera: los maneja WhiteNoise.

## Cobertura y límites actuales

- Assets, referencias `LocalAsset.location`, subida de documentos, descarga
  ZIP del proxy, thumbnail de documentos, miniaturas generales, EXIF,
  `ResourceBase.files`, harvesting, backup/restore y limpiezas seleccionadas
  están conectados al adaptador en el patch.
- El comando de migración copia assets individuales, valida tamaño/checksum,
  registra manifest y ofrece rollback. No convierte colecciones de sidecars
  como una unidad lógica.
- La API de importación guarda las subidas en el alias Django configurado antes
  de encolar el trabajo y transmite referencias `storage://` en
  `ExecutionRequest`. Cada worker crea su propio staging privado para los
  handlers upstream que todavía requieren filenames; los archivos derivados
  se guardan en storage antes de pasar a otra tarea. No se transmite un path
  temporal entre workers.
- ZIP, XLSX, shapefiles/sidecars y parte del flujo GDAL/OGR siguen usando
  archivos locales durante la tarea porque los handlers upstream esperan
  rutas. La integración GDAL VSI cubre la lectura de metadatos raster donde el
  backend/driver lo admite, con fallback al mismo archivo staged. No se afirma
  que todas las operaciones GDAL/OGR puedan operar sin disco.
- La ruta principal de importación ya no usa `StorageManager` para persistir o
  transferir archivos entre tareas. Quedan usos de compatibilidad en flujos
  heredados, incluido el endpoint de actualización de metadatos de capas.
- El despliegue Cloud Run del workspace configura `datasets` con Django
  `GoogleCloudStorage`, GDAL `/vsigs/` y el acceso read-only de GeoServer por
  GCSFuse en `deployments/cloud-run/main.tf`. El materializador de la imagen
  existente, `deployments/cloud-run/overlays/geonode-cloud-runtime/prepare_context.py`,
  aplica el patch de storage, copia el paquete e instala `requirements-gcs.txt`
  como parte del build Cloud Run que ya usa GeoNoXT. No se agrega otro
  Dockerfile ni otra ruta de build. La revisión activa `geonoxt-dev-geonode-00046-92z`
  fue comprobada con los cuatro aliases y con lectura por el mount de GeoServer.
- El contrato de backup incluye objetos referenciados por assets, `files` y
  `thumbnail_path`; no reemplaza ni altera la restauración integral de la base
  de datos.

## Archivos principales

- El adaptador en `packages/veogeo-geonode-storages/src/` es la fuente única
  para el import `veogeo_geonode_storages` del checkout. El enlace en la raíz
  conserva los imports existentes; el materializador copia archivos reales.
- `source/veogeo_geonode_storage_overlay/` es la variante Cloud Run. La
  variante local/Compose está en `veogeo/src/veogeo_geonode_storage_overlay/`.
  No son copias intercambiables: la primera añade integración con Taskferry.
- [Diseño, decisiones y diagramas](docs/design.md)
- [Inventario de call-sites](docs/inventory.md)
- [Estado de implementación y pasos para integración/verificación](docs/implementation-plan.md)
- [Configuración local con filesystem persistente](docs/local-profile.md)
- Patch GeoNoXT: `patches/geonoxt-storage-integration.patch`
- Cloud Run thumbnail persistence and URL behavior:
  `patches/geonoxt-cloud-runtime-storage.patch` and
  `patches/geonoxt-thumbnail-storage.patch`.
- Cloud Run thumbnail error propagation:
  `patches/geonoxt-thumbnail-errors.patch`; it is applied after the storage
  and URL patches so failed writes cannot be reported as successful saves.
- Script idempotente para aplicar/materializar: `apply-overlay.sh <checkout-geonoxt>`
- Paquete Python: `packages/veogeo-geonode-storages/`
- Pruebas unitarias: `packages/veogeo-geonode-storages/tests/`
- Integración de consumidores y backup: `source/veogeo_geonode_storage_overlay/`
- Comandos de migración: `source/geonode/assets/management/commands/`
- Verificación dentro del runtime existente: `check_veogeo_storage` (incluido
  al aplicar el overlay; no añade un servicio ni un recurso Cloud Run).
- Configuración Cloud Run compartida en este workspace:
  `deployments/cloud-run/main.tf` (el archivo no forma parte del paquete Python).

## Aplicación

Para `cn-vg`, el flujo mantenido es `veogeo/apply-overlay.sh` y, en Cloud Run,
`deployments/cloud-run/overlays/geonode-cloud-runtime/prepare_context.py`.
El siguiente aplicador directo se conserva para checkouts antiguos compatibles
con sus parches. Sus parches de integración ya no aplican íntegramente sobre
el `cn-vg` actual; no debe usarse como preparación del build actual.

```bash
./overlays/veogeo-geonode-storages/apply-overlay.sh /path/to/geonoxt
```

En un checkout compatible, el script aplica los parches, copia el paquete y el
módulo integrador, y materializa los management commands y requirements GCS.
Sustituye los enlaces de compatibilidad por directorios reales en el destino.
No se aplicó a `audit-sources/geonoxt`. El runtime local solo necesita el alias
`FileSystemStorage` y un directorio persistente si los datos deben sobrevivir
reinicios. El perfil GCS también instala
`-r veogeo-storage-requirements-gcs.txt`. Ambos deben cargar la configuración
`VEOGEO_*` adecuada. Antes de usarlo en producción aún se requiere validar de
extremo a extremo con workers independientes, comprobar los formatos
compuestos y ejecutar el plan de migración en modo dry-run.
