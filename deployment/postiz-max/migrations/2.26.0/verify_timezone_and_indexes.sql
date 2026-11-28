-- Read-only post-migration verification. Raises an error for an absent or
-- mismatched nullable column, or any absent/invalid/wrongly-defined index.
-- The canonical key clause also rejects nondefault opclasses/collations/order;
-- equal total/key counts reject INCLUDE columns.
DO $$
DECLARE
    expected record;
    actual_definition text;
    expected_key_clause text;
    key_attribute_count integer;
    total_attribute_count integer;
    is_acceptable boolean;
    timezone_data_type text;
    timezone_nullable text;
    timezone_default text;
BEGIN
    SELECT data_type, is_nullable, column_default
      INTO timezone_data_type, timezone_nullable, timezone_default
      FROM information_schema.columns
     WHERE table_schema = current_schema()
       AND table_name = 'User'
       AND column_name = 'timezoneName';

    IF NOT FOUND OR timezone_data_type <> 'text' OR timezone_nullable <> 'YES'
       OR timezone_default IS NOT NULL THEN
        RAISE EXCEPTION 'POSTIZ_2260_TIMEZONE_COLUMN_INVALID';
    END IF;

    FOR expected IN
        SELECT * FROM (VALUES
            ('User', 'User_providerId_providerName_idx', ARRAY['providerId', 'providerName']::text[]),
            ('Post', 'Post_publishDate_state_deletedAt_parentPostId_integrationId_idx', ARRAY['publishDate', 'state', 'deletedAt', 'parentPostId', 'integrationId', 'organizationId', 'creationMethod']::text[]),
            ('Post', 'Post_organizationId_publishDate_idx', ARRAY['organizationId', 'publishDate']::text[]),
            ('Notifications', 'Notifications_organizationId_createdAt_deletedAt_idx', ARRAY['organizationId', 'createdAt', 'deletedAt']::text[]),
            ('Errors', 'Errors_createdAt_platform_idx', ARRAY['createdAt', 'platform']::text[])
        ) AS pins(table_name, index_name, columns)
    LOOP
        SELECT format(
            'USING btree (%s)',
            array_to_string(ARRAY(
                SELECT format('%I', column_name)
                  FROM unnest(expected.columns) WITH ORDINALITY AS expected_column(column_name, ord)
                 ORDER BY ord
            ), ', ')
        ) INTO expected_key_clause;

        SELECT
            pg_get_indexdef(index_info.indexrelid),
            index_info.indnkeyatts,
            index_info.indnatts,
            index_info.indisvalid AND index_info.indisready AND NOT index_info.indisunique
                AND index_info.indpred IS NULL AND index_info.indexprs IS NULL
                AND access_method.amname = 'btree'
          INTO actual_definition, key_attribute_count, total_attribute_count, is_acceptable
          FROM pg_class AS table_info
          JOIN pg_namespace AS table_namespace ON table_namespace.oid = table_info.relnamespace
          JOIN pg_index AS index_info ON index_info.indrelid = table_info.oid
          JOIN pg_class AS index_table ON index_table.oid = index_info.indexrelid
          JOIN pg_am AS access_method ON access_method.oid = index_table.relam
         WHERE table_namespace.nspname = current_schema()
           AND table_info.relname = expected.table_name
           AND index_table.relname = expected.index_name;

        IF NOT FOUND OR key_attribute_count <> cardinality(expected.columns)
           OR total_attribute_count <> key_attribute_count
           OR strpos(actual_definition, expected_key_clause) = 0
           OR is_acceptable IS DISTINCT FROM TRUE THEN
            RAISE EXCEPTION 'POSTIZ_2260_INDEX_INVALID: %', expected.index_name;
        END IF;
    END LOOP;
END $$;
