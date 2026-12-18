from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("geonode_taskferry_media", "0001_initial")]

    operations = [
        migrations.AddField(
            model_name="taskexecution",
            name="dispatch_attempt_count",
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="taskexecution",
            name="last_dispatch_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="taskexecution",
            name="provider_id",
            field=models.CharField(blank=True, default="", max_length=1024),
        ),
        migrations.AddField(
            model_name="taskexecution",
            name="submission_generation",
            field=models.PositiveIntegerField(default=1),
        ),
        migrations.AlterField(
            model_name="taskexecution",
            name="state",
            field=models.CharField(
                choices=[
                    ("QUEUED", "Queued"),
                    ("RUNNING", "Running"),
                    ("RETRYING", "Retrying"),
                    ("SUCCEEDED", "Succeeded"),
                    ("FAILED", "Failed"),
                    ("EXPIRED", "Expired before execution"),
                    ("SUPERSEDED", "Superseded by a newer resource revision"),
                    ("DISPATCH_FAILED", "Dispatch failed"),
                ],
                db_index=True,
                default="QUEUED",
                max_length=20,
            ),
        ),
    ]
