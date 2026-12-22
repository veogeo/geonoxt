# Seguimiento de incidencias

## Migración de APIs GeoNode y documentación

- [#189](https://github.com/veogeo/geonoxt/issues/189) · Abierta. Registro de rutas Tastypie, Dynamic REST y DRF hacia v4, diferencias de contrato y propuesta de separar `API_LOCKDOWN` de la documentación. La migración y los cambios de configuración quedan pendientes.

## Entrega verificada: exportaciones WFS

- [#185](https://github.com/veogeo/geonoxt/issues/185) · Cerrada tras [despliegue limpio](https://github.com/veogeo/geonoxt/actions/runs/50931182282).
- Los [PR 186](https://github.com/veogeo/geonoxt/pull/186) y [187](https://github.com/veogeo/geonoxt/pull/187) dimensionan el catálogo WFS y verifican el límite SQL mediante el job existente. WFS pasó de 2 a 8 conexiones para 4 solicitudes concurrentes; el presupuesto es 154 de 160.
- [Exportaciones](https://console.cloud.google.com/run/jobs/executions/details/us-central1/geonoxt-content-lab-q4lpf?project=geonoxt-dev-1): 15 formatos WFS y GeoPackage correctos; CSV 200 al primer intento. [Prueba concurrente](https://console.cloud.google.com/run/jobs/executions/details/us-central1/geonoxt-content-lab-hzjgs?project=geonoxt-dev-1): 12 de 12 solicitudes con cuatro trabajadores.
- GeoNoXT [4478e7c8](https://github.com/veogeo/geonoxt/commit/4478e7c828992db6c84ee25f74c344b54db25096), imagen `sha256:af1dd23357575c308798454e344ddbc41ce19f500f1e6a01801ac748e0237bfd`; GeoServer Cloud `cea783d3f5b7fd9a83fbe2432d84f5410832dbfb` y MapStore `3efde1b89713b9bd2121aca6152902a77346bb9e`. CI y ejecución se verificaron por separado.

## Entrega anterior verificada

Se verificaron las revisiones desplegadas y se registraron las correcciones en cada incidencia. Los resultados de CI y de ejecución se enlazan por separado.

- [GeoNoXT, fuente de la imagen](https://github.com/veogeo/geonoxt/commit/8700951304a3af1ca0e9f85f545817a09346d5a1).
- Imagen `us-central1-docker.pkg.dev/geonoxt-dev-1/geonoxt-dev-images/geonoxt@sha256:8840984d72b61a2e0f6cad77bec8d9e24bfbd5fa70ceb70ef898f2e0428915cf`.
- [Compilación y prueba del candidato WCS](https://github.com/veogeo/geonoxt/actions/runs/50786886993).
- [Publicación de GeoServer Cloud](https://github.com/veogeo/geoserver-cloud/actions/runs/50852224200) y [publicación de MapStore](https://github.com/veogeo/geonoxt-mapstore-client/actions/runs/50740441125).
- Se usaron `verify-environment-lock.py` y `build-local-image.sh` en Actions. El despliegue limpio reutilizó el digest verificado y creó revisiones nuevas de GeoNoXT y GeoServer.
- [MapStore 3efde1b89713](https://github.com/veogeo/geonoxt-mapstore-client/commit/3efde1b89713b9bd2121aca6152902a77346bb9e) y [GeoServer Cloud cea783d3f5b7f](https://github.com/veogeo/geoserver-cloud/commit/cea783d3f5b7fd9a83fbe2432d84f5410832dbfb).
- [Despliegue limpio](https://github.com/veogeo/geonoxt/actions/runs/50861113989/attempts/2) y [navegador con OIDC lento y COG](https://github.com/veogeo/geonoxt/actions/runs/50743399562).
- La comprobación entre revisiones de gateway y WebUI verificó la sesión y la página ACL.

| Repositorio | Incidencia | Estado |
| --- | --- | --- |
| geonoxt | [#185 · Evitar saturación del catálogo WFS durante exportaciones concurrentes](https://github.com/veogeo/geonoxt/issues/185) | Cerrada |
| geonoxt | [#176 · Evitar que la primera exportación ráster falle por el arranque de WCS](https://github.com/veogeo/geonoxt/issues/176) | Cerrada |
| geonoxt | [#170 · Invalidar permisos anónimos cuando Guardian no enumera los recursos visibles](https://github.com/veogeo/geonoxt/issues/170) | Cerrada |
| geonoxt | [#168 · Verificar entrada directa en frío y disponibilidad de impresión tras reinicios](https://github.com/veogeo/geonoxt/issues/168) | Cerrada |
| geonoxt | [#159 · Corregir el contrato de roles administrativos de GeoServer](https://github.com/veogeo/geonoxt/issues/159) | Cerrada |
| geonoxt | [#152 · El visor de documentos devuelve HTML vacío y PDF con MIME genérico](https://github.com/veogeo/geonoxt/issues/152) | Cerrada |
| geonoxt | [#150 · Investigar el origen del desfase de la secuencia de ResourceBase](https://github.com/veogeo/geonoxt/issues/150) | Cerrada |
| geonoxt | [#145 · Alinear requisitos declarados de Django en las dependencias activas](https://github.com/veogeo/geonoxt/issues/145) | Cerrada |
| geonoxt | [#119 · Coordinar compilación y despliegue de las tres ramas cn-vg en GitHub Actions](https://github.com/veogeo/geonoxt/issues/119) | Cerrada |
| geonoxt | [#106 · GeoServer Cloud y GeoNoXT usan almacenamiento y rutas inconsistentes](https://github.com/veogeo/geonoxt/issues/106) | Cerrada |
| geonoxt | [#103 · Miniaturas privadas se descargan de nuevo en cada apertura](https://github.com/veogeo/geonoxt/issues/103) | Cerrada |
| geonoxt | [#85 · Catalogue viewer: 3D imagery zoom and ArcGIS extent failures](https://github.com/veogeo/geonoxt/issues/85) | Cerrada |
| geonoxt | [#83 · 3D Tiles uploads derive false geographic extents from local coordinates](https://github.com/veogeo/geonoxt/issues/83) | Cerrada |
| geonoxt | [#27 · [GNX-GS-004] GeoServer Cloud WebUI no ofrece login OIDC](https://github.com/veogeo/geonoxt/issues/27) | Cerrada |
| geonoxt | [#26 · Completar la paridad de ACL y retirar la compatibilidad heredada de GeoFence](https://github.com/veogeo/geonoxt/issues/26) | Cerrada |
| geonoxt-mapstore-client | [#35 · Evitar espera duplicada de configuración OIDC durante el arranque](https://github.com/veogeo/geonoxt-mapstore-client/issues/35) | Cerrada |
| geonoxt-mapstore-client | [#30 · Render PDF document previews without a native browser PDF viewer](https://github.com/veogeo/geonoxt-mapstore-client/issues/30) | Cerrada |
| geonoxt-mapstore-client | [#19 · Triage and remediate MapStore client dependency advisories](https://github.com/veogeo/geonoxt-mapstore-client/issues/19) | Cerrada |
| geonoxt-mapstore-client | [#18 · Send the active OIDC JWT to GeoNode APIs](https://github.com/veogeo/geonoxt-mapstore-client/issues/18) | Cerrada |
| geonoxt-mapstore-client | [#16 · Use the active OIDC issuer's JWT access token for OGC requests](https://github.com/veogeo/geonoxt-mapstore-client/issues/16) | Cerrada |
| geonoxt-mapstore-client | [#15 · Callback OIDC bloquea el catálogo y fuerza inicio de sesión](https://github.com/veogeo/geonoxt-mapstore-client/issues/15) | Cerrada |
| geonoxt-mapstore-client | [#14 · WFS-T pierde QName o envía Bearer vacío](https://github.com/veogeo/geonoxt-mapstore-client/issues/14) | Cerrada |
| geonoxt-mapstore-client | [#13 · Editor de estilos pierde el contexto del dataset y el descubrimiento de formatos](https://github.com/veogeo/geonoxt-mapstore-client/issues/13) | Cerrada |
| geonoxt-mapstore-client | [#12 · URLs de teselas cambian al volver a abrir el mismo dataset](https://github.com/veogeo/geonoxt-mapstore-client/issues/12) | Cerrada |
| geonoxt-mapstore-client | [#11 · Rutas de visor y cámara incorrectas para 3D Tiles y COG](https://github.com/veogeo/geonoxt-mapstore-client/issues/11) | Cerrada |
| geonoxt-mapstore-client | [#9 · Solicitudes OGC al GeoServer propio pasan innecesariamente por proxy](https://github.com/veogeo/geonoxt-mapstore-client/issues/9) | Cerrada |
| geoserver-cloud | [#44 · Evitar la carrera al inicializar el almacén de claves en lecturas WFS concurrentes](https://github.com/veogeo/geoserver-cloud/issues/44) | Cerrada |
| geoserver-cloud | [#32 · Make the ACL Data Access Rules page compatible with strict Content Security Policy](https://github.com/veogeo/geoserver-cloud/issues/32) | Cerrada |
| geoserver-cloud | [#31 · Accept standard JWT access tokens and bridge validated identity to GeoServer security](https://github.com/veogeo/geoserver-cloud/issues/31) | Cerrada |
| geoserver-cloud | [#30 · Make the optional WebUI OIDC filter initializer idempotent](https://github.com/veogeo/geoserver-cloud/issues/30) | Cerrada |
| geoserver-cloud | [#28 · Remove gateway opaque-token expectations after moving JWT validation to GeoServer services](https://github.com/veogeo/geoserver-cloud/issues/28) | Cerrada |
| geoserver-cloud | [#21 · Teselas GWC se vuelven a transferir al navegador](https://github.com/veogeo/geoserver-cloud/issues/21) | Cerrada |
| geoserver-cloud | [#20 · Sesiones de gateway y WebUI se pierden entre instancias](https://github.com/veogeo/geoserver-cloud/issues/20) | Cerrada |
| geoserver-cloud | [#18 · Impresión WebUI y MapFish fallan en la imagen Cloud](https://github.com/veogeo/geoserver-cloud/issues/18) | Cerrada |

### Continuidad de Codex Cloud

La configuración guardada geonoxt-mapstore-client figura como no ejecutable y usa master/main. La [guía de continuidad](https://github.com/veogeo/geonoxt/blob/cn-vg/reports/CODEX-CLOUD-HANDOFF.md) recoge la configuración cn-vg necesaria. La lista de entornos no ofrece edición de esa configuración.

### Secuencia y caché verificadas

[#150](https://github.com/veogeo/geonoxt/issues/150) se cerró por mitigación verificada. El escritor histórico de la secuencia sigue sin atribución. La revisión de 88 registros PostgreSQL y de las operaciones administrativas de Cloud SQL no identificó al escritor anterior. Las dos colisiones muestran INSERT sin ID explícito. La secuencia activa y la inserción revertida se verificaron.

### Sesión entre revisiones

```text
SESSION_REVISION gateway geonoxt-dev-geoserver-c76109939a1 200 True
SESSION_REVISION gateway geonoxt-dev-geoserver-c94899661a1 200 True
SESSION_REVISION webui geonoxt-dev-geoserver-webui-c76109939a1 200 True
SESSION_REVISION webui geonoxt-dev-geoserver-webui-c94899661a1 200 True
SESSION_CROSS_REVISION_COMPLETE
```

- [Despliegue limpio final](https://github.com/veogeo/geonoxt/actions/runs/50861113989/attempts/2) y [PR 181](https://github.com/veogeo/geonoxt/pull/181) fijaron GeoServer Cloud y verificaron la reutilización local de WMS.
- [PR 180](https://github.com/veogeo/geonoxt/pull/180) protegió la secuencia de ResourceBase en el preflight y añadió reparación explícita. [Despliegue y prueba](https://github.com/veogeo/geonoxt/actions/runs/50846127396).
- [PR 46](https://github.com/veogeo/geoserver-cloud/pull/46) permitió cinco minutos de frescura en teselas anónimas y conservó la revalidación para solicitudes autenticadas. La prueba de Firefox en el mapa 65 registró cero bytes de red en las repeticiones.


## Revisión de incidencias del 19 de diciembre de 2026

Se revisaron 49 incidencias abiertas. Se cerraron 15, cuatro por sustitución del objetivo histórico. Las 34 restantes tienen evidencia, motivo y plan en su propia incidencia. El usuario autorizó esta revisión y el cierre con evidencia.

Se conservaron los servicios, permisos y recursos existentes. No se ejecutó Compose. Las correcciones preparadas se detallan al final de la revisión. Las pruebas de CI y de ejecución se distinguen en cada incidencia.

### Versiones y evidencia

- [Registro activo](https://github.com/veogeo/geonoxt/blob/cn-vg/deployments/cloud-run/overlays/geonode-cloud-runtime/environment.lock.json).
- MapStore [87c91bee5f8bfe84cdc78a3f0b8ab533eefa0a49](https://github.com/veogeo/geonoxt-mapstore-client/commit/87c91bee5f8bfe84cdc78a3f0b8ab533eefa0a49), wheel SHA256 `cdf79991473b300773ae98a4df7779d28ccbeea042e81cf206eea77b51a408ce`. MapStore2 `de200ae0bce68bd24e146e84acd981d48115e5ea`.
- GeoServer Cloud [bc9dfe032569d188be6f99f675fe4cc3f548c196](https://github.com/veogeo/geoserver-cloud/commit/bc9dfe032569d188be6f99f675fe4cc3f548c196). Base GeoNode `docker.io/geonode/geonode-base@sha256:9e4016861b222a064c504be0bccb09e5e478383a0ee0430aa8a7d05495f5f5e3`.
- [CI GeoServer](https://github.com/veogeo/geoserver-cloud/actions/runs/50244832675) completó la suite Maven en AMD64 y ARM64. [CI MapStore](https://github.com/veogeo/geonoxt-mapstore-client/actions/runs/50528907266) publicó la wheel.
- [Chrome con perfil nuevo](https://github.com/veogeo/geonoxt/actions/runs/50533729258/attempts/2) comprobó navegación pública. [Exportaciones Cloud](https://console.cloud.google.com/run/jobs/executions/details/us-central1/geonoxt-content-lab-lxksj?project=166414900085) verificaron GeoPackage.
- [Diagnóstico de autenticación](https://console.cloud.google.com/run/jobs/executions/details/us-central1/geonoxt-content-lab-g88sf?project=166414900085) emitió y validó JWT, comprobó el tipo de columna y agotó el tiempo en WMS. Se canceló ese diagnóstico tras el bloqueo. [Prueba OIDC](https://console.cloud.google.com/run/jobs/executions/details/us-central1/geonoxt-content-lab-vmqnd?project=166414900085) rechazó el JWT vencido y observó la redirección a login en dos solicitudes anónimas.

### Resultado por incidencia

#### geonoxt

- [#145 · Alinear requisitos declarados de Django](https://github.com/veogeo/geonoxt/issues/145) — **Abierta**. Tres distribuciones declaran Django anterior a 5.3 y el entorno usa Django 6.1.3. `pip check` dio el mismo resultado en las dos imágenes. **Plan** Verificar compatibilidad de las fuentes fijadas, ajustar las versiones o sus metadatos tras pruebas de autenticación, API y notificaciones, y promover los pines de forma coordinada.

- [#119 · Coordinar compilación y despliegue de las tres ramas cn-vg en GitHub Actions](https://github.com/veogeo/geonoxt/issues/119) — **Abierta**. Las tres compilaciones y Cloud Run se verificaron. El entorno guardado de Codex Cloud figura como no ejecutable y apunta a master/main en lugar de cn-vg. **Plan** Publicar una configuración con los tres repositorios en cn-vg, abrir una sesión y comprobar lectura de la rama, PR y Actions con su identidad. Mantener los secretos en el repositorio y no lanzar despliegues de prueba.
- [#117 · Handle OIDC `prompt=none` requests in GeoNode's OAuth validator](https://github.com/veogeo/geonoxt/issues/117) — **Cerrada, verificada**. El endpoint desplegado devolvió 302 al callback registrado con `login_required`, el mismo `state` y `no-store`. Un callback inválido recibió 400 sin redirección externa. Mantener las pruebas OIDC.
- [#116 · Normalize SITEURL when generating login URLs](https://github.com/veogeo/geonoxt/issues/116) — **Cerrada, verificada**. La configuración efectiva de Cloud Run tiene SITEURL con una sola barra y login/logout en /account/login/ y /account/logout/. Plan de mantenimiento. Conservar una prueba de normalización para URL base con y sin barra.
- [#115 · Align GeoNode Compose with the rebuilt local image tag](https://github.com/veogeo/geonoxt/issues/115) — **Cerrada, objetivo sustituido**. La etiqueta local de Compose del informe histórico quedó sustituida por el perfil con imagen fijada y build-local-image.sh. Las verificaciones actuales se hacen en Cloud Run. Plan de mantenimiento. Conservar las referencias del perfil y revisar el lock antes de construir. No se ejecutó Compose.
- [#114 · Exclude local credentials from the GeoNode Docker build context](https://github.com/veogeo/geonoxt/issues/114) — **Cerrada, verificada**. El contexto excluye `.env*` y rechaza archivos sensibles. Pasaron las pruebas del control, la materialización y la inspección de la imagen publicada. Mantener el control antes de construir.
- [#113 · Authenticate GeoNode APIs with the active OIDC JWT access token](https://github.com/veogeo/geonoxt/issues/113) — **Cerrada, verificada**. En Cloud Run la autenticación JWT de GeoNode aceptó un token firmado del emisor activo y rechazó uno inválido y uno vencido. Plan de mantenimiento. Mantener pruebas de firma, emisor, audiencia, caducidad y usuario activo sin cambiar el flujo de sesión.
- [#112 · Use the GeoNoXT MapStore client fork as GeoNode dependency](https://github.com/veogeo/geonoxt/issues/112) — **Cerrada, verificada**. El lock activo fija la revisión 87c91bee5f8b de la bifurcación VeoGeo y el SHA256 de su wheel. El workflow verifica fuente y checksum antes de materializarla; el despliegue asociado terminó. Plan de mantenimiento. Mantener la promoción mediante lock y no instalar desde una rama mutable.
- [#111 · Remove GeoServer Cloud opaque-token introspection after JWT migration](https://github.com/veogeo/geonoxt/issues/111) — **Cerrada, verificada**. La matriz WMS, WFS, WPS, WCS, GWC y REST aceptó JWT válido y rechazó inválido y vencido. El perfil Cloud no contiene la introspección heredada; el perfil no Cloud conserva su ruta. Mantener las pruebas de ambas rutas.
- [#110 · Issue signed OIDC JWT access tokens for GeoServer Cloud](https://github.com/veogeo/geonoxt/issues/110) — **Cerrada, verificada**. GeoNode emitió en Cloud Run un JWT firmado de tres partes para el usuario de prueba; el verificador aceptó la firma y rechazó token inválido y vencido. Plan de mantenimiento. Conservar pruebas de emisor, audiencia y caducidad.
- [#109 · Support JWT-sized OAuth access tokens in GeoNode storage](https://github.com/veogeo/geonoxt/issues/109) — **Cerrada, verificada**. La columna token de oauth2_provider_accesstoken es text sin límite de longitud en PostgreSQL de Cloud Run; el JWT emitido mide 825 caracteres. Plan de mantenimiento. Mantener la migración y verificar el tipo en cambios futuros del proveedor OAuth.
- [#108 · Generación de miniaturas falla con almacenamiento remoto](https://github.com/veogeo/geonoxt/issues/108) — **Abierta**. Hay portadas de documentos publicadas y referencias reparadas, pero falta probar regeneración autenticada, denegación y referencias antiguas sobre almacenamiento remoto. **Plan** Usar un recurso sintético privado y una referencia antigua en un entorno aislado. Regenerar, comprobar acceso autorizado y denegado y simular fallo sin perder la portada anterior.
- [#107 · Construcciones locales y Cloud Run usan versiones distintas](https://github.com/veogeo/geonoxt/issues/107) — **Cerrada, verificada**. El workflow activo verifica environment.lock.json, fuente y checksum del wheel y materializa el contexto. El despliegue de GeoNoXT con los pines coordinados terminó. Plan de mantenimiento. Mantener el verificador antes de construir y desplegar ambos perfiles. No cambiar pines de forma independiente.
- [#106 · GeoServer Cloud y GeoNoXT usan almacenamiento y rutas inconsistentes](https://github.com/veogeo/geonoxt/issues/106) — **Abierta**. Los seis servicios respondieron correctamente a la matriz JWT. El primer COG agotó 60 s y recibió 502. WCS tardó 84 s y el gateway 117 s. La repetición validó COG y NetCDF clásico y 4. Dos repeticiones de Chrome recibieron WMS en los cinco recursos. **Plan** Medir WCS y gateway en frío y caliente, revisar los tiempos de espera y verificar medios privados con un recurso sintético. Conservar las rutas y permisos actuales.
- [#105 · Keepalive de GeoServer genera tráfico externo y reinicios fríos](https://github.com/veogeo/geonoxt/issues/105) — **Abierta**. El planificador está habilitado y los registros muestran una ejecución terminada. Faltan métricas de reinicios y coste durante un ciclo completo. **Plan** Observar un ciclo real con la programación actual y medir reinicios, tráfico y respuestas internas.
- [#103 · Miniaturas privadas se descargan de nuevo en cada apertura](https://github.com/veogeo/geonoxt/issues/103) — **Abierta**. Se observó 200/304 en una prueba anterior. Falta comprobar revalidación privada con sesión y cambio de ETag tras regeneración. **Plan** Usar un recurso privado sintético, repetir GET con If-None-Match, regenerar solo ese recurso y comprobar ETag nuevo y denegación anónima.
- [#85 · Catalogue viewer: 3D imagery zoom and ArcGIS extent failures](https://github.com/veogeo/geonoxt/issues/85) — **Abierta**. La corrección de cámara y proyecciones tiene compilación correcta, pero la prueba reciente cubrió mapas 2D y no los recursos 3D/ArcGIS originales. **Plan** Abrir recursos de prueba 3D y ArcGIS en navegador cloud, comprobar zoom y extensión con CRS disponible y ausente. Mantener la cámara 3D independiente del ajuste 2D.
- [#83 · 3D Tiles uploads derive false geographic extents from local coordinates](https://github.com/veogeo/geonoxt/issues/83) — **Abierta**. El overlay valida la colocación antes de publicar y tiene regresiones. Falta verificar nuevas cargas de los ejemplos locales 43/45 o equivalentes. **Plan** En un entorno de prueba cargar un tileset local sin posición y uno georreferenciado, comprobar rechazo y extensión WGS84 respectivamente. No modificar recursos existentes.
- [#27 · GNX-GS-004 GeoServer Cloud WebUI no ofrece login OIDC](https://github.com/veogeo/geonoxt/issues/27) — **Abierta**. La configuración histórica verificó el inicio OIDC y el callback. Falta una sesión interactiva completa en el despliegue actual. **Plan** Probar login y logout con cuenta de prueba en WebUI, comprobar callback y roles sin cambiar filtros de producción. Registrar por separado inicio y sesión autenticada.
- [#26 · Completar la paridad de ACL y retirar la compatibilidad heredada de GeoFence](https://github.com/veogeo/geonoxt/issues/26) — **Abierta**. Existen 118 pruebas enfocadas de seguridad y ACL y una comprobación de permisos masivos. Falta cerrar la matriz funcional completa y sus consumidores GeoFence. **Plan** Inventariar consumidores y cubrir usuarios, grupos, límites espaciales, borrado, reintentos y fallo cerrado en un entorno aislado. Conservar compatibilidad clásica mientras tenga consumidores.
- [#1 · Integrate GeoServer Cloud 3 with the GeoNode Docker deployment](https://github.com/veogeo/geonoxt/issues/1) — **Cerrada, objetivo sustituido**. La integración histórica de Docker Compose fue sustituida como objetivo operativo por el perfil fijado de Cloud Run y el build local existente. Hay evidencia de servicios separados y exportaciones. Plan de mantenimiento. Mantener el perfil actual y las pruebas Cloud Run. No se ejecutó Compose ni se afirma validación del antiguo stack.

#### geonoxt-mapstore-client

- [#21 · Do not force GeoNode login while loading MapStore](https://github.com/veogeo/geonoxt-mapstore-client/issues/21) — **Cerrada, verificada**. Chrome inició con un perfil nuevo y abrió los recursos públicos sin ser enviado al login. El acceso anónimo está habilitado por defecto en el overlay fijado. Plan de mantenimiento. Conservar la prueba de navegación pública y el interruptor explícito para exigir login.
- [#20 · Encode the PKCE SHA-256 digest as bytes](https://github.com/veogeo/geonoxt-mapstore-client/issues/20) — **Cerrada, verificada**. WebCrypto confirmó SHA-256 y base64url para ArrayBuffer y vistas. La prueba de retorno obsoleto inició una autorización nueva. Cloud Run completó un intercambio con un cliente temporal RS256 y verificó la firma del ID token. La rueda fijada contiene la implementación. Mantener estas pruebas.
- [#19 · Triage and remediate MapStore client dependency advisories](https://github.com/veogeo/geonoxt-mapstore-client/issues/19) — **Abierta**. El registro histórico dejó el análisis de avisos pendiente. No hay un informe actualizado de dependencias de la versión fijada. **Plan** Ejecutar el análisis del lockfile en Actions, clasificar dependencias de producción y desarrollo y corregir solo riesgos confirmados con pruebas de regresión. Evitar actualizaciones masivas.
- [#18 · Send the active OIDC JWT to GeoNode APIs](https://github.com/veogeo/geonoxt-mapstore-client/issues/18) — **Abierta**. La configuración y el código describen el Bearer activo, pero la prueba de navegador reciente fue anónima. Falta verificar una sesión autenticada y renovación. **Plan** Usar una cuenta de prueba en navegador cloud y comprobar cabeceras en perfil, API y /gsxt sin registrar tokens. Separar errores de capacidad de base de datos.
- [#17 · Regenerate checked-in MapStore assets with the OIDC JWT client](https://github.com/veogeo/geonoxt-mapstore-client/issues/17) — **Cerrada, objetivo sustituido**. Los assets compilados dejaron de versionarse. La wheel del commit 87c91bee5f8b se publica por Actions y el consumidor verifica su SHA256. Plan de mantenimiento. Mantener la compilación en Actions y las fuentes del overlay. No modificar dist ni el submódulo protegido.
- [#22 · MapStore: refresh active-IdP access tokens](https://github.com/veogeo/geonoxt-mapstore-client/issues/22) — **Abierta**. El código histórico contempla renovación y rotación. Falta comprobar la renovación real contra el IdP activo. **Plan** Con un cliente y sesión de prueba, acortar la vigencia en un entorno aislado y verificar renovación, rotación y recuperación ante rechazo. No alterar la duración en producción.
- [#16 · Use the active OIDC issuer's JWT access token for OGC requests](https://github.com/veogeo/geonoxt-mapstore-client/issues/16) — **Abierta**. Las lecturas WFS históricas funcionaron. Falta probar una transacción WFS-T autorizada con el Bearer del cliente y el QName correcto. **Plan** En una capa sintética aislada verificar lectura anónima y una edición autorizada, confirmar QName, respuesta y rechazo sin permisos. Limpiar solo la capa de prueba.
- [#15 · Callback OIDC bloquea el catálogo y fuerza inicio de sesión](https://github.com/veogeo/geonoxt-mapstore-client/issues/15) — **Abierta**. La navegación pública en Chrome funciona. Falta reproducir el retorno OIDC obsoleto y comprobar que no entra en bucle. **Plan** Probar callback con estado vencido y sesión ausente en un navegador de prueba; verificar que vuelve al catálogo y que el login válido sigue funcionando.
- [#14 · WFS-T pierde QName o envía Bearer vacío](https://github.com/veogeo/geonoxt-mapstore-client/issues/14) — **Abierta**. La corrección de QName y cabecera está documentada; falta la prueba de guardado WFS-T y su notificación en la versión desplegada. **Plan** Usar una capa sintética con permisos, verificar lectura sin Authorization vacío y guardado autorizado con QName y aviso de éxito. Probar rechazo sin modificar datos existentes.
- [#13 · Editor de estilos pierde el contexto del dataset y el descubrimiento de formatos](https://github.com/veogeo/geonoxt-mapstore-client/issues/13) — **Abierta**. La inicialización del editor y el uso de /gsxt están documentados. Falta crear y recargar un estilo con una cuenta autorizada. **Plan** En un dataset de prueba abrir desde catálogo y /ows, descubrir formatos y guardar un estilo desechable por /gsxt. Comprobar permisos y restaurar solo los recursos de prueba.
- [#12 · URLs de teselas cambian al volver a abrir el mismo dataset](https://github.com/veogeo/geonoxt-mapstore-client/issues/12) — **Abierta**. La versión de teselas por revisión está fijada en la wheel. Falta comparar dos aperturas y una invalidación después de cambiar estilo o revisión. **Plan** Capturar solo metadatos de red de dos aperturas de una capa de prueba y después cambiar su estilo en un entorno aislado. Confirmar URL estable y cambio de versión.
- [#11 · Rutas de visor y cámara incorrectas para 3D Tiles y COG](https://github.com/veogeo/geonoxt-mapstore-client/issues/11) — **Abierta**. La ruta especializada y el ajuste de cámara tienen pruebas en la compilación. Falta una comprobación actual de COG y 3D en navegador. **Plan** Abrir un COG y un tileset georreferenciado de prueba, comprobar ruta, cámara y zoom. Conservar el comportamiento 2D existente.
- [#9 · Solicitudes OGC al GeoServer propio pasan innecesariamente por proxy](https://github.com/veogeo/geonoxt-mapstore-client/issues/9) — **Abierta**. El origen propio figura en la lista CORS y un preflight anterior permitió Authorization. Falta confirmar DescribeProcess directo desde Firefox con sesión válida. **Plan** Probar en Firefox con una cuenta de prueba y registrar destino y presencia de Bearer sin su valor. Confirmar /gsxt para estilos y proxy solo para servicios externos que lo requieran.

#### geoserver-cloud

- [#32 · Make the ACL Data Access Rules page compatible with strict Content Security Policy](https://github.com/veogeo/geoserver-cloud/issues/32) — **Abierta**. El parche de CSP existe en el overlay y pasó su aplicación, pero falta validar la página ACL desplegada con la política estricta. **Plan** Abrir las reglas ACL en un navegador de prueba con CSP vigente, revisar consola y acciones de la tabla. Si quedan estilos inline, corregir el parche en el contexto aislado.
- [#31 · Accept standard JWT access tokens and bridge validated identity to GeoServer security](https://github.com/veogeo/geoserver-cloud/issues/31) — **Abierta**. REST administrativo devolvió 200 con JWT y 403 sin Bearer en la misma sesión HTTP, igual que el control anónimo. No se recibió JSESSIONID. **Plan** Reproducir en un entorno aislado, comprobar las cabeceras de identidad y el puente del gateway, y añadir una prueba con control anónimo. Mantener el login WebUI y el acceso Bearer.
- [#30 · Make the optional WebUI OIDC filter initializer idempotent](https://github.com/veogeo/geoserver-cloud/issues/30) — **Abierta**. El inicializador reutiliza el filtro existente y la compilación pasó. Falta comprobar una segunda inicialización sobre el catálogo persistente actual. **Plan** En un catálogo aislado con OIDC habilitado arrancar dos veces y verificar un único filtro y una sola entrada en la cadena. Probar también conflicto de tipo.
- [#29 · Align Tileverse Storage version with Parquetry's runtime API](https://github.com/veogeo/geoserver-cloud/issues/29) — **Cerrada, verificada**. El código fijado usa Tileverse 2.2.0-M1 y conserva ParquetryRestApiIT. La ejecución de Actions del commit bc9dfe0 completó la suite Maven en ambas arquitecturas. Plan de mantenimiento. Mantener la prueba de registro REST al actualizar Tileverse.
- [#28 · Remove gateway opaque-token expectations after moving JWT validation to GeoServer services](https://github.com/veogeo/geoserver-cloud/issues/28) — **Abierta**. El código reenvía Authorization y elimina cabeceras de suplantación. La prueba histórica no contiene todas las aserciones específicas de este contrato. **Plan** Añadir la prueba de reenvío y rechazo al overlay, y ejecutar la suite en Actions con la versión fijada.
- [#27 · Make GeoServer WebUI OIDC login opt-in through the deployment environment](https://github.com/veogeo/geoserver-cloud/issues/27) — **Cerrada, verificada**. La configuración fijada carga OIDC WebUI solo con la propiedad habilitada. OidcSecurityConfigurationTest está presente y la suite completa de Actions pasó para bc9dfe0. Plan de mantenimiento. Conservar la activación optativa y las pruebas del contexto común. El login interactivo se sigue en GeoNoXT #27.
- [#26 · Validate OIDC Bearer JWTs independently in each GeoServer Cloud service](https://github.com/veogeo/geoserver-cloud/issues/26) — **Abierta**. La matriz pública dio 200 con JWT válido y 401 con inválido y vencido en seis servicios. Las rutas directas no estuvieron accesibles desde el sondeo interno. **Plan** Probar cada servicio desde su red autorizada y verificar firma, emisor, audiencia y caducidad. Conservar el gateway.
- [#25 · Publish GeoServer Cloud images to GHCR with `latest` and use them in the integrated Compose stack](https://github.com/veogeo/geoserver-cloud/issues/25) — **Cerrada, objetivo sustituido**. La publicación de latest y cn-vg-latest existe, pero el perfil vigente consume imágenes por digest y se verifica en Cloud Run. La prueba del antiguo stack Compose quedó fuera del flujo actual. Plan de mantenimiento. Conservar los alias de publicación y la promoción por digest. No ejecutar Compose para verificar el despliegue actual.
- [#24 · Use JWT-only OIDC validation for GeoServer Cloud Bearer requests](https://github.com/veogeo/geoserver-cloud/issues/24) — **Cerrada, verificada**. La matriz de seis servicios aceptó JWT válido y rechazó inválido y vencido. WMS también rechazó emisor, audiencia, firma, token opaco e ID token incorrectos. El gateway conserva Authorization y elimina cabeceras de suplantación. Mantener la prueba de seguridad.
- [#22 · WPS Download se empaqueta pero no se registra](https://github.com/veogeo/geoserver-cloud/issues/22) — **Cerrada, verificada**. DescribeProcess anunció Download y DownloadEstimator y la exportación autorizada de GeoPackage terminó en Cloud Run tras renovar WPS. Plan de mantenimiento. Mantener la prueba de arranque WPS y la exportación sintética; observar la caché JDBC en cambios de catálogo en #16.
- [#21 · Teselas GWC se vuelven a transferir al navegador](https://github.com/veogeo/geoserver-cloud/issues/21) — **Abierta**. El overlay de caché privada está fijado. Falta comparar dos peticiones de navegador y comprobar invalidación de tesela y autorización. **Plan** Usar una tesela sintética y comparar cabeceras y revalidación, cambiar revisión o estilo en entorno aislado y comprobar que un usuario sin permiso no recibe contenido.
- [#20 · Sesiones de gateway y WebUI se pierden entre instancias](https://github.com/veogeo/geoserver-cloud/issues/20) — **Abierta**. La sesión JDBC y el aislamiento de transacciones están presentes. Falta comprobar continuidad entre instancias de Cloud Run. **Plan** En un entorno de prueba iniciar sesión, cambiar de instancia o reiniciar una instancia de prueba y navegar con la misma sesión. Verificar catálogo y transacciones sin tocar producción.
- [#19 · Suscripciones anónimas Pub/Sub se acumulan sin caducidad](https://github.com/veogeo/geoserver-cloud/issues/19) — **Abierta**. El parche fija TTL de ocho días para suscripciones nuevas y la suite compiló. Faltan métricas de acumulación y conexiones en el entorno activo. **Plan** Consultar metadatos de suscripciones y métricas durante un ciclo. Confirmar TTL en una suscripción de prueba y conservar las existentes y sus mensajes.
- [#18 · Impresión WebUI y MapFish fallan en la imagen Cloud](https://github.com/veogeo/geoserver-cloud/issues/18) — **Abierta**. El overlay de impresión está incluido en la compilación. Falta una impresión real en Cloud Run con el runtime fijado. **Plan** Consultar capacidades de impresión y generar un PDF pequeño desde una capa sintética en un entorno de prueba. Verificar rutas y autorización sin cambiar la configuración activa.
- [#17 · SLDService falla al cargar dependencias en REST](https://github.com/veogeo/geoserver-cloud/issues/17) — **Abierta**. El build fijado verificó el empaquetado de SLDService en REST. Falta confirmar una clasificación autenticada en el despliegue. **Plan** Consultar capacidades y clasificar un estilo sintético sin guardarlo. Comprobar respuesta y ausencia de NoClassDefFoundError; usar /gsxt donde corresponda.
- [#16 · WPS anuncia DownloadEstimator pero omite Download y GeoPackage](https://github.com/veogeo/geoserver-cloud/issues/16) — **Cerrada, verificada**. Cloud Run verificó DescribeProcess y una exportación autorizada de GeoPackage. El archivo resultante abrió como SQLite y contenía tablas GeoPackage. La revisión WPS se renovó con el digest fijado. Plan de mantenimiento. Seguir investigando el ciclo de vida de conexiones tras cambios de catálogo sin alterar la exportación actual.

### Comprobaciones reproducibles

```sh
gh issue list -R veogeo/geonoxt --state open --limit 300
gh issue list -R veogeo/geonoxt-mapstore-client --state open --limit 300
gh issue list -R veogeo/geoserver-cloud --state open --limit 300
gh run view 50244832675 -R veogeo/geoserver-cloud
gh run view 50528907266 -R veogeo/geonoxt-mapstore-client
gcloud --configuration=geonoxt-dev-deploy logging read 'resource.type="cloud_run_job" AND labels."run.googleapis.com/execution_name"="geonoxt-content-lab-vmqnd" AND textPayload:"OIDC_PROBE"' --project=geonoxt-dev-1 --limit=30 --format='value(textPayload)'
```

El diagnóstico de autenticación usó una ejecución temporal de Cloud Run con lecturas y validación de tokens en memoria. No se registraron tokens. La prueba cancelada no acredita WMS, WFS ni WPS.


## Estado de aceptación

- [#121](https://github.com/veogeo/geonoxt/issues/121), [MapStore #10](https://github.com/veogeo/geonoxt-mapstore-client/issues/10) y [MapStore #26](https://github.com/veogeo/geonoxt-mapstore-client/issues/26) cerrados tras revisión autorizada. [Chrome, intento 2](https://github.com/veogeo/geonoxt/actions/runs/50533729258/attempts/2) confirmó el catálogo, el selector y el primer toque. La demora ocasional anterior no se reprodujo.
- [GeoServer #33](https://github.com/veogeo/geoserver-cloud/issues/33) cerrado por decisión del usuario de conservar solo KMZ. Excel y KMZ pasaron en [exportaciones](https://console.cloud.google.com/run/jobs/executions/details/us-central1/geonoxt-content-lab-lxksj?project=166414900085); COG y NetCDF clásico/4 pasaron en [Cloud Run](https://console.cloud.google.com/run/jobs/executions/details/us-central1/geonoxt-content-lab-2v4pv?project=166414900085). KML independiente queda fuera del alcance.
- [#119](https://github.com/veogeo/geonoxt/issues/119) sigue abierto. Publicaciones y revisión activa verificadas. Falta evidencia de la entrega de la conversación a Codex Cloud.

## Historial de verificaciones

- [Índice de entrega y despliegue](../veogeo/cloud-automation/ISSUE-TRACKING.md)
- [Laboratorio de contenido #121](https://github.com/veogeo/geonoxt/issues/121) · pendiente de confirmación del usuario.

- [Exportaciones raster y formatos #33](https://github.com/veogeo/geoserver-cloud/issues/33) · corrección WCS 2 y verificación en Cloud Run; pendiente de confirmación.

- [Selector de exportación MapStore #10](https://github.com/veogeo/geonoxt-mapstore-client/issues/10) · corrección en MapStore PR 24 y 25, integrada en GeoNoXT PR 124. Exportaciones verificadas en Cloud Run; menú publicado verificado en [Chrome](https://github.com/veogeo/geonoxt/actions/runs/50470620331); pendiente de aceptación del usuario.

- [#121](https://github.com/veogeo/geonoxt/issues/121): reconstrucción de documentos, historias y tableros del laboratorio; pendiente de confirmación del usuario.

- [MapStore #26](https://github.com/veogeo/geonoxt-mapstore-client/issues/26): caché de entradas y navegación táctil; comprobar tras el despliegue y esperar confirmación.

- [MapStore #26](https://github.com/veogeo/geonoxt-mapstore-client/issues/26): Chrome localizó el toque en un icono sin enlace. MapStore PR 28 agrega apertura desde toda la tarjeta. Versión 87c91bee5f8b, [Actions](https://github.com/veogeo/geonoxt-mapstore-client/actions/runs/50528907266). Pendiente validación tras despliegue y confirmación del usuario.
- [#121](https://github.com/veogeo/geonoxt/issues/121): documentos 62–64, mapa 65, historias 57 y 60, tableros 58 y 61. Chrome confirmó mapas WMS y menú de exportación en [Actions](https://github.com/veogeo/geonoxt/actions/runs/50526886137). Las portadas requerían guardar thumbnail_path; esta revisión lo corrige. Pendiente verificación final y confirmación del usuario.

- [MapStore #26](https://github.com/veogeo/geonoxt-mapstore-client/issues/26): MapStore PR 28 e integración GeoNoXT PR 133 publicados en Cloud Run. [Chrome](https://github.com/veogeo/geonoxt/actions/runs/50530307004) abrió map/65 al primer toque y no registró errores de miniaturas. La primera carga tardó 31,2 s en esa ejecución y 3–4 s en otras; se registrarán tiempos de navegación para localizar la demora. Pendiente de confirmación del usuario.
- [#121](https://github.com/veogeo/geonoxt/issues/121): [Chrome](https://github.com/veogeo/geonoxt/actions/runs/50526886137) confirmó los mapas 65, 57, 58, 60 y 61. PR 133 guarda portadas reales para los documentos 62–64; PR 134 separa la creación de la consulta WMS. Pendiente de confirmación del usuario.
- [COG y otros formatos #33](https://github.com/veogeo/geoserver-cloud/issues/33): la comprobación de exportación del [despliegue](https://github.com/veogeo/geonoxt/actions/runs/50529790473) obtuvo HTTP 502 tras 60 s de espera en GeoServer. La revisión de GeoNoXT está activa; la exportación COG requiere nueva verificación.

- Resultado final: [contenido y navegación](https://github.com/veogeo/geonoxt/actions/runs/50531248261) correctos. Carga fría: 3,0 s hasta tarjetas; respuesta inicial 143 ms, DOM 908 ms. Primer toque abre map/65; sin 404 de miniaturas. La causa de la pausa ocasional de 31 s sigue sin demostrarse. #26 y #121 esperan confirmación del usuario.
- #33 de GeoServer Cloud: la repetición en Cloud Run validó COG, NetCDF clásico y NetCDF-4 con GDAL y reproyección. La ejecución anterior había agotado la espera. [Ejecución b7fwk](https://console.cloud.google.com/run/jobs/executions/details/us-central1/geonoxt-content-lab-b7fwk?project=166414900085).

- [#121](https://github.com/veogeo/geonoxt/issues/121): mapa 65 visible en Chrome. Se reemplaza la escritura directa de mapas y aplicaciones por sus APIs específicas. Pendiente de ejecución y confirmación.

- [#121](https://github.com/veogeo/geonoxt/issues/121): PR 138 corrigió el mapa 65, cuyo resource_type era null. La API pública devuelve map y las aplicaciones 57/60 y 58/61 devuelven geostory y dashboard. Se guardaron portadas para los cinco recursos. [Cloud Run y Chrome](https://github.com/veogeo/geonoxt/actions/runs/50533729258) completaron la creación y la comprobación del listado de mapas. Pendiente de confirmación del usuario.


## Revisión contra el tráfico activo del 20 de diciembre de 2026 UTC

- GeoNoXT atiende el 100 % en `geonoxt-dev-geonode-00120-nw6`. El índice OCI `sha256:fe75da1e805e63551b4a1eba4d336f158b4147080a94f2cb05735b2e89c0c84d` contiene el manifiesto Linux AMD64 `sha256:143d0816511be94f90cf7af599fc7248d237e6356fed1f5f49e842bc9162e54f`, asociado al commit `a1b7778d562447df7b759fae7661c246ec481cea`.
- Se compararon las revisiones con tráfico de gateway, REST, WebUI, WFS, WMS, WCS, WPS y GWC con el registro fijado. Los ocho digests coinciden. ACL tiene un artefacto independiente y requiere su propia comprobación funcional.
- El diagnóstico temporal `geonoxt-audit-live-892bba4c6f-p4bml` ejecutó el código OIDC propuesto en la imagen activa. Verificó error, state, callback, no-store, rechazo de cliente y URI inválidos, login interactivo y delegación de sesión autenticada. El trabajo temporal se eliminó. La corrección todavía requiere publicación y prueba del endpoint real.
- En WMS hubo 200 PNG y 401. Otros servicios tardaron hasta 67 s según los registros; REST registró también 503. Las respuestas tardías no acreditan por sí solas la matriz completa de autorización. No se cambió la configuración de escalado.
- Las verificaciones pendientes conservan sus planes individuales anteriores. Las pruebas de compilación, de configuración y de ejecución se registran por separado.

## Verificación ampliada del 20 de diciembre de 2026 UTC

- Se actualizaron las 34 incidencias abiertas con versión, resultado y plan individual. Los cierres anteriores conservan su evidencia.
- En la revisión 00120-nw6, WMS, WFS, WPS, WCS, GWC y REST devolvieron 200 con JWT válido y 401 con token inválido y vencido. REST necesitó un segundo intento tras un 503 transitorio. La ruta probada pasa por el gateway.
- WMS rechazó con 401 JWT de emisor y audiencia incorrectos, firma inválida, token opaco e ID token. La prueba de sesión pública no demuestra por sí sola la identidad del gateway.
- El planificador de GeoServer terminó un intento sin error. Faltan métricas de coste y reinicios durante un ciclo completo.
- El registro principal y el perfil compartido ahora usan los mismos pines desplegados. Las restricciones Python se obtuvieron de los 226 paquetes presentes en la revisión activa. El [PR 144](https://github.com/veogeo/geonoxt/pull/144) conserva la validación de credenciales y OIDC pendiente de despliegue.
- La verificación de procedencia y la materialización del contexto pasaron localmente. La compilación y el resultado de producción se registrarán por separado.

## Revisión de la versión activa del 20 de diciembre de 2026 UTC

Se revisaron las 34 incidencias que permanecían abiertas. Se cerraron [GeoServer #24](https://github.com/veogeo/geoserver-cloud/issues/24) y [GeoNoXT #111](https://github.com/veogeo/geonoxt/issues/111) tras verificar los contratos JWT. [MapStore #20](https://github.com/veogeo/geonoxt-mapstore-client/issues/20) también se cerró tras verificar PKCE, el retorno obsoleto y un intercambio OIDC RS256. Las demás conservan motivo y plan individual en GitHub. La matriz pública pasó por el gateway y REST requirió un segundo intento tras un 503. [GeoServer #31](https://github.com/veogeo/geoserver-cloud/issues/31) sigue abierto porque la sesión sin Bearer recibió 403.

El [PR 144](https://github.com/veogeo/geonoxt/pull/144) contiene las correcciones de OIDC y del contexto de construcción. Se construyó localmente la fuente `9315e5be84afaebc2b25bf3e22b9da80b64a9a3c` con `build-local-image.sh` y se publicó `sha256:100062675def371c98aff10b41b76b09bdddd443ea8312afcff6260cfe26c71d` en Artifact Registry. Se verificará la revisión desplegada antes de cerrar #117 y #114. La promoción comprueba que los cambios posteriores a la construcción se limitan a los archivos de entrega permitidos.

## Resultado final de la revisión

Quedan 30 incidencias abiertas, 10 por repositorio. Cada entrada anterior incluye el motivo y el plan. Se cerraron durante esta revisión GeoNoXT #111, #117 y #114, MapStore #20 y GeoServer #24. Se abrió GeoNoXT #145 por requisitos declarados de Django ya presentes en la revisión anterior.

GeoNoXT `geonoxt-dev-geonode-00122-dln` recibe el 100 % del tráfico con `sha256:100062675def371c98aff10b41b76b09bdddd443ea8312afcff6260cfe26c71d`, construido desde `9315e5be84afaebc2b25bf3e22b9da80b64a9a3c`. MapStore `87c91bee5f8b` y GeoServer Cloud `bc9dfe032569` conservan sus pines. [PR 144](https://github.com/veogeo/geonoxt/pull/144) y [Actions](https://github.com/veogeo/geonoxt/actions/runs/50567836980) registran la promoción.

El primer intento de exportación COG recibió 502 por espera de 60 s. [La repetición](https://console.cloud.google.com/run/jobs/executions/details/us-central1/geonoxt-content-lab-jdlmg?project=166414900085) verificó COG y NetCDF clásico/4. El problema de latencia se sigue en #106. Las pruebas HTTP OIDC y el control de archivos sensibles pasaron en la imagen publicada. `pip check` detectó las mismas tres incompatibilidades declaradas en las imágenes anterior y actual, seguidas en #145.

[Chrome manual](https://github.com/veogeo/geonoxt/actions/runs/50570143788) y [automático](https://github.com/veogeo/geonoxt/actions/runs/50570144261) pasaron en la revisión 00122-dln. Se verificaron los cinco recursos, el menú de formatos, el catálogo frío en unos 3 s y la navegación al primer toque. La demora intermitente continúa en #106.


## Pruebas de ejecución del 20 de diciembre de 2026 UTC

Se revisaron las 30 incidencias abiertas contra la revisión `geonoxt-dev-geonode-00122-dln`, que recibe el 100 % del tráfico. Se cerraron cinco. Durante las pruebas se detectó y reparó una secuencia atrasada en PostgreSQL. Se cerró [#149](https://github.com/veogeo/geonoxt/issues/149) tras una inserción revertida. [#150](https://github.com/veogeo/geonoxt/issues/150) sigue abierta para investigar el origen del desfase. Quedan 26 incidencias abiertas.

### Cierres verificados

- [GeoNoXT #108](https://github.com/veogeo/geonoxt/issues/108) completó generación y regeneración con almacenamiento real. Hubo 200 autorizado, 404 anónimo, 304 y cambio de ETag. Una imagen inválida conservó la miniatura anterior.
- [MapStore #22](https://github.com/veogeo/geonoxt-mapstore-client/issues/22) pasó las pruebas aisladas de rotación y PKCE tras un token vencido. El proveedor Django completó autorización, intercambio y renovación, y rechazó el refresh anterior.
- [GeoServer #26](https://github.com/veogeo/geoserver-cloud/issues/26) respondió directamente en WMS, WFS, WCS, WPS, GWC y REST con 200 para JWT válido y 401 para inválido.
- [GeoServer #17](https://github.com/veogeo/geoserver-cloud/issues/17) respondió 200 en capacidades y clasificación SLD. El primer intento del proxy devolvió 502. La clasificación devolvió contenido SLD con cabecera JSON, seguido en MapStore #13.
- [GeoServer #19](https://github.com/veogeo/geoserver-cloud/issues/19) registró 214 creaciones correctas con TTL de ocho días y 208 eliminaciones durante 24 horas. Se conservaron las 136 suscripciones anteriores con TTL de 31 días.

### Pendientes

- GeoNoXT mantiene abiertas [#26](https://github.com/veogeo/geonoxt/issues/26) paridad ACL, [#27](https://github.com/veogeo/geonoxt/issues/27) login WebUI, [#83](https://github.com/veogeo/geonoxt/issues/83) recargas 3D, [#85](https://github.com/veogeo/geonoxt/issues/85) visores, [#103](https://github.com/veogeo/geonoxt/issues/103) Firefox, [#105](https://github.com/veogeo/geonoxt/issues/105) arranques del gateway, [#106](https://github.com/veogeo/geonoxt/issues/106) teselas y tiempos de espera, [#119](https://github.com/veogeo/geonoxt/issues/119) ejecución completa de entrega, [#145](https://github.com/veogeo/geonoxt/issues/145) metadatos Django y [#150](https://github.com/veogeo/geonoxt/issues/150) origen del desfase.
- MapStore mantiene abiertas [#9](https://github.com/veogeo/geonoxt-mapstore-client/issues/9) destino del navegador, [#11](https://github.com/veogeo/geonoxt-mapstore-client/issues/11) visores, [#12](https://github.com/veogeo/geonoxt-mapstore-client/issues/12) caché, [#13](https://github.com/veogeo/geonoxt-mapstore-client/issues/13) editor de estilos, [#14](https://github.com/veogeo/geonoxt-mapstore-client/issues/14) WFS-T, [#15](https://github.com/veogeo/geonoxt-mapstore-client/issues/15) sesión del catálogo, [#16](https://github.com/veogeo/geonoxt-mapstore-client/issues/16) edición WFS-T, [#18](https://github.com/veogeo/geonoxt-mapstore-client/issues/18) escritura de estilo y [#19](https://github.com/veogeo/geonoxt-mapstore-client/issues/19) auditoría de dependencias.
- GeoServer mantiene abiertos [#18](https://github.com/veogeo/geoserver-cloud/issues/18) PDF, [#20](https://github.com/veogeo/geoserver-cloud/issues/20) sesiones entre instancias, [#21](https://github.com/veogeo/geoserver-cloud/issues/21) caché, [#28](https://github.com/veogeo/geoserver-cloud/issues/28) cobertura del proxy, [#30](https://github.com/veogeo/geoserver-cloud/issues/30) inicialización OIDC, [#31](https://github.com/veogeo/geoserver-cloud/issues/31) sesión compartida y [#32](https://github.com/veogeo/geoserver-cloud/issues/32) CSP. Cada issue contiene la evidencia y el plan restante.

Las [pruebas reproducibles](diagnostics/README.md) distinguen CI, transporte simulado y ejecución en Cloud Run. No se ejecutó Compose ni se desplegó una imagen nueva. Las tareas temporales se eliminaron.

La prueba GWC directa devolvió PNG 200 con MISS y luego HIT. Ambas respuestas incluyeron `no-store` y no tuvieron ETag. [GeoServer #21](https://github.com/veogeo/geoserver-cloud/issues/21) sigue abierto. Los intentos de lectura de estilos devolvieron 502, 404 y 406 según la solicitud. La impresión sintética devolvió 502 por el proxy y 404 en el servicio. Los detalles se registraron en los issues correspondientes.

La incidencia [#152](https://github.com/veogeo/geonoxt/issues/152) documenta el visor PDF vacío. El detalle de la corrección y la validación pendiente está en [el índice de despliegue](../veogeo/cloud-automation/ISSUE-TRACKING.md).

## Corrección del contrato REST de GeoServer

La ACL REST desplegada exigía el rol local `ADMIN` en las reglas
`/**:GET,HEAD` y `/**:POST,DELETE,PUT`. El filtro JWT entregaba
`ROLE_ADMINISTRATOR`, por lo que la autorización rechazaba al administrador.

La sincronización conserva `ADMIN` y añade `ROLE_ADMINISTRATOR` a esas
reglas. Usa las credenciales de servicio existentes para el ajuste de
arranque y verifica inmediatamente el acceso JWT. Revierte el cambio si
la verificación falla. La prueba de roles comprueba que un usuario ordinario
con nombres de grupo privilegiados sigue recibiendo 403.

La prueba reversible de Cloud Run [ejecución q72bq](https://console.cloud.google.com/run/jobs/executions/details/us-central1/geonoxt-content-lab-q72bq?project=geonoxt-dev-1)
obtuvo 200 para el administrador y 403 para el usuario ordinario.
Se añade la prueba de edición WFS-T y del ciclo de estilos mediante GSXT.
La promoción y las pruebas completas quedan pendientes de este PR.

## Disparador de despliegue y pruebas

El merge del PR 160 solo modificó el workflow y las pruebas bajo rutas excluidas
por `paths-ignore`, por lo que GitHub no inició Cloud Run. Se eliminan esas
dos exclusiones. El gate sigue exigiendo un PR fusionado en `cn-vg`.
Las actualizaciones de pruebas o del propio workflow vuelven a desplegar y
ejecutar los contratos. Los cambios exclusivos de índices siguen excluidos.

## Correcciones de aceptación de ACL, 3D y servicios

La prueba aislada de Cloud Run detectó que la ACL rechazaba Polygon
cuando el contrato exige MultiPolygon. El overlay normaliza polígonos
válidos a WGS84 y rechaza límites inválidos. La prueba
[q4zsr](https://console.cloud.google.com/run/jobs/executions/details/us-central1/geonoxt-content-lab-q4zsr?project=geonoxt-dev-1)
verificó reglas de usuario y grupo, eliminación repetida y fallo cerrado.
La carga ZIP de 3D Tiles tampoco alcanzaba su manejador. El parche
reconoce el tileset, verifica rutas y conserva archivos relacionados al
extraerlo. La prueba aislada verificó el reconocimiento y el rechazo de
rutas inseguras. La prueba completa de importación queda en la promoción.

Las verificaciones de impresión recorren los diseños publicados. La
prueba de WebUI inicia sesión por el gateway y comprueba controles ACL
y CSP. La prueba de caché solicita teselas WMS y WMTS por rutas vigentes.
La verificación de compilación y los resultados de ejecución se
registran por separado. La promoción completa sigue pendiente.
