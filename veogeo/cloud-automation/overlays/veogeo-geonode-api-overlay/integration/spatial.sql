CREATE EXTENSION IF NOT EXISTS postgis;

CREATE DATABASE spatial_v4_it OWNER v4_suite;
\connect spatial_v4_it
CREATE EXTENSION IF NOT EXISTS postgis;

CREATE DATABASE geoserver_v4_it OWNER v4_suite;
\connect geoserver_v4_it
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE SCHEMA pgconfig AUTHORIZATION v4_suite;
CREATE SCHEMA acl AUTHORIZATION v4_suite;
