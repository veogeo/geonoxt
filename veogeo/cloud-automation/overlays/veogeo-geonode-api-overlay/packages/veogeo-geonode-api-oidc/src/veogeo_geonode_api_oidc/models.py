from django.conf import settings
from django.db import models


class OIDCIdentity(models.Model):
    """Explicit link from one trusted OIDC subject to one local GeoNode user."""

    issuer = models.URLField(max_length=2048)
    subject = models.CharField(max_length=512)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="oidc_identities")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("issuer", "subject"), name="veogeo_oidc_issuer_subject_uniq"),
            models.UniqueConstraint(fields=("issuer", "user"), name="veogeo_oidc_issuer_user_uniq"),
        ]
        indexes = [models.Index(fields=("user", "issuer"), name="veogeo_oidc_user_issuer_idx")]

    def __str__(self):
        return f"{self.issuer} / {self.subject} → {self.user_id}"
