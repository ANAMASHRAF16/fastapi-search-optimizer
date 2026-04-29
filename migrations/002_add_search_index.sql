-- THE FIX (part 1 of 2): create indexes for fast text search.
--
-- pg_trgm gives Postgres a trigram-based similarity operator and lets
-- a GIN index accelerate ILIKE '%foo%' searches. Without these indexes,
-- every search is a sequential scan of the entire products table.
--
-- Why GIN over BTREE: BTREE indexes can only accelerate prefix searches
-- (LIKE 'foo%'), not the substring matches we use (ILIKE '%foo%').
-- GIN with gin_trgm_ops handles substring matches at full speed.

CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE INDEX IF NOT EXISTS idx_products_name_trgm
    ON products USING gin (name gin_trgm_ops);

CREATE INDEX IF NOT EXISTS idx_products_description_trgm
    ON products USING gin (description gin_trgm_ops);

-- Diagnostics: run this after the index is built to confirm Postgres uses it.
-- EXPLAIN ANALYZE
--   SELECT id, name FROM products
--   WHERE name ILIKE '%phone%' OR description ILIKE '%phone%'
--   LIMIT 20;
