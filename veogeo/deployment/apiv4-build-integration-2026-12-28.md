# Base de builds `apiv4` (2026-12-28)

## Alcance de la API

La inspección inicial de `veogeo/geoserver-cloud:apiv4` no encontró llamadas de
la aplicación o los overlays mantenidos a `/api/` ni `/api/v2/` de GeoNoXT.
GeoServer Cloud conserva su integración OAuth/OIDC y queda en la verificación
de imágenes y servicios, sin repetir el inventario de endpoints de GeoNoXT.

El wheel de MapStore todavía registra `oidc/config`, `reqrules` y el router
del cliente bajo `/api/v2/`; sus reglas de solicitud incluyen esa ruta. El
despliegue de esta base conserva la compatibilidad de API v2 mientras se
inicia la migración de llamadas hacia API v4. GeoNoXT ya publica el esquema
`/api/v4/openapi.json`.

## Procedencia de MapStore

- Rama `veogeo/geonoxt-mapstore-client:apiv4`, commit fusionado
  `74e81f8cdc44c5f2659c37f6f7e2d681d20e0c31`.
- GitHub Actions `52193037974`: overlay, tests, lint, compilación y wheel
  publicados correctamente.
- Release `mapstore-client-5.1.0.dev0-74e81f8cdc44`; SHA-256 del wheel
  `7bddde3bc000731f189490e8747b41a031be21c158357c727c80d5c4f638f0c2`,
  comprobado contra `SHA256SUMS`.
- Gitlink MapStore2 `36e173bb52b05b7c7a5d2ae3717d95b3a7a90390`;
  las cuatro pruebas de URL con el overlay materializado pasaron.

El lock de GeoNoXT y el checksum del Dockerfile fijan este wheel. La
verificación local del lock y la composición del contexto Cloud Run pasaron
sin modificar el checkout ni el submódulo de MapStore2.

## Procedencia de GeoServer Cloud

- Rama `veogeo/geoserver-cloud:apiv4`, commit fusionado
  `9948204e1e3c9db1c3e12b316611e5b219b7db70`.
- GitHub Actions `52195949483`: build y pruebas completas en `amd64` y
  `arm64`, overlays, publicación de imágenes y manifiestos multi arquitectura
  correctos.
- Tag inmutable `apiv4-9948204e1e3c9db1c3e12b316611e5b219b7db70`.
  Se consultaron los manifiestos GHCR de los ocho servicios y se comprobó
  que cada descriptor `linux/amd64` coincide con el SHA-256 de su manifiesto.
  Los digests resultantes están fijados en ambos locks de GeoNoXT.
- El servicio ACL conserva su imagen y digest independientes. La promoción
  copia los manifiestos `linux/amd64` sin cambiar sus bytes y comprueba la
  configuración publicada en Artifact Registry.

El verificador local del lock pasó con el wheel publicado y los nuevos pins
de GeoServer Cloud. El contexto Cloud Run se materializó con los overlays
actuales. La validación del PR y el despliegue hacen las comprobaciones de
contenedor y servicios, respectivamente.

## Rama de despliegue de GeoNoXT

GeoNoXT sigue desplegándose desde PR fusionados en `cn-vg` mediante
`cloud-run-on-merge.yml`. Su federación de identidad de GCP está restringida
a esa rama y workflow; no hay un workflow manual equivalente al build de
GeoServer Cloud. El lock de esta rama puede fijar los builds `apiv4` de
MapStore y GeoServer Cloud sin cambiar la identidad del despliegue.
