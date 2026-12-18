# Diseño y decisiones: `veogeo-geonode-storages`

## Objetivo y alcance

`veogeo-geonode-storages` conecta flujos de GeoNoXT con la registry `STORAGES`
de Django y adapta el acceso para consumidores que requieren algo más que un
stream: GDAL/VSI, filesystem compartido o una ruta local dentro de un contexto
temporal.

El paquete no implementa proveedores cloud, no mantiene un segundo manager con
backends propios y no entra al runtime Java de GeoServer. La configuración de
S3, GCS u otro proveedor pertenece al backend Django instalado/configurado en
cada despliegue. El perfil local usa `FileSystemStorage` y puede ser válido en
producción si el filesystem es persistente y cumple disponibilidad/compartición
requeridas.

El patch del consumidor GeoNoXT, el paquete y la configuración independiente
de GeoServer son piezas distintas. Estáticos están fuera del alcance porque
se sirven con WhiteNoise.

## Arquitectura

```mermaid
flowchart TB
    APP["Flujos GeoNoXT"] --> MOD["StorageAccess"]
    MOD --> REF["StorageRef"]
    MOD --> DJ["Django STORAGES registry"]
    MOD --> VSI["VSI configurado"]
    MOD --> TMP["Materializador contextual"]
    DJ --> FS["Filesystem persistente"]
    DJ --> CLOUD["Backend Django remoto"]
    VSI --> GDAL["GDAL/OGR"]
    TMP --> LOCAL["Path local acotado"]
    APP --> PUB["Publicación GeoNoXT"]
    PUB --> GS["GeoServer separado"]
```

La clase implementada se llama `StorageAccess` (no `StorageFacade`). Cada
operación resuelve el alias mediante Django. Para publicación, otro mapping
traduce la referencia al path/URI visible para GeoServer.

## Contratos

### Referencia lógica

`StorageRef(storage, name)` identifica alias Django y key relativa. Su forma
string para campos existentes es `storage://alias/key`. No incluye credenciales,
URL firmada, ruta de contenedor, bucket/provider específico o path temporal.
`LocalAsset.location` conserva la lista de strings y `ResourceBase.files`
conserva su tipo, aunque las nuevas escrituras usan URI lógica. La
compatibilidad de serialización no garantiza que clientes externos que esperen
paths funcionen sin cambio.

```text
storage://datasets/assets/<asset-id>/<object-id>/source.tif
```

La abstracción no copia bytes al cambiar el backend de un alias. Para mover
objetos se usa procedimiento de migración con copia/checksum y conmutación de
referencias.

### Operaciones implementadas

| Capacidad | API | Límites actuales |
| --- | --- | --- |
| Operaciones de objeto | `open/save/delete/exists/size/url` | Dependen de la semántica del backend Django. |
| Listado | `listdir` | Puede no estar soportado; consumidores deben tener alternativa por DB/referencias. |
| Ruta local | `local_path(ref)` | Devuelve path real si backend local; si es remoto, copia a temporal bajo límites configurados. Solo válido dentro del contexto. |
| GDAL/VSI | `gdal_vsi_uri(ref, operation="read")`, `gdal_dataset()` | Mapping explícito por alias; solo lectura remota. Integrado en lectura de metadatos raster; el handler/driver debe soportarlo. |
| URI para GeoServer | `geoserver_uri(ref)` | Mapping separado de Django. La configuración Cloud Run actual apunta a mounts GCSFuse; no hay cliente Java multi-cloud. |
| Sustitución | `replace(ref, stream)` | Copia staging/respaldo y restaura ante error; no declara atomicidad universal del backend. Preferir keys inmutables/versionadas. |

Los errores son tipados para referencia inválida, backend no configurado,
capacidad no soportada y objeto inexistente. La autenticación del proveedor se
configura en la identidad/runtime y no se serializa en referencias.

## Lectura GDAL y VSI

```mermaid
sequenceDiagram
    participant Flow as "Consumidor GeoNoXT"
    participant Adapter as "StorageAccess"
    participant Store as "Django Storage"
    participant GDAL as "GDAL/OGR"
    participant VSI as "Handler VSI remoto"
    Flow->>Adapter: solicitar lectura de StorageRef
    alt mapping VSI presente
        Adapter-->>Flow: URI VSI sin secretos
        Flow->>GDAL: abrir URI
        GDAL->>VSI: lecturas remotas requeridas
        VSI-->>GDAL: bloques de datos
    else path convencional requerido
        Adapter->>Store: open(key)
        Store-->>Adapter: stream
        Adapter-->>Flow: path dentro de contexto local_path
        Flow->>GDAL: abrir filename
    end
```

`/vsigs/` u otro VSI puede evitar descargar el objeto completo cuando driver,
formato y operación soportan lectura remota. No promete cero I/O local: GDAL,
drivers o algoritmos pueden crear cachés, índices, sidecars y temporales.
Escrituras VSI no están habilitadas. El paquete ofrece un mecanismo de acceso;
no declara automáticamente compatible un handler ni reescribe los importadores.

La subida persiste primero los objetos en Django Storage. Las tareas de
importación reciben referencias y cada worker materializa sus propios archivos
en un directorio temporal privado; los archivos derivados se guardan como
referencias antes de encolar tareas posteriores. Vector, ZIP, XLSX y sidecars
siguen usando filesystem dentro de cada operación porque los handlers
upstream requieren filenames. La lectura de metadatos raster intenta VSI y
usa el mismo archivo local como fallback. El path local nunca es la identidad
durable ni cruza una frontera entre workers.

