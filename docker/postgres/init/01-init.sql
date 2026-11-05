-- Runs once when the volume is first created.
CREATE DATABASE leadforge_test OWNER leadforge;

\connect leadforge
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

\connect leadforge_test
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
