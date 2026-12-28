# Sync de `cn-vg` con GeoNode `master` (2026-12-27)

## Referencias

- Base de `cn-vg`: `2aa646688575bb75aa37e0b1e79384811ef6356f`.
- Upstream integrado: `6aaf19e55fd05fc113b4d88b0732a07db05a0420`.
- Base de contenido upstream más próxima al fork: `a585d494a46a3da934c7cdf18fbc7ac1f400b847`.
- El commit de integración tiene `cn-vg` y `master` como padres. La base de
  contenido permitió conciliar los cambios nuevos sin reemplazar las
  integraciones VeoGeo conservadas en el árbol.

## Conciliación

El delta upstream desde la base de contenido afecta 72 rutas. La comparación
de cada ruta con el árbol integrado confirma que 61 coinciden con `master`.
Diez conservan cambios VeoGeo además de las modificaciones upstream. Se
mantiene `.env.sample` de `cn-vg` y no se incorpora el delta de archivos
`.env*` a la integración, según las reglas de entrega del proyecto.

En la importación ráster, se identifica el archivo principal por su nombre
antes de convertir la ubicación con Django Storage o de actualizar la
referencia del almacén COG en GeoServer. Así, un SLD que aparezca primero en
el activo no se publica como ráster. En el orquestador, los hooks nuevos de
`started`, `failed`, `partially_failed` y `completed` conviven con la
persistencia de parámetros y la limpieza de archivos temporales del overlay.
Los hooks de finalización se ejecutan antes de limpiar el staging.

Se adaptaron cuatro parches ordenados al nuevo contexto:
`geonode-cloud-overlay.patch`, `geonode-taskferry-simple-tasks.patch`,
`geonode-taskferry-upload-harvesting.patch` y
`geonode-cog-publication.patch`. El parche de dependencias Taskferry conserva
su objetivo Django 6 y acepta los nuevos pines de upstream. Los pines de
`lxml` y `cryptography` del contexto Cloud Run coinciden con el proyecto
materializado. Su checksum se actualizó en el lock de release para que el
guard de GitHub Actions valide el archivo nuevo.

## Verificación

Los 41 parches aplican en el orden de `veogeo/patches/order.txt` mediante
`veogeo/deployment/materialize_overlay.py`. La composición
`veogeo/cloud-automation/deployments/cloud-run/overlays/geonode-cloud-runtime/prepare_context.py`
termina y valida el contexto de imagen sin archivos `.env*`. Las pruebas del
guard del contexto (5), de la caché estática (2), del adaptador de
almacenamiento (42) y de contenido 3D Tiles (2) pasan. También se analizaron
las sintaxis de los módulos de importación afectados en la fuente Cloud Run
materializada. La construcción de la imagen y los contratos API se ejecutaron
en CI antes de promover el merge a `cn-vg`.

## Verificación del despliegue

El merge inicial expuso un fallo del importador 3D en Cloud Run. La prueba
de carga aceptaba el ZIP, pero el trabajo asíncrono terminaba en estado
fallido. El `master` incorporó migraciones de esquema nuevas; el flujo de
publicación solo migraba la base de datos temporal de los tests. El workflow
ahora ejecuta las migraciones de las bases `default` y `datastore` con la
imagen candidata antes de actualizar el servicio.

Tras ese ajuste, el workflow de GitHub Actions
[`52186173807`](https://github.com/veogeo/geonoxt/actions/runs/52186173807)
terminó correctamente. Pasaron la suite de aceptación en Cloud Run, la
sincronización de roles, las sondas de 3D, ráster y exportaciones, la
comprobación de exportaciones en Chrome, WMS y el catálogo con interacción
táctil. Las rutas públicas `/api/v2/datasets/54/`, `/api/v2/maps/65/`,
`/api/v4/openapi.json` y `/catalogue/` devolvieron HTTP 200 después del
despliegue. El resultado confirma el funcionamiento de la revisión
integrada; no atribuye el fallo anterior a una migración concreta sin
el registro del importador.
