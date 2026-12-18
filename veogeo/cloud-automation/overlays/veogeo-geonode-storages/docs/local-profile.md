# Perfil de filesystem local persistente

Este perfil local usa `FileSystemStorage`, volúmenes Docker nombrados y no
requiere credenciales cloud ni GDAL VSI. Cloud Run usa el mismo contrato de
aliases Django, pero configura `datasets` con el backend GCS y su bucket
dedicado; no reutiliza el mount local como almacenamiento de datasets.

La configuración de ejemplo está en
[`local-storage.env.example`](../local-storage.env.example). Ajusta las rutas
y el tamaño máximo según el almacenamiento disponible. No contiene secretos.

## Requisitos del filesystem

- GeoNoXT y cada worker de importación deben montar el mismo volumen durable
  con las mismas rutas para `MEDIA_ROOT`, `ASSETS_ROOT`, `datasets` y
  `VEOGEO_STORAGES_TEMP_ROOT`.
- El usuario del proceso debe poder leer y escribir en `media`, `datasets` y
  `temp`; `assets` requiere lectura para datos legacy.
- El directorio temporal debe ser privado y tener espacio para el staging
  concurrente. El límite de materialización aplica por objeto; el contexto de
  importación también limita el tamaño total de sus inputs.
- Un volumen local de una VM no permite distribuir workers en otras máquinas.
  Para réplicas en hosts distintos, el almacenamiento compartido debe ofrecer
  visibilidad y consistencia adecuadas a todos ellos.
- GeoServer Cloud no consume Django Storage. Monta la raíz de datasets en modo
  lectura en cada servicio Cloud que pueda abrir fuentes. Configura
  `VEOGEO_STORAGES_GEOSERVER` con el path visto por Java. Los assets históricos
  pueden montarse aparte, también en lectura.

## GDAL

Sin `VEOGEO_STORAGES_VSI`, las referencias se leen mediante Django Storage.
Cuando GDAL o un handler upstream necesita filename, el adaptador entrega el
path local persistente o materializa el objeto en `VEOGEO_STORAGES_TEMP_ROOT`
y lo limpia al terminar el contexto. Los formatos con sidecars pueden
requerir staging del conjunto completo. Añade una entrada VSI solo después de
confirmar que la build de GDAL incluye el handler, que la identidad puede
autenticarse sin claves embebidas y que el formato/operación fue validado.

## Puesta en marcha

El overlay incluye `docker-compose.local-storage.override.yml`. Combínalo con
`local-storage.env.example`; crea cuatro volúmenes persistentes nombrados para
media, datasets, legacy assets y staging temporal. Django y cada worker ejecutor
de Taskferry montan los mismos volúmenes bajo `/var/lib/geonoxt`. Los servicios GeoServer
Cloud que abren fuentes (`wfs`, `wms`, `wcs`, `wps`, `restconfig`, `gwc`) montan
datasets y assets históricos en solo lectura; los paths coinciden con
`VEOGEO_STORAGES_GEOSERVER`. No se configura el GeoServer clásico ni el gateway.
El servicio `geonoxt-storage-init` crea los directorios antes del arranque,
deja media/datasets/assets en `0770`, asigna los directorios Cloud a `GS_USER`
(por defecto `1000:1000`) y el root temporal en `0700`.

Compose fuerza `GEONODE_TASKFERRY_ENABLED=true`; su proveedor local de Taskferry
usa el worker existente Celery/Redis como backend de ejecución. GeoNoXT envía
las tareas mediante Taskferry; Celery solo ejecuta el trabajo ya despachado.

En Docker local, carga además el archivo de entorno normal del proyecto para
las variables base de Compose, y añade `local-storage.env.example` como segundo
`--env-file`. Los procesos corren con el usuario configurado por la imagen; en
la imagen GeoNoXT local actual es `root`. El staging usa directorios privados
por operación (`0700`) debajo de `VEOGEO_STORAGES_TEMP_ROOT`.

El override pide `VEOGEO_LOCAL_DATABASE_URL` y
`VEOGEO_LOCAL_GEODATABASE_URL`, ambas con el host del servicio local (por
ejemplo `db`). El `.env_dev` de este checkout usa `localhost`, que desde un
contenedor apunta al propio contenedor y hace fallar las migraciones; para
Compose sustituye el host por el alias de base de datos (`db`) conservando
usuario, contraseña y nombre de cada base. `VEOGEO_LOCAL_BROKER_URL` es
opcional (por defecto `redis://redis:6379/0`). Son conexiones a servicios
Docker locales; el perfil de storage no configura ni requiere credenciales
cloud. El healthcheck del worker consulta la app configurada en Celery,
evitando heredar el `localhost` del archivo
`.env_dev` para comprobar Redis.

En Cloud Run no se configura `FileSystemStorage` ni se monta ningún bucket en
GeoNoXT. Los aliases `default`/`media`, `datasets` y `legacy_assets` usan
`storages.backends.gcloud.GoogleCloudStorage` con la identidad de servicio:
`media` y `legacy_assets` conservan sus prefijos históricos en `application-data`,
y `datasets` escribe en `<project>-<prefix>-dataset-sources`. GDAL puede leer
datasets por `/vsigs/`. GeoServer Cloud es independiente de Django Storage y
monta GCSFuse en solo lectura para abrir sus fuentes por path: datasets en
`/mnt/geoserver-data` y assets históricos bajo `assets/` en
`/mnt/geonode-legacy-assets`. Los volúmenes Docker nombrados de este documento
solo son el backend filesystem del perfil local Compose; no representan el
backend de Cloud Run. El staging temporal de GeoNoXT es local por instancia en
`/tmp/veogeo-storages`, no almacenamiento durable.

1. Combina el override con `docker-compose.geoserver-cloud-stack.yml`, configura
   las variables del ejemplo y recrea Django, cada worker y los servicios Cloud
   sin borrar volúmenes.
2. Ejecuta `check_veogeo_storage --alias datasets`. Para probar GDAL, pasa un
   raster existente con `--gdal-ref storage://datasets/<key>`.
3. Comprueba desde los servicios GeoServer Cloud que la ruta correspondiente existe y es legible.
   `check_veogeo_storage --geoserver-ref storage://datasets/<key>` puede
   comprobarlo si se ejecuta en un entorno con ese mount.
4. Reinicia una instancia y confirma que los objetos siguen presentes. Si hay
   varios workers, comprueba que una instancia puede leer el objeto escrito
   por otra.

Las nuevas cargas usan `datasets` y `media`; `legacy_assets` permite leer los
datos existentes durante el corte. No borres los originales ni migres assets
hasta tener backup de DB y archivos y revisar el manifest de
`migrate_asset_storage`.