## Paths y archivos temporales

```python
with storage_access.local_path(ref, purpose="document-thumbnail") as filename:
    render(filename)
```

Para filesystem persistente, el backend puede entregar su path real. Para un
backend remoto, se usa un nombre temporal único bajo
`VEOGEO_STORAGES_TEMP_ROOT`, con permisos privados, límite de bytes y borrado al
salir del contexto. El límite se configura por entorno. El proceso no debe
retener el path ni pasarlo a otra instancia/worker.

## Aliases y datos históricos

- `datasets`: fuentes subidas/publicables nuevas.
- `media`: media y thumbnails.
- `legacy_assets`: lector temporal de archivos históricos bajo `ASSETS_ROOT`.
- `default` y `staticfiles`: aliases requeridos por Django/WhiteNoise.

### Thumbnails

`thumbnail_path` guarda la referencia durable `storage://media/...`; `thumbnail_url`
no guarda URLs firmadas ni URLs del backend para los thumbnails administrados.
La API y el catálogo exponen una ruta estable de GeoNoXT que transmite el objeto
desde Django Storage después de verificar el permiso `view_resourcebase` del
recurso. Las imágenes remotas explícitas conservan su URL. La lectura reconoce
referencias y rutas locales históricas para permitir la transición; los enlaces
locales duplicados se eliminan al regenerar el thumbnail.

`legacy_assets` preserva acceso a datos existentes durante la transición; no es
el destino de nuevas fuentes. El comando de migración actual migra archivos
individuales, mantiene origen y valida tamaño/checksum. Assets con sidecars o
directorios no se migran como grupo.

## GeoServer: consumidor independiente

GeoServer Java no puede consumir directamente Django `Storage`. La integración
Cloud Run actual hace que GeoNoXT escriba los datasets en bucket dedicado y
monta ese bucket en modo lectura para los microservicios que necesitan una
ruta filesystem. Los assets históricos se montan aparte con `only-dir=assets`
y autorización limitada a ese prefijo. Esto no demuestra que el montaje sea
apropiado para todos los datastores ni constituye un adaptador Java
multi-cloud.

```mermaid
sequenceDiagram
    participant GN as "GeoNoXT"
    participant Ref as "StorageRef / Django STORAGES"
    participant Pub as "Publicador GeoNoXT"
    participant GS as "GeoServer Cloud"
    participant Bucket as "Bucket fuente"
    GN->>Ref: guardar dataset
    Ref-->>GN: alias y key
    GN->>Pub: resolver referencia y formato
    Pub->>GS: configurar fuente visible para GeoServer
    GS->>Bucket: lectura por mount de solo lectura
```

`pgconfig` mantiene configuración/catálogo y GWC BlobStore mantiene caché de
teselas; ninguno es el storage de archivos fuente. Para otro proveedor o
runtime se debe elegir datastore remoto compatible por formato o diseñar y
probar una integración Java específica. El paquete Python no decide esto.

## Decisiones (ADR)

| ID | Decisión | Motivo/implicación |
| --- | --- | --- |
| ADR-001 | Nombre de distribución `veogeo-geonode-storages`; import `veogeo_geonode_storages` | Evita apropiarse del nombre upstream y mantiene namespace propio. |
| ADR-002 | Django `STORAGES` es autoridad de persistencia | Reutiliza backends y configuración Django; evita duplicar drivers/credenciales. |
| ADR-003 | Persistir alias/key, no path | Una referencia sigue siendo válida entre instancias y despliegues; el movimiento de bytes requiere migración explícita. |
| ADR-004 | VSI es capacidad explícita, de lectura | No todo driver o backend soporta acceso aleatorio/remoto ni escritura. |
| ADR-005 | `local_path` tiene ciclo de vida contextual | Algunas APIs exigen filesystem; el path temporal no se convierte en identidad durable. |
| ADR-006 | GeoServer se resuelve aparte | Es Java y usa contratos de datastore/runtime distintos. Cloud Run usa montaje GCSFuse read-only como compatibilidad. |
| ADR-007 | Local filesystem continúa siendo backend válido | Producción sin cuenta cloud sirve si el volumen es durable y compartido cuando haga falta. |
| ADR-008 | Sin migraciones de esquema iniciales | Los campos existentes siguen siendo listas/strings; su valor nuevo puede ser URI y los lectores reconocen paths históricos. |
| ADR-009 | Estáticos fuera del módulo | WhiteNoise ya los resuelve. |

## Propiedades y límites no resueltos

- El paquete sirve a proveedores Django configurados, pero la matriz de
  compatibilidad de cada backend/driver/VSI necesita verificación runtime.
- Los procesos de ingestión/validación de GeoNoXT conservan staging local por
  tarea. Falta validar que formatos compuestos y tareas distribuidas funcionen
  con los backends y workers productivos seleccionados.
- La API de Storage no garantiza atomicidad transaccional para reemplazos ni
  listado portable; se prefieren claves versionadas y referencias DB.
- Backup de objetos y restauración de DB deben coordinarse como operación
  consistente.
- `deployments/cloud-run/main.tf` del workspace configura `STORAGES`, VSI,
  bucket de datasets y mounts GCSFuse read-only para GeoServer. No se ha
  ejecutado ni verificado lectura real desde Django/GDAL/GeoServer.
- Todo cambio de aplicación vive como overlay/patch; no se modifica upstream.
