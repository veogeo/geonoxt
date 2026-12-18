from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction

from veogeo_geonode_api_oidc.authentication import _trusted_providers
from veogeo_geonode_api_oidc.models import OIDCIdentity


class Command(BaseCommand):
    help = "Link a trusted OIDC issuer/subject to an existing GeoNode user."

    def add_arguments(self, parser):
        parser.add_argument("--issuer", required=True)
        parser.add_argument("--subject", required=True)
        parser.add_argument("--user", required=True, help="Value for the configured user model's USERNAME_FIELD")

    @transaction.atomic
    def handle(self, *args, **options):
        issuer = options["issuer"]
        subject = options["subject"]
        if issuer not in _trusted_providers():
            raise CommandError("The issuer is not present in VEOGEO_OIDC_PROVIDERS.")

        user_model = get_user_model()
        try:
            user = user_model._default_manager.get(**{user_model.USERNAME_FIELD: options["user"]})
        except user_model.DoesNotExist as error:
            raise CommandError("No local GeoNode user matches that identifier.") from error

        existing = OIDCIdentity.objects.filter(issuer=issuer, subject=subject).first()
        if existing:
            if existing.user_id != user.pk:
                raise CommandError("This OIDC identity is already linked to a different GeoNode user.")
            self.stdout.write(self.style.SUCCESS("OIDC identity is already linked to this user."))
            return

        try:
            OIDCIdentity.objects.create(issuer=issuer, subject=subject, user=user)
        except IntegrityError as error:
            raise CommandError("This user already has an identity for that issuer.") from error
        self.stdout.write(self.style.SUCCESS(f"Linked OIDC subject to GeoNode user {user.pk}."))
