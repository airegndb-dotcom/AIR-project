import runpy
import shutil
from datetime import date

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from offices.forms import to_json
from offices.lease import calculate
from offices.models import LeaseCase, Office, User, record
from offices.views import next_number

DEMO = [
    ("admin", "Demo Administrator", User.ADMIN),
    ("officer", "Demo Officer", User.OFFICER),
    ("staff", "Demo Staff", User.STAFF),
    ("viewer", "Demo Viewer", User.VIEWER),
]
SAMPLE = {
    "start_date": date(2026, 4, 1),
    "end_date": date(2029, 3, 31),
    "extent": 0.0,
    "monthly_rent": 25000.0,
    "escalation": 5.0,
    "esc_interval": 1.0,
    "esc_unit": "year",
    "car_count": 1.0,
    "car_rate": 1000.0,
    "bike_count": 0.0,
    "bike_rate": 0.0,
    "maint_mode": "extent",
    "maint_rate": 0.0,
    "maint_fixed": 0.0,
    "service_tax": 0.0,
    "stamp_paid": 0.0,
    "payments": [["Security Deposit", 100000.0]],
}


def add_sheet(office, renew):
    """Puts the sheet with sample data in place. Only replaces one if asked to."""
    main = settings.BASE_DIR.parent
    # The demo office gets a version of its own, so that it starts with the sample rows.
    own = settings.SHEET_FILE.with_name(f"office-{office.pk}.html")
    if settings.SHEET_FILE.exists() and not renew:
        return False
    if not (main / "build.py").is_file():
        return False
    runpy.run_path(str(main / "build.py"))
    settings.SHEET_FILE.parent.mkdir(exist_ok=True)
    shutil.copy(main / "dist/Lease_Calculation_Sheet.html", settings.SHEET_FILE)
    if renew or not own.exists():
        shutil.copy(settings.SHEET_FILE, own)
    return True


class Command(BaseCommand):
    help = "Creates a demo office with well-known logins. Development mode only."

    def add_arguments(self, parser):
        parser.add_argument(
            "--new-sheet",
            action="store_true",
            help="build the sheet from src/ again and replace the demo office's",
        )

    @transaction.atomic
    def handle(self, new_sheet=False, **options):
        # These passwords are public, so they must never exist on a real server.
        if not settings.DEBUG:
            raise CommandError("Demo logins are only allowed with APP_DEV=1.")
        office, _ = Office.objects.get_or_create(name="Demo Registrar Office")
        if add_sheet(office, new_sheet):
            self.stdout.write("Added the full sheet with sample data.")
        self.stdout.write("Demo logins (username / password):")
        for username, name, role in DEMO:
            user, new = User.objects.get_or_create(
                username=username,
                defaults={
                    "first_name": name,
                    "role": role,
                    "office": None if role == User.ADMIN else office,
                    "must_change_password": False,
                },
            )
            if new:
                user.set_password(f"demo-{username}")
                user.save()
                self.stdout.write(f"  {username:8} / demo-{username}")
            else:
                self.stdout.write(f"  {username:8} already exists, left unchanged")
        staff = User.objects.get(username="staff")
        if staff.office == office and not office.leasecase_set.exists():
            case = LeaseCase.objects.create(
                office=office,
                number=next_number(office),
                document_ref="TP/100000001/2026",
                lessor="Sample Lessor",
                lessee="Sample Lessee",
                property_details="Sample shop, First Street",
                inputs=to_json(SAMPLE),
                result=calculate(SAMPLE),
                created_by=staff,
            )
            record(staff, "Created", case, "Demo sample")
