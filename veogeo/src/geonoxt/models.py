from django.db import models


class GeoServerStyleScope(models.Model):
    """Short-lived user and dataset scope for MapStore temporary styles."""

    dataset_id = models.PositiveBigIntegerField()
    user_id = models.PositiveBigIntegerField()
    workspace = models.CharField(max_length=255)
    style_name = models.CharField(max_length=255)
    expires_at = models.DateTimeField(db_index=True)

    class Meta:
        db_table = "geonoxt_geoserver_style_scope"
        constraints = [
            models.UniqueConstraint(
                fields=("dataset_id", "user_id", "workspace", "style_name"),
                name="geonoxt_gs_style_scope_uniq",
            )
        ]
