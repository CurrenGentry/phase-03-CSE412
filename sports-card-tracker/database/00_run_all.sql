-- Rebuilds the whole database from scratch. Run from this folder:
--     cd database
--     psql -d cardtracker -f 00_run_all.sql
\i 01_schema.sql
\i 02_seed_data.sql
