from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="GeoServerStyleScope",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("dataset_id", models.PositiveBigIntegerField()),
                ("user_id", models.PositiveBigIntegerField()),
                ("workspace", models.CharField(max_length=255)),
                ("style_name", models.CharField(max_length=255)),
                ("expires_at", models.DateTimeField(db_index=True)),
            ],
            options={
                "db_table": "geonoxt_geoserver_style_scope",
                "constraints": [
                    models.UniqueConstraint(
                        fields=("dataset_id", "user_id", "workspace", "style_name"),
                        name="geonoxt_gs_style_scope_uniq",
                    )
                ],
            },
        ),
    ]
