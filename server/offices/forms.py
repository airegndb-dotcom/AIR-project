from datetime import date
from decimal import Decimal
from itertools import zip_longest

from django import forms
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.utils.html import format_html

from . import amounts, rates
from .lease import PAYMENT_TYPES, every_years, inr, quantity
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
            raise ValidationError(
                "This office account is closed. Ask your administrator.", code="closed"
            )


def ask(form, **words):
    """Says what is missing in an empty field, for example "Enter the end date."."""
    for name, field in form.fields.items():
        what = words.get(name, "the " + short(field.label).lower())
        field.error_messages["required"] = f"Enter {what}."


def never_cut(form):
    """With maxlength a browser cuts pasted text in silence. The server says it instead."""
    for field in form.fields.values():
        if field.widget.attrs.pop("maxlength", None):
            field.error_messages["max_length"] = (
                f"This is longer than {field.max_length} characters. Shorten it."
            )


def short(label):
    """The label without the unit: "Monthly rent (₹)" becomes "Monthly rent"."""
    return label.partition(" (")[0]


class NewPasswordForm(PasswordChangeForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # The first one was given to them by an administrator.
        kind = "temporary" if self.user.must_change_password else "current"
        self.fields["old_password"].label = f"{kind.capitalize()} password"
        self.fields["new_password2"].label = "New password again"
        self.fields["new_password2"].help_text = "Type the new password again."
        ask(self, old_password=f"your {kind} password", new_password1="a new password")
        self.error_messages = self.error_messages | {
            "password_incorrect": f"The {kind} password is not right. Type it again."
        }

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
        "invalid": amounts.NOT_READ,
        "whole": "This must be a whole number, like 12.",
    }


def plain(value):
    """25000.0 is shown as 25000. What someone typed stays as it was typed."""
    if value is None or isinstance(value, str):
        return value
    return format(Decimal(str(value)), "f").removesuffix(".0")


class PlainNumber(forms.TextInput):
    """A text box: one of type "number" gives nothing at all for "1,00,000/-"."""

    def format_value(self, value):
        return plain(value)


class NumberField(forms.FloatField):
    def __init__(self, whole=False, minimum=0, maximum=MAX_AMOUNT, **kwargs):
        self.whole = whole
        super().__init__(
            min_value=minimum,
            max_value=maximum,
            error_messages=limits(minimum, maximum),
            widget=PlainNumber(attrs={"inputmode": "decimal"}),
            **kwargs,
        )

    def to_python(self, value):
        if value in self.empty_values or not str(value).strip():
            return None
        number = amounts.read(value)
        if number is None:
            raise ValidationError(self.error_messages["invalid"], code="invalid")
        if self.whole and number % 1:
            raise ValidationError(self.error_messages["whole"], code="whole")
        return float(number)


def number(label, initial=0, **kwargs):
    return NumberField(label=label, initial=initial, **kwargs)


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
    esc_interval = number("Increase every", 1, whole=True, minimum=1, maximum=1000)
    esc_unit = forms.ChoiceField(
        label="Interval unit", choices=[("year", "Year(s)"), ("month", "Month(s)")]
    )
    car_count = number("Car parking (count)", whole=True, maximum=100000)
    car_rate = number("Car parking rate (₹ / month)")
    bike_count = number("Two-wheeler parking (count)", whole=True, maximum=100000)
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
        if data is not None:
            kinds, typed = data.getlist("pay_type"), data.getlist("pay_amount")
            payments = zip_longest(kinds, typed, fillvalue="")
        self.payment_rows = [
            {"kind": kind, "amount": plain(amount), "wrong": ""}
            for kind, amount in payments
        ]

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
                text = "The end date is before the start date. Correct one of them."
                self.add_error("end_date", text)
            elif start.year not in START_YEARS or end.year > start.year + MAX_YEARS:
                self.add_error("end_date", "Please check these dates.")
        if len(self.payment_rows) > 50:
            raise ValidationError(
                "There are too many payments. Enter several of one type as one sum."
            )
        data["payments"] = payments = []
        field = NumberField()
        field.error_messages["required"] = "Enter the amount, or remove this payment."
        for place, row in enumerate(self.payment_rows, 1):
            # A payment is never left out in silence: that would lower the duty.
            try:
                if row["kind"] not in dict(PAYMENT_TYPES):
                    raise ValidationError("Choose the payment type.")
                payments.append([row["kind"], field.clean(row["amount"])])
            except ValidationError as error:
                row["wrong"] = error.messages[0]
                text = '<a href="#pay-{}">Payment {}: {}</a>'
                self.add_error(None, format_html(text, place, place, error.messages[0]))
        return data


