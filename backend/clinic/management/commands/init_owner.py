import getpass

from django.contrib.auth.password_validation import validate_password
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
        if User.objects.filter(email__iexact=email).exists():
            raise CommandError("This email already has an account.")
        password = getpass.getpass("Owner password: ")
        repeat = getpass.getpass("Confirm password: ")
        if password != repeat:
            raise CommandError("Passwords do not match.")
        user = User(username=email, email=email, first_name=options["first_name"], last_name=options["last_name"], role=User.Role.OWNER)
        validate_password(password, user)
        User.objects.create_superuser(username=email, email=email, password=password, first_name=user.first_name, last_name=user.last_name, role=User.Role.OWNER)
        self.stdout.write(self.style.SUCCESS("Owner account created."))
