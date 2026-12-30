# Métodos de API anteriores y destino v4

La [tabla por operación](method-parity.csv) enumera 306 métodos de negocio del inventario anterior. Incluye rutas de Tastypie, Dynamic REST, vistas de `/api/v2/`, adaptadores y OAuth/OIDC. La columna de variantes conserva las referencias de línea y los métodos auxiliares del inventario histórico. Cada ficha L o N se encuentra en [GeoNoXT #189](https://github.com/veogeo/geonoxt/issues/189). La tabla describe el método de destino y el cambio de contrato. No declara equivalencia de payload, permisos ni efectos.

El [banco de compatibilidad](compatibility-bench.md) añade una tabla ejecutable de 306 casos con filtros, permisos, adaptaciones, fixtures, aserciones y resultados de ruta separados de los resultados funcionales.

| Estado | Filas | Lectura |
| --- | ---: | --- |
| Operación v4 directa o alternativa parcial | 284 | Hay ruta candidata. Verificar cada contrato y sus consumidores. |
| Protocolo o cliente con alias v4 | 16 | El alias usa el mismo handler. Los clientes pueden migrar de URL sin cambiar método. |
| Sin sustituto demostrado | 0 | Las correspondencias nuevas todavía requieren prueba funcional. |
| Exclusiones deliberadas en v4 | 6 | PUT heredado de authorize y cinco POST de Select2 sin creación configurada. |

Entre las 300 filas con destino, 12 cambian de verbo HTTP. Los casos son `PUT → POST` en copia y subida de metadatos, `POST → DELETE` en borrado de miniatura y `PATCH → POST` en inicio o parada de jobs, incluidas variantes de formato. La paridad funcional requiere comprobar la adaptación del verbo, cuerpo y efectos. Los comandos arbitrarios y los lotes de más de 100 sparse fields no tienen equivalencia deliberadamente.

La cifra 284 incluye 16 filas marcadas cubiertas con adaptación y 268 parciales. La función antigua `POST /api/o/v4/tokeninfo` se había inventariado erróneamente como GET. Su cuerpo útil se procesa por POST y v4 ofrece `POST /api/v4/identity/token-info/`. Esta corrección cambia la lectura de la fila, sin aumentar el número total.

## Alias para contratos que conservan su handler

| Origen | Alias v4 | Manejador y alcance |
| --- | --- | --- |
| `/o/authorize/`, `/o/token/`, `/o/revoke_token/`, `/o/introspect/`, `/o/userinfo/`, descubrimiento y JWKS | Mismas subrutas bajo `/api/v4/o/` | Vistas del proveedor OAuth/OIDC. Conservan métodos y validación, salvo PUT en authorize v4. Las rutas `/o/` y sus nombres canónicos permanecen disponibles durante la migración. |
| `/o/logout/` y descubrimiento OIDC especial del perfil Cloud Run | `/api/v4/o/logout/` y `/api/v4/o/.well-known/openid-configuration/` | Vistas especializadas del perfil Cloud Run cuando el módulo está instalado. El descubrimiento v4 usa `APIView` y `JSONRenderer` de DRF, conserva el documento estándar OpenID Connect (`application/json`) y publica el logout canónico; no es un recurso JSON:API ni admite filtros. `/api/v4/o/.well-known/openid-configuration` redirige a la forma canónica con barra. |
| `/api/v2/api-auth/login/`, `/api/v2/api-auth/logout/` | `/api/v4/api-auth/login/`, `/api/v4/api-auth/logout/` | Las mismas vistas de sesión Django/DRF y sus controles CSRF. |
| `/api/v2/reqrules` | `/api/v4/reqrules/` | La ruta canónica v4 usa `veogeo_geonode_api.request_rules.RequestRulesView`, independiente de MapStore, y aplica Bearer a `/api/v4`. El cliente MapStore migrado ya llama la ruta v4; la ruta v2 queda registrada por compatibilidad externa. La forma sin barra redirige a la ruta canónica. |
| `/api/v2/oidc/config` | `/api/v4/oidc/config` | Alias de la vista OIDC de la variante MapStore cuando está instalada; su migración queda fuera de este cambio. |

La ruta original `/o/authorize/` conserva el PUT heredado de `ProcessFormView`, que llama a `post()`. El flujo OAuth documentado utiliza GET para presentar la autorización y POST para enviar la decisión. Solo en `/api/v4/o/authorize/` se excluye PUT y se responde 405. Se evita publicar un verbo sin flujo OAuth propio en la nueva API.

En `/api/v4/o/introspect/`, GET toma `token` de la URL y POST del cuerpo del formulario. El proveedor implementa ambos. Se recomienda POST para evitar tokens en URLs. En `/api/v4/o/userinfo/`, GET y POST están implementados explícitamente y comparten la función que genera la respuesta.

Los alias mantienen el contrato del protocolo o cliente original. Se usan dentro de `/api/v4/` como paso de migración. Las colecciones de datos v4 siguen usando JSON:API y sus parámetros propios.

## Resolución de las antiguas brechas

- `GET`, `POST`, `PUT` y `DELETE` de `extra_metadata/` se adaptan al lote JSON:API `/api/v4/metadata/instances/{pk}/sparse/bulk/`. GET enumera, POST crea claves `extra_N`, PUT y DELETE reciben IDs de filas. Prevalidación atómica, permiso de metadatos y máximo 100 elementos. El endpoint antiguo permanece sin cambios.
- Los tres `GET /data/` leen `ResourceBase.blob` por `DataBlobSerializer`. En v4 el mismo valor se lee en `data.attributes.configuration` de `/api/v4/resources/{pk}/configuration/`.
- Ambos `POST /management/commands/` crean jobs. V4 usa `POST /api/v4/management/jobs/` con `data.attributes.command` igual a una clave configurada y `autostart` opcional. Los argumentos del comando están fijados en el servidor. No se ofrece ejecución arbitraria.
- Los cinco `POST` de Select2 son métodos heredados de `Select2QuerySetView.post`; las subclases no configuran `create_field`. Sin permiso responden 403 y con permiso carecen del campo requerido para crear. V4 conserva sólo la búsqueda `GET` y responde 405 a POST. Es una exclusión, no una función pendiente.
- `PUT /o/authorize/` delega en POST por herencia de Django. V4 conserva GET/POST y rechaza PUT; la ruta original no se toca.

No se debe marcar paridad funcional completa hasta probar estas adaptaciones y comparar autorizaciones, cuerpos, respuestas y efectos de las filas parciales en la revisión desplegada.

## Fuente y comprobaciones

El código base inspeccionado es GeoNoXT `8333ed174e0f8b211a7901c2ac4a6263237da8ff`, descendiente de `ad24c615f75b77da1d3a692eb133dd058d365e3b`. El despliegue observado es Cloud Run `geonoxt-dev-geonode-00144-hb7` con el 100 % del tráfico. Artifact Registry vincula su digest de servicio con la etiqueta `git-8333ed174e0f8b211a7901c2ac4a6263237da8ff`. El alias se añade al overlay mantenido y a la entrada del contexto local. La inspección aislada resolvió los pares OAuth, sesión y MapStore al mismo handler. Dos pruebas de resolución pasaron. El contexto materializado contiene los alias.

El verificador de `environment.lock.json` se ejecutó y detectó que el commit del checkout MapStore no coincide con el lock. No se construyó ni desplegó imagen. Las pruebas de resolución usaron las dependencias locales de inspección, que difieren de la imagen vigente. Falta probar los alias y sus respuestas en GCP después de alinear la procedencia de ambos perfiles con una selección deliberada de fuente.
