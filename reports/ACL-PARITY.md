# ACL de GeoServer Cloud

## Contrato vigente

El perfil fijado usa GeoServer Cloud y ACL. `geonode/geoserver/helpers.py` crea
`Noxt_GeoServerACLClient` y `geonode/geoserver/security.py` traduce permisos
de usuario y grupo en reglas. El inventario del código materializado no encontró
un cliente GeoFence activo. Los parches históricos se conservan para reproducir
la secuencia de aplicación. La configuración del lock deshabilita GeoServer clásico.

## Límites espaciales

Antes `Noxt_ACLRule` enviaba el WKT Polygon sin convertirlo. ACL exige
MultiPolygon para `allowedArea` y rechazaba la regla. Ahora el constructor valida
que la geometría sea poligonal, no vacía y válida, transforma el SRID conocido
a WGS84 y convierte Polygon en MultiPolygon. Una geometría inválida detiene la
sincronización. La prueba de seguridad compara la geometría y el tipo resultante.

```text
Permiso de usuario o grupo → límite Polygon → validación → MultiPolygon WGS84
                           → regla LIMIT / INTERSECT / MIXED → ACL
```

## Sustitución de reglas

`Noxt_GeoServerACLClient.run_batch` elimina primero las reglas anteriores.
Si falla la eliminación se detiene antes de insertar. La API no ofrece una
transacción única entre ambas operaciones. La sincronización posterior puede
reintentar la reconciliación. El ensayo de ejecución crea reglas con un espacio
de nombres único, comprueba los límites y elimina las reglas en un bloque de
limpieza. La prueba de fallo simulado verifica que no se haga la inserción.

## Verificación

Las pruebas `test_acl_geometry`, `test_perm_specs_synchronization` y
`test_set_bulk_permissions` se ejecutan con el contexto materializado.
`deployments/cloud-run/content-lab/verify-acl-parity.py` comprueba creación,
lectura, eliminación repetida y fallo cerrado contra el servicio desplegado.
