-- ============================================================
-- Production migration: add is_admin column to customers table
-- Database: PostgreSQL (LalehzarHub production)
-- Idempotent: safe to run multiple times
-- ============================================================
-- Run with:
--   psql -U <user> -d <dbname> -f add_is_admin.sql
-- or via your migration tool / ORM (Alembic) as a raw SQL step.
-- ============================================================

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM information_schema.columns
        WHERE table_schema = 'public'
          AND table_name   = 'customers'
          AND column_name  = 'is_admin'
    ) THEN
        ALTER TABLE customers
            ADD COLUMN is_admin BOOLEAN NOT NULL DEFAULT FALSE;
        RAISE NOTICE 'Column is_admin added to customers';
    ELSE
        RAISE NOTICE 'Column is_admin already exists on customers; skipping';
    END IF;
END $$;

-- Optional: grant admin role to an existing customer by email.
-- Uncomment and replace the email before running:
-- UPDATE customers
--    SET is_admin = TRUE
--  WHERE email = 'admin@example.com';

-- Optional: SQLite equivalent (for local/dev):
-- ALTER TABLE customers ADD COLUMN is_admin INTEGER NOT NULL DEFAULT 0;
