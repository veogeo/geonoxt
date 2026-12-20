# Continuación en Codex Cloud

Usa la rama `cn-vg` de los tres repositorios `veogeo/geonoxt`, `veogeo/geonoxt-mapstore-client` y `veogeo/geoserver-cloud`. Configura un entorno de Codex Cloud que permita acceder a los tres repositorios y a GitHub. La configuración guardada que se consultó refería `master` y `main` y figuraba como no ejecutable. No se ha trasladado esta conversación automáticamente.

## Prompt

Continúa el mantenimiento de GeoNoXT, MapStore y GeoServer Cloud en los repositorios indicados. Trabaja únicamente mediante ramas de cambios y PR hacia `cn-vg`. Lee las instrucciones AGENTS.md y el registro `deployments/cloud-run/overlays/geonode-cloud-runtime/environment.lock.json` antes de actuar.

Antes de obtener paquetes, imágenes, archivos comprimidos o releases, comunica su fuente y versión exactas. Mantén las fuentes upstream y los activos generados de MapStore intactos. Aplica cambios de producto en los parches y overlays mantenidos. Usa los workflows existentes de GitHub Actions para MapStore y GeoServer Cloud. GeoNoXT usa `build-local-image.sh` y Artifact Registry mediante Actions. No ejecutes Compose ni Cloud Build.

Revisa los issues abiertos, los PR y el último despliegue activo. Prueba contra la versión desplegada y registra por separado resultados de CI, despliegue y ejecución. Documenta por issue la función o archivo que fallaba, el cambio realizado, una explicación o diagrama y la evidencia. Cierra únicamente cuando se cumplan los criterios o quede justificada la razón de cierre. Mantén ambos índices de seguimiento. Si falla una prueba, corrige y repite dentro de la rama y alcance autorizados.

No copies credenciales ni valores de secretos a issues o logs. Usa la identidad federada de GitHub Actions y los secretos existentes del repositorio. Verifica los tres workflows y la revisión activa de Cloud Run al terminar.
