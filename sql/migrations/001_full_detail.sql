-- Upgrade existing MVP constraints in place. Gold tables may not exist yet.
-- Preserve the overview/detail pairing and the Bronze source_row_count rules.
DO $migration$
DECLARE
    old record;
    replacement text;
BEGIN
    FOR old IN
        SELECT conrelid::regclass AS rel, conname, pg_get_constraintdef(oid) AS definition
        FROM pg_constraint
        WHERE contype = 'c'
          AND conrelid IN (to_regclass('ops.data_snapshots'), to_regclass('ops.gold_build_pins'),
                           to_regclass('ops.publication_snapshots'), to_regclass('gold.book_monthly_stats'),
                           to_regclass('gold.book_source_lineage'))
          AND pg_get_constraintdef(oid) LIKE '%scope_id%SELECTED_DETAIL%'
          AND pg_get_constraintdef(oid) NOT LIKE '%ALL_ELIGIBLE_DETAIL%'
    LOOP
        replacement := replace(old.definition,
            'scope_id = ''SELECTED_DETAIL''::text',
            'scope_id IN (''SELECTED_DETAIL'', ''ALL_ELIGIBLE_DETAIL'')');
        IF replacement = old.definition THEN
            replacement := replace(old.definition,
                'ARRAY[''ALL_ELIGIBLE_AGG''::text, ''SELECTED_DETAIL''::text]',
                'ARRAY[''ALL_ELIGIBLE_AGG''::text, ''SELECTED_DETAIL''::text, ''ALL_ELIGIBLE_DETAIL''::text]');
        END IF;
        IF replacement = old.definition THEN
            RAISE EXCEPTION 'Unsupported scope constraint %.%', old.rel, old.conname;
        END IF;
        EXECUTE format('ALTER TABLE %s DROP CONSTRAINT %I, ADD CONSTRAINT %I %s',
                       old.rel, old.conname, old.conname, replacement);
    END LOOP;

    FOR old IN
        SELECT attrelid::regclass AS rel FROM pg_attribute
        WHERE attrelid IN (to_regclass('ops.data_publications'), to_regclass('gold.dim_book_record'))
          AND attname = 'cohort_sha256'
          AND NOT EXISTS (SELECT FROM pg_constraint c
                          WHERE c.conrelid = attrelid AND c.conname = 'cohort_identity_check')
    LOOP
        EXECUTE format('ALTER TABLE %s ALTER COLUMN cohort_sha256 DROP NOT NULL,
                        ADD CONSTRAINT cohort_identity_check CHECK (
                           (identity_version = ''eligible_tuple_v1'') = (cohort_sha256 IS NULL))', old.rel);
    END LOOP;
END
$migration$;
