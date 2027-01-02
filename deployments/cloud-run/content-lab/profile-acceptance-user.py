"""Create or remove a low-privilege account for deployed profile acceptance."""

import os

from django.contrib.auth import get_user_model


action = os.environ.get("NOXT_PROFILE_ACCEPTANCE_ACTION")
username = os.environ.get("NOXT_PROFILE_ACCEPTANCE_USERNAME")
password = os.environ.get("NOXT_PROFILE_ACCEPTANCE_PASSWORD")
if not username:
    raise RuntimeError("NOXT_PROFILE_ACCEPTANCE_USERNAME is required")

User = get_user_model()
if action == "create":
    if not password:
        raise RuntimeError("NOXT_PROFILE_ACCEPTANCE_PASSWORD is required to create the account")
    if User.objects.filter(username=username).exists():
        raise RuntimeError("Refusing to reuse an existing profile acceptance account")
    user = User.objects.create_user(
        username=username,
        email=f"{username}@example.invalid",
        password=password,
    )
    user.is_active = True
    user.is_staff = False
    user.is_superuser = False
    user.save(update_fields=["is_active", "is_staff", "is_superuser"])
    print("Created low-privilege profile acceptance account")
elif action == "delete":
    user = User.objects.filter(username=username).first()
    if user is not None:
        if user.is_staff or user.is_superuser:
            raise RuntimeError("Refusing to delete a privileged profile acceptance account")
        user.delete()
    print("Removed profile acceptance account if present")
else:
    raise RuntimeError("NOXT_PROFILE_ACCEPTANCE_ACTION must be create or delete")
