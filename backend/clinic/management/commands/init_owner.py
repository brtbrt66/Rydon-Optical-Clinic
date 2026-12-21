import getpass

from django.contrib.auth.password_validation import validate_password
from django.core.validators import validate_email
from django.core.exceptions import ValidationError
from django.db import transaction
from clinic.services import audit
from django.core.management.base import BaseCommand, CommandError
from clinic.models import User


class Command(BaseCommand):
    help = "Create the clinic's sole owner/optometrist account interactively."

    def add_arguments(self, parser):
        parser.add_argument("email")
        parser.add_argument("--first-name", default="")
        parser.add_argument("--last-name", default="")

    def handle(self, *args, **options):
        if User.objects.filter(role=User.Role.OWNER).exists():
            raise CommandError("An owner account already exists.")
        email = options["email"].strip().lower()
        try:
            validate_email(email)
        except ValidationError as exc:
            raise CommandError("Enter a valid owner email.") from exc
        if len(email) > 150 or User.objects.filter(email__iexact=email).exists():
            raise CommandError("This email already has an account.")
        password = getpass.getpass("Owner password: ")
        repeat = getpass.getpass("Confirm password: ")
        if password != repeat:
            raise CommandError("Passwords do not match.")
        user = User(username=email, email=email, first_name=options["first_name"], last_name=options["last_name"], role=User.Role.OWNER)
        try:
            user.full_clean(exclude=['password'])
            validate_password(password, user)
        except ValidationError as exc:
            raise CommandError(' '.join(exc.messages)) from exc
        with transaction.atomic():
            if User.objects.filter(role=User.Role.OWNER).exists():
                raise CommandError("An owner account already exists.")
            user.set_password(password)
            user.save()
            audit(user, 'owner_initialized', user)
        self.stdout.write(self.style.SUCCESS("Owner account created."))
