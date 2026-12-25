-- Upgrade the two-row MVP dimension without rewriting published facts.
DO $upgrade$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_attribute
                   WHERE attrelid = 'gold.dim_format'::regclass
                     AND attname = 'material_family' AND NOT attisdropped) THEN
        ALTER TABLE gold.dim_format
            DROP CONSTRAINT dim_format_format_key_check,
            ADD CONSTRAINT dim_format_format_key_check
                CHECK (format_key IN ('EBOOK', 'PRINT_BOOK', 'AUDIOBOOK', 'COMIC')),
            ADD COLUMN material_family text NOT NULL DEFAULT 'BOOK';
        ALTER TABLE gold.dim_format
            ALTER COLUMN material_family DROP DEFAULT,
            ADD CHECK (material_family = CASE WHEN format_key IN ('EBOOK','PRINT_BOOK')
                                              THEN 'BOOK' ELSE format_key END);
    END IF;
END
$upgrade$;
