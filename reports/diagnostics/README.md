# Diagnósticos de aceptación de GeoNoXT

Estos archivos permiten repetir las comprobaciones de la revisión del 20 de diciembre de 2026. Son diagnósticos independientes del despliegue.

## Versiones

- GeoNoXT `9315e5be84afaebc2b25bf3e22b9da80b64a9a3c`, revisión Cloud Run `geonoxt-dev-geonode-00122-dln`.
- Imagen `sha256:100062675def371c98aff10b41b76b09bdddd443ea8312afcff6260cfe26c71d`.
- MapStore `87c91bee5f8bfe84cdc78a3f0b8ab533eefa0a49`, MapStore2 `de200ae0bce68bd24e146e84acd981d48115e5ea`.
- GeoServer Cloud `bc9dfe032569d188be6f99f675fe4cc3f548c196`.

## Cliente

Desde la raíz de GeoNoXT, usar la ruta de un checkout de solo lectura de MapStore en el commit fijado.

```bash
git -C "$MAPSTORE_SOURCE" rev-parse HEAD
node reports/diagnostics/mapstore-refresh-audit.mjs "$MAPSTORE_SOURCE"
node reports/diagnostics/mapstore-pkce-audit.mjs "$MAPSTORE_SOURCE"
```

Las pruebas usan transporte simulado para la rotación, rechazo, acceso público y retorno obsoleto. La segunda comprueba PKCE S256 y la URL de retorno tras un refresh rechazado. Se verificó por separado el proveedor Django desplegado.

## Servidor

Ejecutar `runtime-acceptance.py` dentro de una tarea temporal aislada que use la imagen, identidad y variables de la revisión activa. La VPC debe permitir acceso a los servicios internos de GeoServer. El archivo se puede inyectar en la tarea por el mecanismo de entrada autorizado. No incluir secretos en el código ni en los registros.

```bash
python manage.py shell -c "exec(compile(open('/ruta/runtime-acceptance.py').read(), 'runtime-acceptance.py', 'exec'), {'__name__': '__main__'})"
```

Las pruebas de OIDC y miniaturas requieren `NOXT_AUDIT_TRANSACTION_TESTS=1`. Crean registros sintéticos dentro de transacciones revertidas y eliminan sus propios archivos. El sondeo de GWC puede poblar la caché. Los diagnósticos usan el usuario indicado por `NOXT_AUDIT_USER`, cuyo valor predeterminado es `admin`. Ejecutar solo en el entorno autorizado y eliminar la tarea al terminar.

Las pruebas de la revisión se ejecutaron inicialmente en tareas separadas. Se conservaron aquí las funciones de comprobación para facilitar su repetición. La reparación puntual de la secuencia quedó registrada en [#149](https://github.com/veogeo/geonoxt/issues/149) y no se ejecuta desde este archivo.

## Lectura de resultados

Los registros `ISSUE_AUDIT` contienen estados y resultados resumidos. El fallo de un sondeo no detiene los demás. Las pruebas de navegador y la aceptación de cambios de estilo requieren verificaciones adicionales descritas en cada issue.

## Estilos, teselas e impresión

`style-tile-print-audit.py` reproduce los sondeos adicionales de negociación de estilos, GWC directo e impresión. Se ejecuta en la misma tarea aislada mediante `manage.py shell`. La solicitud de teselas puede poblar la caché del servidor. La impresión usa un ejemplo vectorial sintético.
