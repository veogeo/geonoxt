# Persistencia de contenido 3D entre tareas

## Problema y corrección

El importador extraía el ZIP en un directorio temporal. Al guardar el estado
de Taskferry, `files` contenía el JSON de entrada y perdía los archivos
referenciados. El trabajador siguiente recuperaba el JSON sin el GLB y fallaba
al copiar el contenido al asset.

`collect_tileset_content` recorre las referencias locales y rechaza rutas
que salen del directorio del tileset. El manejador agrega los archivos a
`tileset_content_files` antes de guardar `input_params`. El contexto de
almacenamiento conserva su estructura relativa y el siguiente trabajador
recupera el conjunto. La publicación conserva los nombres de referencia y
falla si el almacenamiento cambia uno de ellos.

```text
ZIP → extracción privada → JSON y archivos referenciados
    → referencias duraderas de Taskferry → nueva tarea
    → materialización → asset publicado
```

## Aplicación y verificación

El parche `tileset-content-staging.patch` se aplica después de
`tileset-zip-routing.patch` sobre el GeoNoXT fijado en el lock. Se aplica
solo al contexto aislado de la imagen. La prueba
`test_content_staging` verifica el cambio de trabajador con archivos anidados
y el rechazo de rutas externas. `verify-3d-placement.py` carga un ZIP
sintético por el importador desplegado y comprueba su extensión.

Las pruebas PDF incluyen título, comentario y resolución permitida por
MapFish. La prueba ACL interpreta el WKT con SRID y comprueba que el área
devuelta sea un MultiPolygon en EPSG:4326.
