from datetime import date

from django import forms
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator

from . import rates
from .lease import PAYMENT_TYPES, inr, quantity
from .models import LeaseCase, Office, RateSchedule, User

MAX_AMOUNT = 1e12
MAX_YEARS = 200
START_YEARS = range(1900, 2201)


class LoginForm(AuthenticationForm):
    error_messages = AuthenticationForm.error_messages | {
        "invalid_login": "This username and password do not match, or the login has "
        "been disabled. Check both, or ask your administrator."
    }

    def clean_username(self):
        return User.normalize_username(self.cleaned_data["username"])

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if user.office and not user.office.active:
            raise ValidationError("This office account is closed.", code="closed")


def ask(form, **words):
    """Says what is missing in an empty field, for example "Enter the end date."."""
    for name, field in form.fields.items():
        what = words.get(name, "the " + short(field.label).lower())
        field.error_messages["required"] = f"Enter {what}."


def short(label):
    """The label without the unit: "Monthly rent (₹)" becomes "Monthly rent"."""
    return label.partition(" (")[0]


class NewPasswordForm(PasswordChangeForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["old_password"].label = "Current password"
        self.fields["new_password2"].label = "New password again"
        self.fields["new_password2"].help_text = "Type the new password again."
        ask(self, old_password="your current password", new_password1="a new password")

    def validate_password_for_user(self, user, password_field_name=None):
        # A weak password is explained at the first box, where it has to be changed.
        super().validate_password_for_user(user, "new_password1")

    def clean_new_password1(self):
        password = self.cleaned_data["new_password1"]
        if self.user.check_password(password):
            raise ValidationError("Choose a password different from the current one.")
        return password


def limits(minimum, maximum):
    return {
        "min_value": f"This cannot be less than {quantity(minimum)}.",
        "max_value": f"This cannot be more than {quantity(maximum)}.",
        "invalid": "Enter a number.",
    }


def plain(value):
    """25000.0 is shown as 25000."""
    return value if value is None else str(value).removesuffix(".0")


class PlainNumber(forms.NumberInput):
    def format_value(self, value):
        return plain(super().format_value(value))


def number(label, initial=0, step="any", maximum=MAX_AMOUNT, minimum=0):
    return forms.FloatField(
        label=label,
        initial=initial,
        min_value=minimum,
        max_value=maximum,
        error_messages=limits(minimum, maximum),
        widget=PlainNumber(attrs={"step": step}),
    )


def day(label):
    return forms.DateField(
        label=label, widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
    )


GROUPS = {
    "Term and rent": (
        "start_date",
        "end_date",
        "monthly_rent",
        "extent",
        "escalation",
        "esc_interval",
        "esc_unit",
    ),
    "Parking": ("car_count", "car_rate", "bike_count", "bike_rate"),
    "Maintenance": ("maint_mode", "maint_rate", "maint_fixed"),
}


class LeaseInputsForm(forms.Form):
    start_date = day("Start date")
    end_date = day("End date")
    extent = number("Lease extent (sq. ft)")
    monthly_rent = number("Monthly rent (₹)")
    escalation = number("Rent increase (%)", maximum=1000)
    esc_interval = number("Increase every", 1, "1", 1000, 1)
    esc_unit = forms.ChoiceField(
        label="Interval unit", choices=[("year", "Year(s)"), ("month", "Month(s)")]
    )
    car_count = number("Car parking (count)", step="1", maximum=100000)
    car_rate = number("Car parking rate (₹ / month)")
    bike_count = number("Two-wheeler parking (count)", step="1", maximum=100000)
    bike_rate = number("Two-wheeler rate (₹ / month)")
    maint_mode = forms.ChoiceField(
        label="Maintenance basis",
        choices=[("extent", "Extent × rate"), ("fixed", "Fixed monthly amount")],
    )
    maint_rate = number("Maintenance rate (₹ / sq. ft / month)")
    maint_fixed = number("Fixed maintenance (₹ / month)")
    service_tax = number("Service tax (%)", maximum=100)
    stamp_paid = number("Stamp already paid, NJ (₹)")

    def __init__(self, data=None, *args, payments=(), **kwargs):
        super().__init__(data, *args, **kwargs)
        ask(self)
        self.payment_rows = [(kind, plain(amount)) for kind, amount in payments]
        if data is not None:
            kinds, amounts = data.getlist("pay_type"), data.getlist("pay_amount")
            self.payment_rows = list(zip(kinds, amounts, strict=False))

    def groups(self):
        """The fields under their headings. New fields go into the last group."""
        groups, last = [], "Tax and stamp already paid"
        rest = list(self.fields)
        for title, names in GROUPS.items():
            groups.append((title, [self[n] for n in names]))
            rest = [n for n in rest if n not in names]
        return [*groups, (last, [self[n] for n in rest])]

    def clean(self):
        data = super().clean()
        start, end = data.get("start_date"), data.get("end_date")
        if start and end:
            if end < start:
                self.add_error("end_date", "The end date is before the start date.")
            elif start.year not in START_YEARS or end.year > start.year + MAX_YEARS:
                self.add_error("end_date", "Please check these dates.")
        payments = []
        amount_field = forms.FloatField(
            min_value=0, max_value=MAX_AMOUNT, error_messages=limits(0, MAX_AMOUNT)
        )
        if len(self.payment_rows) > 50:
            raise ValidationError("Too many payments.")
        for kind, amount in self.payment_rows:
            if not str(amount).strip():
                continue
            if kind not in dict(PAYMENT_TYPES):
                raise ValidationError("Unknown payment type.")
            try:
                payments.append([kind, amount_field.clean(amount)])
            except ValidationError as error:
                raise ValidationError(f"Payment: {error.messages[0]}") from error
        data["payments"] = payments
        return data


def to_json(data):
    return {k: v.isoformat() if isinstance(v, date) else v for k, v in data.items()}


class CaseForm(forms.ModelForm):
    class Meta:
        model = LeaseCase
        fields = ["document_ref", "lessor", "lessee", "property_details"]
        widgets = {"property_details": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        ask(self, lessor="the lessor's name", lessee="the lessee's name")


AMOUNTS = {"monthly_rent", "car_rate", "bike_rate", "maint_rate", "maint_fixed"}
AMOUNTS |= {"stamp_paid"}


def describe(name, value):
    """A value of the lease form as people read it: "₹ 25,000" or "01-04-2026"."""
    field = LeaseInputsForm.base_fields.get(name)
    if name == "payments":
        kinds = dict(PAYMENT_TYPES)
        return ", ".join(f"{kinds.get(k, k)} {inr(n)}" for k, n in value or ()) or "none"
    if value in (None, ""):
        return "empty"
    if isinstance(field, forms.DateField):
        return date.fromisoformat(value).strftime("%d-%m-%Y")
    if isinstance(field, forms.ChoiceField):
        return dict(field.choices).get(value, value)
    if name in AMOUNTS:
        # Paise are kept, or a change of 50 paise would read like no change.
        return inr(value) if value == int(value) else f"₹ {quantity(value)}"
    if isinstance(field, forms.FloatField):
        return quantity(value) + ("%" if "(%)" in field.label else "")
    return value


def changes(before, after):
    """What was changed in a lease, for the history."""
    fields = CaseForm.base_fields | LeaseInputsForm.base_fields
    return "; ".join(
        f"{short(fields[name].label) if name in fields else name.capitalize()}: "
        f"{describe(name, before.get(name))} → {describe(name, value)}"
        for name, value in after.items()
        if before.get(name) != value
    )


class OfficeForm(forms.ModelForm):
    class Meta:
        model = Office
        fields = ["name"]
        labels = {"name": "Office name"}
        error_messages = {
            "name": {"unique": "There is already an office with this name."}
        }


class RateScheduleForm(forms.ModelForm):
    start = day("First day")
    end = day("Last day")

    class Meta:
        model = RateSchedule
        fields = ["start", "end", "reference"]
        labels = {"reference": "Order (proceedings number and date)"}
        help_texts = {
            "reference": "Printed on the inspection report, after “TNPWD”. "
            "For example: Proc. No. … dated …"
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["reference"].when_needed = "needed before publishing"

    def clean(self):
        data = super().clean()
        start, end = data.get("start"), data.get("end")
        if start and end:
            if end < start:
                self.add_error("end", "The last day is before the first day.")
            elif start.year not in START_YEARS:
                self.add_error("start", "Please check this date.")
            elif rates.too_long(start, end):
                self.add_error("end", rates.TOO_LONG)
        return data


class WithdrawForm(forms.Form):
    reason = forms.CharField(
        label="Reason",
        max_length=500,
        help_text="Shown in the history of every office. For example: rate for class A "
        "mistyped.",
        error_messages={"required": "Give a reason for withdrawing these rates."},
        widget=forms.TextInput(attrs={"autocomplete": "off"}),
    )
    checked = forms.BooleanField(
        label="Every office stops using these rates",
        error_messages={"required": "Tick the box to confirm."},
    )


class NewUserForm(forms.ModelForm):
    first_name = forms.CharField(label="Full name", max_length=150)

    class Meta:
        model = User
        fields = ["first_name", "username", "role"]
        help_texts = {
            "username": "Letters a to z, numbers and . _ - only. Used to sign in.",
            "role": "An officer can do everything staff can, and also approves, "
            "reopens and sees the history.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        ask(self, username="a username")
        # Django's own rule also allows @ and +, and its message says so.
        self.fields["username"].validators = [
            RegexValidator(
                r"^[A-Za-z0-9._-]+\Z",
                "Use only letters a to z, numbers and . _ - without spaces.",
            )
        ]
        # Shorter than in the model, so that they are not cut off on a phone.
        self.fields["role"].choices = [
            (User.OFFICER, "Officer: approves"),
            (User.STAFF, "Staff: creates and edits"),
            (User.VIEWER, "Viewer: reads only"),
        ]
        self.fields["role"].initial = User.STAFF

    def clean_username(self):
        name = User.normalize_username(self.cleaned_data["username"])
        if User.objects.filter(username__iexact=name).exists():
            raise ValidationError("This username is already taken.")
        return name
