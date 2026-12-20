-- Execute as a PostgreSQL superuser / database administrator.
-- Use a strong unique password instead of the example value.
CREATE ROLE autoservice_app LOGIN PASSWORD 'REPLACE_WITH_STRONG_PASSWORD';
CREATE DATABASE autoservice OWNER autoservice_app;