def every(number, unit):
    return unit if str(number) == "1" else f"{number} {unit}s"


def to_know(data):
    """Typed figures that do not count, or count differently, because of another field."""
    pairs = [("car_rate", "car_count"), ("bike_rate", "bike_count")]
    pairs += [("car_count", "car_rate"), ("bike_count", "bike_rate")]
    if data["maint_mode"] == "fixed":
        notes = [("maint_rate", "the maintenance basis is a fixed monthly amount")]
    else:
        notes = [("maint_fixed", "the maintenance basis is extent × rate")]
        pairs.append(("maint_rate", "extent"))
    fields = LeaseInputsForm.base_fields
    notes += [(a, f"“{short(fields[b].label)}” is 0") for a, b in pairs if not data[b]]
    said = [
        f"{fields[name].label} {quantity(data[name])} is not used, because {why}."
        for name, why in notes
        if data[name]
    ]
    # Before whole numbers were asked for, "every 1.5 years" could be saved.
    whole = 12 if data["esc_unit"] == "month" else 1
    if data["escalation"] and data["esc_interval"] % whole:
        years = every_years(data)
        asked = quantity(data["esc_interval"])
        said.append(
            f"The rent goes up at the start of a lease year only, so an increase every "
            f"{every(asked, data['esc_unit'])} counts as every {every(years, 'year')}."
        )
    return said


def to_json(data):
    return {k: v.isoformat() if isinstance(v, date) else v for k, v in data.items()}


class CaseForm(forms.ModelForm):
    class Meta:
        model = LeaseCase
        fields = ["document_ref", "lessor", "lessee", "property_details"]
        widgets = {"property_details": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        never_cut(self)
        ask(self, lessor="the lessor's name", lessee="the lessee's name")


AMOUNTS = {"monthly_rent", "car_rate", "bike_rate", "maint_rate", "maint_fixed"}
AMOUNTS |= {"stamp_paid"}


def money(value):
    """Paise are kept, or a change of 50 paise would read like no change."""
    return inr(value) if value == int(value) else f"₹ {quantity(value)}"


def describe(name, value):
    """A value of the lease form as people read it: "₹ 25,000" or "01-04-2026"."""
    field = LeaseInputsForm.base_fields.get(name)
    if name == "payments":
        kinds = dict(PAYMENT_TYPES)
        said = [f"{kinds.get(k, k)} {money(n)}" for k, n in value or ()]
        return ", ".join(said) or "none"
    if value in (None, ""):
        return "empty"
    if isinstance(field, forms.DateField):
        return date.fromisoformat(value).strftime("%d-%m-%Y")
    if isinstance(field, forms.ChoiceField):
        return dict(field.choices).get(value, value)
    if name in AMOUNTS:
        return money(value)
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
            "name": {
                "unique": "There is already an office with this name. Choose another one."
            }
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        never_cut(self)
        ask(self)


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
        never_cut(self)
        self.fields["reference"].when_needed = "needed before publishing"

    def clean(self):
        data = super().clean()
        start, end = data.get("start"), data.get("end")
        if start and end:
            if end < start:
                text = "The last day is before the first day. Correct one of them."
                self.add_error("end", text)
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

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        never_cut(self)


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
        never_cut(self)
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
            raise ValidationError("This username is already taken. Choose another one.")
        return name
