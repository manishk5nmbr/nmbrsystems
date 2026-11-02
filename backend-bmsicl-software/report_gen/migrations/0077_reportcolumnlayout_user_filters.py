"""Personal (per-login) column layouts.

Some databases already have ``rg_report_column_layouts.user_id`` and the
``(user_id, code)`` constraint (added outside this migration chain), others do not.
The database operations below are idempotent so the same migration works on a fresh
database and on one where those pieces exist. No rows are changed, moved or deleted.
"""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

TABLE = "rg_report_column_layouts"

FORWARD_SQL = [
    f"ALTER TABLE {TABLE} ADD COLUMN IF NOT EXISTS user_id bigint NULL;",
    f"""ALTER TABLE {TABLE}
        ADD COLUMN IF NOT EXISTS filters jsonb NOT NULL DEFAULT '{{}}'::jsonb;""",
    f"ALTER TABLE {TABLE} ALTER COLUMN filters DROP DEFAULT;",
    # Foreign key to the user table, only if user_id has none yet.
    f"""DO $$
    BEGIN
      IF NOT EXISTS (
        SELECT 1 FROM pg_constraint c
        JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = ANY (c.conkey)
        WHERE c.conrelid = '{TABLE}'::regclass
          AND c.contype = 'f' AND a.attname = 'user_id'
      ) THEN
        ALTER TABLE {TABLE}
          ADD CONSTRAINT rg_report_column_lay_user_id_fk_authentic
          FOREIGN KEY (user_id) REFERENCES authentication_user (id)
          DEFERRABLE INITIALLY DEFERRED;
      END IF;
    END $$;""",
    # code is no longer unique on its own (one row per login per report).
    f"""DO $$
    DECLARE r record;
    BEGIN
      FOR r IN
        SELECT c.conname FROM pg_constraint c
        WHERE c.conrelid = '{TABLE}'::regclass AND c.contype = 'u'
          AND array_length(c.conkey, 1) = 1
          AND (SELECT attname FROM pg_attribute
               WHERE attrelid = c.conrelid AND attnum = c.conkey[1]) = 'code'
      LOOP
        EXECUTE 'ALTER TABLE {TABLE} DROP CONSTRAINT ' || quote_ident(r.conname);
      END LOOP;
      FOR r IN
        SELECT indexname FROM pg_indexes
        WHERE schemaname = current_schema() AND tablename = '{TABLE}'
          AND indexdef LIKE '%(code varchar_pattern_ops)%'
      LOOP
        EXECUTE 'DROP INDEX ' || quote_ident(r.indexname);
      END LOOP;
    END $$;""",
    f"""DO $$
    BEGIN
      IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = '{TABLE}'::regclass
          AND conname = 'rg_column_layout_user_code_uniq'
      ) THEN
        ALTER TABLE {TABLE}
          ADD CONSTRAINT rg_column_layout_user_code_uniq UNIQUE (user_id, code);
      END IF;
    END $$;""",
    f"""CREATE UNIQUE INDEX IF NOT EXISTS rg_column_layout_default_code_uniq
        ON {TABLE} (code) WHERE user_id IS NULL;""",
]


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("report_gen", "0076_alter_projectaudit_action"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.AlterField(
                    model_name="reportcolumnlayout",
                    name="code",
                    field=models.CharField(max_length=64),
                ),
                migrations.AddField(
                    model_name="reportcolumnlayout",
                    name="user",
                    field=models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="rg_login_column_layouts",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                migrations.AddField(
                    model_name="reportcolumnlayout",
                    name="filters",
                    field=models.JSONField(blank=True, default=dict),
                ),
                migrations.AddConstraint(
                    model_name="reportcolumnlayout",
                    constraint=models.UniqueConstraint(
                        fields=("user", "code"), name="rg_column_layout_user_code_uniq"
                    ),
                ),
                migrations.AddConstraint(
                    model_name="reportcolumnlayout",
                    constraint=models.UniqueConstraint(
                        condition=models.Q(("user__isnull", True)),
                        fields=("code",),
                        name="rg_column_layout_default_code_uniq",
                    ),
                ),
            ],
            # Reverse is a no-op: never drop user_id, it may predate this migration.
            database_operations=[
                migrations.RunSQL(FORWARD_SQL, reverse_sql=migrations.RunSQL.noop)
            ],
        ),
    ]
