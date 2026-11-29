-- geonode.sh creates geonode_data and its geonode_geodata owner first.


\getenv geoserver_cloud_user GEOSERVER_CLOUD_PG_USER
\getenv geoserver_cloud_password GEOSERVER_CLOUD_PG_PASSWORD
\getenv geoserver_cloud_database GEOSERVER_CLOUD_PG_DATABASE

SELECT format('CREATE ROLE %I LOGIN PASSWORD %L', :'geoserver_cloud_user', :'geoserver_cloud_password')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'geoserver_cloud_user')
\gexec

SELECT format('ALTER ROLE %I WITH LOGIN PASSWORD %L', :'geoserver_cloud_user', :'geoserver_cloud_password')
\gexec

SELECT format('CREATE DATABASE %I OWNER %I', :'geoserver_cloud_database', :'geoserver_cloud_user')
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = :'geoserver_cloud_database')
\gexec

SELECT format('ALTER DATABASE %I OWNER TO %I', :'geoserver_cloud_database', :'geoserver_cloud_user')
\gexec

\connect :geoserver_cloud_database
CREATE EXTENSION IF NOT EXISTS postgis;
