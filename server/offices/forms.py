from datetime import date

from django import forms
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm
from django.core.exceptions import ValidationError

from .lease import PAYMENT_TYPES
from .models import LeaseCase, Office, RateSchedule, User

MAX_AMOUNT = 1e12
MAX_YEARS = 200
START_YEARS = range(1900, 2201)


class LoginForm(AuthenticationForm):
    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if user.office and not user.office.active:
            raise ValidationError("This office account is closed.", code="closed")


class NewPasswordForm(PasswordChangeForm):
    def clean_new_password1(self):
        password = self.cleaned_data["new_password1"]
        if self.user.check_password(password):
            raise ValidationError("Choose a password different from the current one.")
        return password


def number(label, initial=0, step="any", maximum=MAX_AMOUNT, minimum=0):
    return forms.FloatField(
        label=label,
        initial=initial,
        min_value=minimum,
        max_value=maximum,
        widget=forms.NumberInput(attrs={"step": step}),
    )


def day(label):
    return forms.DateField(
        label=label, widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
    )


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
        self.payment_rows = [tuple(p) for p in payments]
        if data is not None:
            kinds, amounts = data.getlist("pay_type"), data.getlist("pay_amount")
            self.payment_rows = list(zip(kinds, amounts, strict=False))

    def clean(self):
        data = super().clean()
        start, end = data.get("start_date"), data.get("end_date")
        if start and end:
            if end < start:
                self.add_error("end_date", "The end date is before the start date.")
            elif start.year not in START_YEARS or end.year > start.year + MAX_YEARS:
                self.add_error("end_date", "Please check these dates.")
        payments = []
        amount_field = forms.FloatField(min_value=0, max_value=MAX_AMOUNT)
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


class OfficeForm(forms.ModelForm):
    class Meta:
        model = Office
        fields = ["name"]
        labels = {"name": "Office name"}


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

    def clean(self):
        data = super().clean()
        start, end = data.get("start"), data.get("end")
        if start and end:
            if end < start:
                self.add_error("end", "The last day is before the first day.")
            elif start.year not in START_YEARS or end.year > start.year + MAX_YEARS:
                self.add_error("end", "Please check these dates.")
        return data


class NewUserForm(forms.ModelForm):
    first_name = forms.CharField(label="Full name", max_length=150)

    class Meta:
        model = User
        fields = ["first_name", "username", "role"]
        help_texts = {"username": "Letters, numbers and . _ - only. Used to sign in."}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["role"].choices = User.OFFICE_ROLES
        self.fields["role"].initial = User.STAFF

    def clean_username(self):
        name = self.cleaned_data["username"].lower()
        if User.objects.filter(username__iexact=name).exists():
            raise ValidationError("This username is already taken.")
        return name
