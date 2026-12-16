from schema_sources import migration_tables


def test_a_renamed_table_keeps_its_columns_under_the_new_name():
    tables = migration_tables([
        "CREATE TABLE public.p (id integer, code text);"
        "ALTER TABLE public.p RENAME TO s;"
        "ALTER TABLE public.s RENAME CONSTRAINT p_pkey TO s_pkey;"
        "ALTER TABLE s RENAME COLUMN code TO name;"
    ])
    assert tables == {"s": ["id", "name"]}
