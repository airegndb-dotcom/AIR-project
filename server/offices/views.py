import json
import re
import secrets
import uuid
from copy import copy
from datetime import date
from functools import wraps
from urllib.parse import urlencode

from axes.signals import user_locked_out
from axes.utils import reset
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import HASH_SESSION_KEY, logout
from django.contrib.auth.views import LoginView, LogoutView, PasswordChangeView
from django.contrib.sessions.models import Session
from django.core.exceptions import (
    PermissionDenied,
    RequestDataTooBig,
    TooManyFieldsSent,
)
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.dispatch import receiver
from django.http import Http404, HttpResponse, JsonResponse, QueryDict
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404, redirect, render
from django.templatetags.static import static
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.html import format_html
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_GET, require_POST

from . import amounts, heirs, inspection, rates, reader, report, sheetstore, worklist
from .forms import (
    CaseForm,
    LeaseInputsForm,
    LoginForm,
    NewPasswordForm,
    NewUserForm,
    OfficeForm,
    RateScheduleForm,
    WithdrawForm,
    changes,
    to_json,
    to_know,
)
from .lease import PAYMENT_TYPES, calculate, explain, inr, term
from .middleware import SIGNED_OUT
from .models import (
    DataMark,
    HistoryEntry,
    LeaseCase,
    Office,
    RateSchedule,
    User,
    record,
)

# ---- Who may open what ----


def allow(test):
    def decorate(view):
        @wraps(view)
        def checked(request, *args, **kwargs):
            if not test(request.user):
                raise PermissionDenied
            return view(request, *args, **kwargs)

        return checked

    return decorate


member = allow(lambda u: u.office_id is not None)
editor = allow(lambda u: u.office_id is not None and u.can_edit)
officer = allow(lambda u: u.office_id is not None and u.is_officer)
history_reader = allow(lambda u: u.is_admin or u.is_officer)
admin = allow(lambda u: u.is_admin)


def same_person(view):
    """Refuses a page that was opened by another login in the same browser.

    Signing in again in another tab lets an open sheet carry on saving. Without this
    check, its rows could then be saved for the wrong person, or the wrong office.
    A page that was open while a backup was restored is refused too, see DataMark.
    """

    @wraps(view)
    def checked(request, *args, **kwargs):
        if request.method != "POST":
            return view(request, *args, **kwargs)
        if request.headers.get("X-Sheet-User") != str(request.user.pk):
            return JsonResponse({"error": SIGNED_IN_AS_OTHER}, status=403)
        if request.headers.get("X-Sheet-Mark") != DataMark.current():
            return JsonResponse({"error": RESTORED}, status=412)
        return view(request, *args, **kwargs)

    return checked


SIGNED_IN_AS_OTHER = (
    "Someone else has signed in on this browser since this page was opened. "
    "Sign in again with the login that opened it."
)


RESTORED = "The data was restored from a backup. Open the sheet again."


def from_before_restore(request):
    """Whether this form was opened before a backup was restored. See DataMark."""
    if request.method != "POST" or "mark" not in request.POST:
        return False
    return request.POST["mark"] != DataMark.current()


def button_only(page):
    """For what only a button does. Opened by Back, Reload or by hand, it shows page()."""

    def decorate(view):
        @wraps(view)
        def checked(request, *args, **kwargs):
            if request.method in ("GET", "HEAD"):
                return page(request, *args, **kwargs)
            return require_POST(view)(request, *args, **kwargs)

        return checked

    return decorate


def same_data(back):
    """Refuses such a form and goes back to a list. For forms where nothing is typed."""

    def decorate(view):
        @wraps(view)
        def checked(request, *args, **kwargs):
            if from_before_restore(request):
                messages.error(
                    request,
                    "The data was restored from a backup since you opened the page. "
                    "Nothing was changed. Please check it again.",
                )
                return redirect(back)
            return view(request, *args, **kwargs)

        return checked

    return decorate


def cases_for(user):
    """The only way cases are read: always limited to the person's own office."""
    return LeaseCase.objects.filter(office_id=user.office_id)


def typed_text(sent, name):
    """What somebody typed in a search box or a reason, as the database can take it."""
    return sheetstore.storable(sent.get(name, "")).strip()


MAX_REASON = 500
REASON_TOO_LONG = (
    f"Nothing was changed. The reason is longer than {MAX_REASON} characters. Shorten it."
)


def page(request, items, size=25):
    return Paginator(items, size).get_page(request.GET.get("page"))


# Left out where the history shows only the work.
ROUTINE = ("Signed in", "Asked the assistant")


# ---- Signing in ----


class SignIn(LoginView):
    authentication_form = LoginForm
    redirect_authenticated_user = True

    def form_valid(self, form):
        response = super().form_valid(form)
        record(form.get_user(), "Signed in")
        return response


@receiver(user_locked_out)
def note_lock(request, username, **kwargs):
    # Set only by the try that locks, not by those after it.
    person = User.objects.filter(username=username).first()
    if person and request.axes_failures_since_start:
        record(person, "Sign-in locked", detail="Five wrong passwords")


class SignOut(LogoutView):
    http_method_names = ["get", "post"]

    def get(self, request):
        """Typed, or kept by the browser. Only the button signs out."""
        return redirect("home")


class ChangePassword(PasswordChangeView):
    form_class = NewPasswordForm
    success_url = reverse_lazy("home")

    def post(self, request, *args, **kwargs):
        # One at a time: a reset, or disabling the login, must not be undone by this.
        person = locked(User).get(pk=request.user.pk)
        if not still_signed_in(request.session, person):
            logout(request)
            messages.error(request, SIGNED_OUT)
            return redirect("login")
        request.user = person
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        form.user.must_change_password = False
        form.user.wrong_passwords = 0
        response = super().form_valid(form)
        record(self.request.user, "Changed own password")
        messages.success(self.request, "Your password has been changed.")
        return response

    def form_invalid(self, form):
        # Somebody at a computer that was left signed in must not be able to guess it.
        # Counted for the person, so a second window or browser gives no more tries.
        if "old_password" in form.errors:
            person = self.request.user
            tries = person.wrong_passwords + 1
            person.wrong_passwords = tries % 5
            person.save(update_fields=["wrong_passwords"])
            if tries >= 5:
                end_sessions([person])
                logout(self.request)
                messages.error(self.request, "Too many wrong passwords. Sign in again.")
                return redirect("login")
        return super().form_invalid(form)


def locked(model):
    """Reads a row to change it. Others who want to change it wait, and then see it new."""
    return model.objects.select_for_update(no_key=True)


def still_signed_in(session, person):
    """Whether nothing ended this session while the request waited for its turn."""
    return (
        person.is_active
        and session.get(HASH_SESSION_KEY) == person.get_session_auth_hash()
        and session.exists(session.session_key)
    )


def end_sessions(people):
    """Signs people out everywhere, so that an old window cannot come back to life."""
    ids = {str(person.pk) for person in people}
    for session in Session.objects.filter(expire_date__gt=timezone.now()):
        if session.get_decoded().get("_auth_user_id") in ids:
            session.delete()


def home(request):
    if request.user.is_admin:
        return redirect("admin_home")
    ready = worklist.sheet_path(request.user.office).is_file()
    return redirect("sheet" if ready else "case_list")


@member
def dashboard(request):
    """What is open in the office. Only officers see the history here, as elsewhere."""
    cases = cases_for(request.user)
    saved = sheetstore.visible(request.user).filter(
        area__in=sheetstore.LISTS, deleted=False
    )
    drafts, to_check = cases.filter(status="draft"), saved.filter(status="draft")
    recent = HistoryEntry.objects.none()
    if request.user.is_officer:
        recent = HistoryEntry.objects.filter(office_id=request.user.office_id)
        recent = recent.exclude(action__in=ROUTINE)  # often, and rarely of interest
    return render(
        request,
        "dashboard.html",
        {
            "cases": by_status(cases),
            "saved": by_status(saved),
            "drafts": drafts.order_by("-updated_at")[:6],
            "to_check": to_check.select_related("updated_by")[:6],
            "recent": recent.select_related("case")[:8],
        },
    )


def by_status(items):
    return items.aggregate(
        draft=Count("pk", filter=Q(status="draft")),
        approved=Count("pk", filter=Q(status="approved")),
    )


def with_status(request, items):
    """Applies the status filter of a list. Anything unknown shows everything."""
    status = request.GET.get("status", "")
    if status not in dict(LeaseCase.STATUSES):
        return items, ""
    return items.filter(status=status), status


# ---- Lease calculations ----


@member
def case_list(request):
    query = typed_text(request.GET, "q")
    cases = cases_for(request.user).select_related("created_by")
    if query:
        cases = cases.filter(
            Q(number__icontains=query)
            | Q(document_ref__icontains=query)
            | Q(lessor__icontains=query)
            | Q(lessee__icontains=query)
        )
    cases, status = with_status(request, cases)
    return render(
        request,
        "case_list.html",
        {"page": page(request, cases), "query": query, "status": status},
    )


def next_number(office):
    # Locking the office row stops two people getting the same number.
    Office.objects.select_for_update().get(pk=office.pk)
    prefix = f"L/{timezone.localdate().year}/"
    last = (
        LeaseCase.objects.filter(office=office, number__startswith=prefix)
        .order_by("-id")
        .first()
    )
    return f"{prefix}{int(last.number.rsplit('/', 1)[1]) + 1 if last else 1:04d}"


def stored(case):
    return {f: getattr(case, f) for f in CaseForm.Meta.fields} | (case.inputs or {})


def typed(case_form, inputs):
    return dict(case_form.cleaned_data) | to_json(inputs.cleaned_data)


def as_uuid(text):
    try:
        return uuid.UUID(text)
    except ValueError:
        return None


def other_tab(words, rate=None):
    """A link to this page as it is saved now, or to a rate draft. The typing here stays."""
    url = reverse("rate_detail", args=[rate]) if rate else "?"
    return format_html('<a href="{}" target="_blank">{}</a>', url, words)


@editor
def case_edit(request, pk=None):
    # After a restore, this number can belong to another calculation, or to none.
    restored = pk is not None and from_before_restore(request)
    if restored:
        pk = None
    if pk is None:
        case = LeaseCase(office=request.user.office, created_by=request.user)
        initial = {}
    else:
        case = get_object_or_404(cases_for(request.user).select_for_update(), pk=pk)
        if case.status == LeaseCase.APPROVED and request.method != "POST":
            how = "Reopen it" if request.user.is_officer else "Ask an officer to reopen it"
            text = f"This calculation is approved and locked. {how} first to change it."
            messages.error(request, text)
            return redirect("case_detail", pk=pk)
        initial = case.inputs

    old = stored(case)
    # The version the person started from, kept as posted if the form is shown again.
    version = request.POST.get("version", str(case.version))
    opened_by = request.POST.get("opened_by", str(request.user.pk))
    form_key = request.POST.get("form_key") or str(uuid.uuid4())
    replaces = ""
    if request.method == "POST":
        case_form = CaseForm(request.POST, instance=case)
        inputs = LeaseInputsForm(request.POST)
        valid = case_form.is_valid() & inputs.is_valid()
        if opened_by != str(request.user.pk):
            case_form.add_error(None, SIGNED_IN_AS_OTHER)
        elif restored:
            case_form.add_error(
                None,
                "The data was restored from a backup while you were editing, so nothing "
                "was saved. Copy what you typed. Then open the calculation again from the "
                "Lease register and enter it there.",
            )
        elif valid and pk and old == typed(case_form, inputs):
            messages.success(request, f"{case.number} saved.")  # sent twice, or no change
            return redirect("case_detail", pk=pk)
        elif case.status == LeaseCase.APPROVED:
            case_form.add_error(
                None,
                "This calculation was approved while you were editing, so it is locked and "
                "nothing was saved. Copy what you typed. Then ask an officer to reopen it, "
                "open it again and enter your changes.",
            )
        elif pk and version != str(case.version):
            text = (
                "{} changed this calculation while you were editing. What you typed is "
                "still below, but it is not saved. {} first. If you then press Save "
                "calculation here, what you typed replaces it."
            )
            who = last_writer(case)
            if who == f"{request.user.display_name} ({request.user.username})":
                who = "You, in another tab or window,"
            link = other_tab("See the saved version in another tab")
            case_form.add_error(None, format_html(text, who, link))
            if valid:
                differs = changes(old, typed(case_form, inputs))
                case_form.add_error(None, f"Saved → typed here: {differs}")
            version = replaces = str(case.version)  # the next save is a decision
        elif valid and not pk and (sent := sent_before(request, form_key)):
            if stored(sent) == typed(case_form, inputs):
                messages.success(request, f"{sent.number} saved.")
                return redirect("case_detail", pk=sent.pk)
            text = (
                "This page was saved already as {}. What you changed since is still below, "
                "but it is not saved. {}, or press Save calculation again to make a second "
                "calculation."
            )
            link = '<a href="{}" target="_blank">Edit {} in another tab</a>'
            link = format_html(link, reverse("case_edit", args=[sent.pk]), sent.number)
            case_form.add_error(None, format_html(text, sent.number, link))
            differs = changes(stored(sent), typed(case_form, inputs))
            case_form.add_error(None, f"Saved → typed here: {differs}")
            form_key = str(uuid.uuid4())
        elif valid:
            if not pk:
                number = next_number(case.office)
                case.form_key = as_uuid(form_key)
            replaced = pk and request.POST.get("replaces") == str(case.version)
            writer = last_writer(case) if replaced else ""
            case = case_form.save(commit=False)
            case.inputs = to_json(inputs.cleaned_data)
            case.result = calculate(inputs.cleaned_data)
            if pk:
                case.version += 1
            else:
                case.number = number
            case.save()
            detail = f"Payable {total(case)}"
            if pk:
                detail = changes(old, typed(case_form, inputs))
            if writer:
                detail = f"Replaced what was saved meanwhile ({writer}). {detail}"
            record(request.user, "Edited" if pk else "Created", case, detail)
            messages.success(request, f"{case.number} saved.")
            return redirect("case_detail", pk=case.pk)
    else:
        case_form = CaseForm(instance=case)
        inputs = LeaseInputsForm(initial=initial, payments=initial.get("payments", ()))
    return render(
        request,
        "case_form.html",
        {
            "case": case,
            "case_form": case_form,
            "inputs": inputs,
            "version": version,
            "replaces": replaces,
            "form_key": form_key,
            "opened_by": opened_by,
            "payment_types": PAYMENT_TYPES,
            # After a refusal the saved figures are not those of what is typed.
            "r": case.result if pk and request.method != "POST" else None,
            "how": explain(case.inputs, case.result) if pk else None,
            "to_know": to_know(case.inputs) if pk and request.method != "POST" else (),
        },
        status=400 if request.method == "POST" else 200,
    )


def sent_before(request, form_key):
    """The calculation that this new form made already: a second click, or Back."""
    next_number(request.user.office)  # holds back a second click until the first is saved
    key = as_uuid(form_key)
    return key and cases_for(request.user).filter(form_key=key).first()


def last_writer(case):
    """Who changed the calculation last. The history says it."""
    written = ("Created", "Edited", "Approved", "Reopened")
    entry = case.historyentry_set.filter(action__in=written).first()
    return entry.who if entry else "Someone else"


def total(case):
    return inr(case.result["total_payable"])


@editor
@require_POST
def preview(request):
    if not request.POST.get("start_date") or not request.POST.get("end_date"):
        return render(request, "_result.html")
    form = LeaseInputsForm(request.POST)
    context = {"form": form}
    if form.is_valid():
        context["r"] = calculate(form.cleaned_data)
        context["how"] = explain(form.cleaned_data, context["r"])
        context["to_know"] = to_know(form.cleaned_data)
    return render(request, "_result.html", context)


@member
def case_detail(request, pk, refused=""):
    """refused: a reason for reopening that was too long. It is shown again."""
    case = get_object_or_404(
        cases_for(request.user).select_related("created_by", "approved_by"), pk=pk
    )
    start, end = (
        date.fromisoformat(case.inputs[k]) for k in ("start_date", "end_date")
    )
    return render(
        request,
        "case_detail.html",
        {
            "case": case,
            "r": case.result,
            "how": explain(case.inputs, case.result),
            "to_know": to_know(case.inputs),
            "start": start,
            "end": end,
            "refused": refused,
        },
        status=400 if refused else 200,
    )


@officer
@button_only(lambda request, pk: redirect("case_detail", pk=pk))
@same_data("case_list")
def case_status(request, pk):
    case = get_object_or_404(cases_for(request.user).select_for_update(), pk=pk)
    if request.POST.get("version") != str(case.version):
        messages.error(request, "This calculation has changed. Please check it again.")
        return redirect("case_detail", pk=pk)
    if case.status == LeaseCase.DRAFT:
        case.status = LeaseCase.APPROVED
        case.approved_by, case.approved_at = request.user, timezone.now()
        action, detail = "Approved", f"Payable {total(case)}"
    else:
        detail = typed_text(request.POST, "reason")
        if len(detail) > MAX_REASON:
            messages.error(request, REASON_TOO_LONG)
            return case_detail(request, pk, refused=detail)
        if not detail:
            messages.error(request, "Give a reason for reopening.")
            return redirect("case_detail", pk=pk)
        case.status = LeaseCase.DRAFT
        case.approved_by = case.approved_at = None
        action = "Reopened"
    case.version += 1
    case.save()
    record(request.user, action, case, detail)
    messages.success(request, f"{case.number}: {action.lower()}.")
    return redirect("case_detail", pk=pk)


@member
@require_GET
def case_report(request, pk):
    case = get_object_or_404(
        cases_for(request.user).select_related("office", "created_by", "approved_by"),
        pk=pk,
    )
    record(request.user, "Downloaded Word report", case, case.get_status_display())
    response = HttpResponse(
        report.build(case),
        content_type="application/vnd.openxmlformats-officedocument"
        ".wordprocessingml.document",
    )
    name = "Lease_" + case.number.replace("/", "_") + ".docx"
    response["Content-Disposition"] = f'attachment; filename="{name}"'
    return response


@history_reader
def history(request):
    """An officer sees the office, an administrator the entries that have no office."""
    entries = HistoryEntry.objects.filter(office_id=request.user.office_id)
    actions = entries.order_by("action").values_list("action", flat=True).distinct()
    query = typed_text(request.GET, "q")
    if query:
        entries = entries.filter(
            Q(who__icontains=query)
            | Q(action__icontains=query)
            | Q(detail__icontains=query)
            | Q(case__number__icontains=query)
        )
    action = typed_text(request.GET, "action")
    if action == "work":
        entries = entries.exclude(action__in=ROUTINE)
    elif action:
        entries = entries.filter(action=action)
    first, last = day_of(request, "from"), day_of(request, "to")
    if first:
        entries = entries.filter(at__date__gte=first)
    if last:
        entries = entries.filter(at__date__lte=last)
    return render(
        request,
        "history.html",
        {
            "page": page(request, entries.select_related("case"), 50),
            "query": query,
            "actions": actions,
            "action": action,
            "from": first,
            "to": last,
        },
    )


def day_of(request, name):
    """A day from the address, as text. Anything else counts as no day."""
    try:
        return date.fromisoformat(request.GET.get(name, "")).isoformat()
    except ValueError:
        return ""


# ---- The full sheet ----

# The sheet is one file with its scripts inside it. Nothing may be loaded or contacted
# from elsewhere, except Google Translate after somebody has agreed to it on the page.
SHEET_CSP = (
    "default-src 'none'; script-src 'self' 'unsafe-inline'{script}; "
    "style-src 'self' 'unsafe-inline'{style}; font-src 'self' data:; "
    "img-src data: blob:{img}; connect-src 'self'{connect}; frame-src 'self'; "
    "frame-ancestors 'self'; form-action 'none'; base-uri 'none'; object-src 'none'"
)
_API = " https://translate.googleapis.com https://translate-pa.googleapis.com"
TRANSLATE = {
    "script": " https://translate.google.com" + _API,
    "style": " https://www.gstatic.com https://translate.googleapis.com",
    "img": " https://www.gstatic.com https://www.google.com "
    "https://translate.google.com https://translate.googleapis.com",
    "connect": _API,
}


@member
def sheet(request):
    wanted = wanted_item(request)
    ready = worklist.sheet_path(request.user.office).is_file()
    return render(
        request, "sheet.html", {"ready": ready, "open": wanted.pk if wanted else ""}
    )


def wanted_item(request):
    """The saved item that the Records page asked the sheet to open."""
    pk = request.GET.get("open", "")
    if not pk:
        return None
    if not pk.isascii() or not pk.isdigit() or len(pk) > 18:
        raise Http404
    items = sheetstore.visible(request.user).filter(
        area__in=sheetstore.LISTS, deleted=False
    )
    return get_object_or_404(items, pk=pk)


@member
@require_GET
@xframe_options_sameorigin
def sheet_file(request):
    try:
        file = worklist.sheet_path(request.user.office).open("rb")
    except FileNotFoundError:
        raise Http404 from None
    # The file stays as it is; the saved rows and our script are added on the way out.
    with file:
        page = file.read()
    # An older sheet loads Google's program without asking, so it gets no translation.
    translate = settings.SHEET_TRANSLATE and b'id="gtAsk"' in page
    page, problem = worklist.fill(page, request.user)
    store = format_html(
        '<link rel="stylesheet" id="srvLook" href="{}"><script src="{}" defer></script>'
        '<script src="{}" data-url="{}" data-check="{}" data-token="{}"></script>',
        static("sheet-look.css"),
        static("sheet-look.js"),
        static("sheet-store.js"),
        reverse("sheet_store"),
        "/health/",
        get_token(request),
    )
    if not translate:
        store += "<style>#trBtn{display:none}</style>"
    page = sheetstore.fill(page, request.user, store, wanted_item(request))
    if request.user.can_edit:
        start, end, rest = page.rpartition(b"</body>")
        script = format_html(
            '<script src="{}" data-url="{}" data-save="{}" data-token="{}" '
            'data-user="{}" data-mark="{}" data-problem="{}"></script>',
            static("doc-reader.js"),
            reverse("sheet_read"),
            "" if problem else reverse("work_list_save"),
            get_token(request),
            request.user.pk,
            DataMark.current(),
            problem,
        )
        page = start + script.encode() + end + rest
    response = HttpResponse(page)
    allowed = TRANSLATE if translate else dict.fromkeys(TRANSLATE, "")
    response["Content-Security-Policy"] = SHEET_CSP.format_map(allowed)
    return response


def body_of(request):
    """Django refuses a very large request with a page, which the sheet cannot read."""
    try:
        return request.body
    except RequestDataTooBig:
        raise ValueError(sheetstore.TOO_LARGE) from None


@same_person
@editor
@require_POST
def work_list_save(request):
    """Saves or deletes one row of the work list."""
    try:
        item = worklist.parse(body_of(request))
    except ValueError as error:
        return JsonResponse({"error": str(error)}, status=400)
    answer, status = worklist.save(request.user, *item)
    return JsonResponse(answer, status=status)


@same_person
@editor
@require_POST
def sheet_store(request):
    """Saves or deletes one item of the other tabs."""
    try:
        answer, status = sheetstore.save(
            request.user, **sheetstore.parse(body_of(request))
        )
    except ValueError as error:
        return JsonResponse({"error": str(error)}, status=400)
    except sheetstore.Locked as error:
        return JsonResponse({"error": str(error), "locked": True}, status=423)
    return JsonResponse(answer, status=status)


@member
def records(request, refused=None):
    """Everything the office has saved in the sheet, except the work list."""
    query = typed_text(request.GET, "q")
    kind = request.GET.get("kind", "")
    items = sheetstore.visible(request.user).filter(
        area__in=sheetstore.LISTS, deleted=False
    )
    kinds = {
        sheetstore.INSPECTION: "Building inspection",
        **sheetstore.TABS,
        sheetstore.ENTRY: "Saved entry",
        sheetstore.TOKEN: "Token",
    }
    if kind in sheetstore.TABS:
        items = items.filter(area=sheetstore.RECORD, data__tab=kind)
    elif kind in kinds:
        items = items.filter(area=kind)
    if query:
        items = items.filter(title__icontains=query)
    items, status = with_status(request, items)
    shown = page(request, items.select_related("updated_by", "approved_by"))
    schedules, withdrawn = rates.published(), rates.withdrawn()
    for item in shown:
        if item.area == sheetstore.INSPECTION:
            item.figures = figures_note(item.data, schedules, withdrawn)
        elif item.area == sheetstore.RECORD:
            notes = [unread_note(item.data)]
            if item.data["tab"] == "lease":
                notes.append(lease_note(item.data))
            item.figures = " ".join(note for note in notes if note)
    return render(
        request,
        "records.html",
        {
            "page": shown,
            "query": query,
            "kind": kind,
            "kinds": kinds.items(),
            "status": status,
            "refused": refused,
        },
        status=400 if refused else 200,
    )


DIFFER = "Figures differ from the rules: {}. Open it, correct it and save it again."
# An entry that is opened keeps its rates until the button for the other ones is pressed.
OLD_RATES = (
    "This is right only if the old rates are meant. If not, open it, press “Use the rates "
    "for …” and save it again."
)


def figures_note(data, schedules, withdrawn=()):
    """The browser worked out the figures, so they are worked out again here."""
    try:
        wrong = inspection.check(data, schedules)["differs"]
        # An inspection names the rates it was saved with, but that alone proves nothing.
        named = rates.named(data, withdrawn)
        if named:
            wrong_then = inspection.check(data, [named])["differs"]
            if wrong_then:
                return DIFFER.format(", ".join(wrong_then))
            now = "different with" if wrong else "the same with"
            changed = ": " + ", ".join(wrong) if wrong else ""
            return (
                f"Made with withdrawn building rates ({rates.period(named)}). The "
                f"figures are {now} the rates for its date now{changed}. {OLD_RATES}"
            )
        if wrong:
            for other in schedules:
                if not inspection.check(data, [other])["differs"]:
                    return (
                        f"Saved with the building rates for {rates.period(other)}, but "
                        f"other rates now cover its date: {', '.join(wrong)}. "
                        + OLD_RATES
                    )
    except ValueError:
        return "Figures could not be checked. Open the inspection and save it again."
    return DIFFER.format(", ".join(wrong)) if wrong else "ok"


def known_filter(request):
    """The filter of the Records page that was in use, without anything unknown."""
    try:
        sent = QueryDict(request.POST.get("filter", "")[:1000])
    except (ValueError, TooManyFieldsSent):
        sent = QueryDict()
    return {k: sent[k] for k in ("q", "kind", "status", "page") if sent.get(k)}


def back_to_records(request):
    """The Records page with the filter that was in use."""
    kept = known_filter(request)
    return redirect(reverse("records") + ("?" + urlencode(kept) if kept else ""))


NOT_FOLLOWED = "The figures do not follow the dates."


def unread_note(data):
    """Figures that the sheet could not read. It keeps them as "?" and the typed text."""
    try:
        d = json.loads(data["text"])["d"]
    except (KeyError, TypeError, ValueError, RecursionError):
        return ""  # nothing in it can be opened, so no single figure is at fault
    found = []

    def look(value, number=False):
        if isinstance(value, dict):
            for name, inner in value.items():
                # Boxes of the lease and of the heirs, a later generation, target, daily feed.
                box = name.startswith("in") or name in (*heirs.TYPED_NUMBERS, "heirPropVal")
                box = box or name in ("typed", "v1", "v2", "v3", "values")
                look(inner, number or box)
        elif isinstance(value, list):
            for inner in value:
                look(inner, number)
        elif number and isinstance(value, str) and value.startswith("?"):
            found.append(f"“{value[1:41]}”")

    look(d)
    if not found:
        return ""
    more = f" and {len(found) - 3} more" if len(found) > 3 else ""
    return (
        f"Not complete: {', '.join(found[:3])}{more} cannot be read as a number. "
        "Open it, correct it and save it again."
    )


def lease_note(data):
    """What to check in a lease saved from the sheet: its dates and example figures."""
    fields = json.loads(data["text"])["d"].get("f")
    fields = fields if isinstance(fields, dict) else {}
    left = ", ".join(lease_examples(fields))
    found, todo = [], []
    if dates := dates_note(fields):
        found.append(dates)
        todo.append("correct the dates")
    if left:
        found.append(f"Still example figures: {left}.")
        todo.append("enter the real figures")
    if todo:
        found.append(f"Open it, {', '.join(todo)} and save it again.")
    return " ".join(found)


def lease_examples(fields):
    """leaseExamples() of the sheet, with the starting values in its ORIGINAL."""
    by_extent = fields.get("inMaintMode") == "extent"
    left = []
    for name, value, label, used in (
        ("inLeaseExtent", 8, "Lease Extent", by_extent),
        ("inMonthlyRent", 197966, "Monthly Rent", True),
        ("inMaintRate", 1555, "Maintenance Rate", by_extent),
    ):
        try:
            if used and float(fields.get(name) or 0) == value:
                left.append(label)
        except (TypeError, ValueError):
            pass  # not a number, so not the example
    return left


def dates_note(fields):
    """Without two dates in the right order, the sheet goes on with an earlier term."""
    start, end = (str(fields.get(n) or "") for n in ("inStartDate", "inEndDate"))
    if not start and not end:
        return "The start and end dates are not entered. " + NOT_FOLLOWED
    if not start or not end:
        missing = "end" if start else "start"
        return f"The {missing} date is missing, so the figures do not follow the dates."
    # The limits of the sheet: yearFits() and MAX_TERM. A year can have five digits.
    for name, day in (("start", start), ("end", end)):
        if not "1900" <= day[:-6] <= "9999" or len(day) > 10:
            return f"The year of the {name} date cannot be right. " + NOT_FOLLOWED
    if end < start:
        return "The end date is before the start date, so the figures are wrong."
    try:
        # The calendar repeats every 400 years, and Python has no day after 9999.
        days = [date.fromisoformat(day) for day in (start, end)]
        years = term(*(day.replace(year=day.year - 400) for day in days))[0]
    except ValueError:
        return "The dates cannot be used. " + NOT_FOLLOWED
    if years > 999:
        return "The dates give a term of more than 999 years. " + NOT_FOLLOWED
    return ""


def one_date_style(chart):
    """The sheet's Word report writes 31/01/2026 here. The pages write 31-01-2026."""

    def dashes(text):
        return re.sub(r"\b(\d\d)/(\d\d)/(\d{4,6})\b", r"\1-\2-\3", text)

    if chart is None:
        return None
    points = [dashes(point) for point in chart["points"]]
    return chart | {"died": dashes(chart["died"]), "points": points}


@member
@require_GET
def record_heirs(request, pk):
    """The shares of a saved heir chart, worked out here and not in the browser."""
    items = sheetstore.visible(request.user).filter(
        area=sheetstore.RECORD, deleted=False, data__tab="heir"
    )
    item = get_object_or_404(items.select_related("updated_by", "approved_by"), pk=pk)
    try:
        unread = unread_note(item.data)
        chart = None if unread else heirs.work_out(item.data)
    except ValueError:
        chart = None
    context = {"item": item, "chart": one_date_style(chart), "unread": unread}
    return render(request, "record_heirs.html", context)


@officer
@button_only(lambda request, pk: redirect("records"))
@same_data("records")
def record_status(request, pk):
    items = sheetstore.visible(request.user).filter(
        area__in=sheetstore.LISTS, deleted=False
    )
    item = get_object_or_404(items.select_for_update(), pk=pk)
    name = f"{item.kind}: {item.title}"
    if request.POST.get("version") != str(item.version):
        messages.error(request, f"{name} has changed. Please check it again.")
        return back_to_records(request)
    if item.status == item.DRAFT:
        item.status = item.APPROVED
        item.approved_by, item.approved_at = request.user, timezone.now()
        action, detail = "Approved", name
    else:
        reason = typed_text(request.POST, "reason")
        if len(reason) > MAX_REASON:
            messages.error(request, REASON_TOO_LONG)
            request.GET = QueryDict(urlencode(known_filter(request)))
            return records(request, refused={"pk": pk, "reason": reason})
        if not reason:
            messages.error(request, "Give a reason for reopening.")
            return back_to_records(request)
        item.status, item.logged_at = item.DRAFT, None
        item.approved_by = item.approved_at = None
        action, detail = "Reopened", f"{name}. {reason}"
    item.version += 1
    # "Last changed" stays with the person who changed the content.
    item.save(
        update_fields=["status", "approved_by", "approved_at", "version", "logged_at"]
    )
    record(request.user, action, detail=detail)
    messages.success(request, f"{name}: {action.lower()}.")
    return back_to_records(request)


# Reading a scan is slow, so it must not hold a database transaction open.
@transaction.non_atomic_requests
@same_person
@editor
@require_POST
def sheet_read(request):
    """Reads one document and returns what it found. The file is not kept."""
    file = request.FILES.get("file")
    try:
        if not file:
            raise reader.ReadError("Choose a file first.")
        if file.size > reader.MAX_BYTES:
            raise reader.ReadError(reader.TOO_BIG)
        who = request.user.office_id, request.user.pk
        text, notes, fields = reader.read(file.name, file.read(), who)
    except reader.Busy as error:
        # Not 503: every waiting file would be in the log as an error.
        return JsonResponse({"error": str(error)}, status=429)
    except reader.ReadError as error:
        return JsonResponse({"error": str(error)}, status=400)
    return JsonResponse({"fields": fields, "notes": notes, "text": text[:50000]})


# ---- Admin portal: offices and logins ----


def new_password():
    # No look-alike characters, because these are read out or copied by hand.
    letters = "abcdefghjkmnpqrstuvwxyzACDEFGHJKLMNPQRTUVWXYZ2346789"
    return "-".join("".join(secrets.choice(letters) for _ in range(4)) for _ in range(4))


@admin
def admin_home(request):
    form = OfficeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        office = form.save()
        record(request.user, "Office created", office=office)
        messages.success(request, f"{office.name} created. Now add its logins.")
        return redirect("admin_office", pk=office.pk)
    offices = Office.objects.annotate(
        logins=Count("user", filter=Q(user__is_active=True))
    ).order_by("name")
    return render(request, "admin_home.html", {"offices": offices, "form": form})


@admin
def admin_office(request, pk):
    office = get_object_or_404(Office, pk=pk)
    form = NewUserForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save(commit=False)
        user.office = office
        password = new_password()
        user.set_password(password)
        user.save()
        detail = f"{user.username}, {user.role}"
        record(request.user, "Login created", detail=detail, office=office)
        return render(request, "admin_login.html", {"person": user, "password": password})
    users = office.user_set.order_by("-is_active", "username")
    return render(
        request,
        "admin_office.html",
        {
            "office": office,
            "users": users,
            "form": form,
            "assistant": settings.ASSISTANT.ready,
            "agreed": AGREED,
        },
    )


@admin
@button_only(lambda request, pk: redirect("admin_office", pk=pk))
def admin_office_status(request, pk):
    office = get_object_or_404(locked(Office), pk=pk)
    office.active = request.POST.get("active") == "1"
    office.save()
    if not office.active:
        end_sessions(office.user_set.all())
    word = "opened" if office.active else "closed"
    record(request.user, f"Office {word}", office=office)
    messages.success(request, f"{office.name} is now {'open' if office.active else 'closed'}.")
    return redirect("admin_office", pk=pk)


def password_was_shown(request, pk):
    person = get_object_or_404(User, pk=pk, office__isnull=False)
    text = "The password is shown only once. Reset it again if it was lost."
    messages.info(request, text)
    return redirect("admin_office", pk=person.office_id)


AGREED = (
    "The office has agreed in writing that what its people ask the assistant, and what is "
    "read to answer them, goes to the AI service outside the office."
)


@admin
@button_only(lambda request, pk: redirect("admin_office", pk=pk))
def admin_office_assistant(request, pk):
    """Switching off always works. Switching on needs the agreement of the office."""
    office = get_object_or_404(locked(Office), pk=pk)
    on = request.POST.get("on") == "1"
    if on and not settings.ASSISTANT.ready:
        raise Http404
    if on and request.POST.get("agreed") != "1":
        text = "Ask the office to agree in writing first. Then tick the box."
        messages.error(request, text)
        return redirect("admin_office", pk=pk)
    if office.chat_on != on:
        office.chat_on = on
        office.save(update_fields=["chat_on"])
        word = "on" if on else "off"
        detail = f"Confirmed: {AGREED}" if on else ""
        record(request.user, f"Assistant switched {word}", detail=detail, office=office)
        messages.success(request, f"The assistant is now {word} for {office.name}.")
    return redirect("admin_office", pk=pk)


@admin
@button_only(password_was_shown)
def admin_user(request, pk):
    # Administrators have no office, so they can never be changed from here.
    person = get_object_or_404(locked(User), pk=pk, office__isnull=False)
    action = request.POST.get("action")
    if action == "password":
        password = new_password()
        person.set_password(password)
        person.must_change_password = True
        person.wrong_passwords = 0
        person.save()
        reset(username=person.username)  # also ends a lock from wrong attempts
        record(
            request.user, "Password reset", detail=person.username, office=person.office
        )
        return render(
            request, "admin_login.html", {"person": person, "password": password}
        )
    if action in ("disable", "enable"):
        person.is_active = action == "enable"
        person.save()
        end_sessions([person])
        done = f"Login {action}d"
        record(request.user, done, detail=person.username, office=person.office)
        messages.success(request, f"{person.username}: {done.lower()}.")
    return redirect("admin_office", pk=person.office_id)


# ---- Admin portal: building rates ----


@admin
def rate_list(request):
    files = settings.SHEET_FILE.parent.glob("*.html")
    old_sheet = not all(sheetstore.uses_rates(f.read_bytes()) for f in files)
    return render(
        request,
        "rate_list.html",
        {
            "schedules": sorted(
                rates.published() + rates.withdrawn() + rates.discarded(),
                key=lambda s: s.start,
                reverse=True,
            ),
            "draft": rates.draft(),
            "old_sheet": old_sheet,
        },
    )


def by(person, user):
    """Who did it, for a message to user."""
    if person == user:
        return "You, in another tab or window,"
    return person.display_name if person else "Someone else"


@admin
@button_only(lambda request: redirect("rate_list"))
def rate_new(request):
    """Starts a draft with the rates of the latest schedule, or a copy to correct."""
    source, copied = None, request.POST.get("copy", "")
    if copied:
        if not copied.isascii() or not copied.isdigit() or len(copied) > 18:
            raise Http404
        closed = Q(published_at__isnull=False) | Q(withdrawn_at__isnull=False)
        source = get_object_or_404(RateSchedule.objects.filter(closed), pk=copied)
    try:
        with transaction.atomic():
            draft = rates.new_draft(request.user, source)
    except IntegrityError:
        # The database allows one draft, also when two people press at the same moment.
        draft = rates.draft()
        if not draft:
            return redirect("rate_list")
        who = "You have" if draft.created_by == request.user else f"{draft.created_by.display_name} has"
        messages.info(
            request,
            f"{who} started a draft already. There can be one at a time. This is it.",
        )
    return redirect("rate_detail", pk=draft.pk)


@admin
@button_only(lambda request, pk: redirect("rate_detail", pk=pk))
@same_data("rate_list")
def rate_discard(request, pk):
    draft = get_object_or_404(RateSchedule.objects.select_for_update(), pk=pk)
    if draft.withdrawn_at and not draft.published_at:
        text = "This draft was discarded already. To make another one, press New rates."
        messages.error(request, text)
    elif draft.published_at:
        text = "These rates are published, so they were not discarded. Withdraw them instead."
        messages.error(request, text)
    elif request.POST.get("version") != str(draft.version):
        who = by(draft.changed_by, request.user)
        messages.error(request, f"{who} changed this draft. Please check it again.")
        return redirect("rate_detail", pk=pk)
    else:
        draft.discard(request.user)
        messages.success(request, "The draft was discarded. It stays in the list below.")
    return redirect("rate_list")


@admin
def rate_detail(request, pk=None):
    """Shows a schedule. A draft can be changed here."""
    if pk is None:
        return render(
            request,
            "rate_detail.html",
            {"s": inspection.BUILT_IN, "types": rates.table(inspection.BUILT_IN.rates)},
        )
    # After a restore, this number can belong to other rates, or to none.
    restored = from_before_restore(request)
    closed = restored
    if not restored:
        items = RateSchedule.objects.select_for_update(of=("self",))
        s = get_object_or_404(items, pk=pk)
        closed = s.published_at or s.withdrawn_at
    if closed and request.method != "POST":
        before = rates.previous(s)
        types = rates.table(s.rates, before.rates)
        return render(
            request,
            "rate_detail.html",
            {"s": s, "before": before, "types": types, "draft": rates.draft()},
        )
    lost = ""
    if closed:
        # Someone was still typing. That is shown again, and can become a new draft.
        if restored:
            lost = "The data was restored from a backup while you were typing."
        elif s.published_at:
            lost = "This draft was published already."
        else:
            lost = f"{by(s.withdrawn_by, request.user)} discarded this draft."
        s = rates.unsaved_draft(request.user)
    version = request.POST.get("version", str(s.version))
    typed, wrong = s.rates, set()
    # The form writes into its own copy, so the draft here stays as it was saved.
    form = RateScheduleForm(request.POST or None, instance=copy(s))
    if request.method == "POST":
        next_page = "rate_publish" if "publish" in request.POST else "rate_detail"
        valid = form.is_valid()
        typed, wrong = rates.read(request.POST)
        clash = rates.overlapping(form.instance) if valid else None
        draft = rates.draft() if lost else None
        if draft:
            starter = by(draft.created_by, request.user).removesuffix(",").replace("You", "you")
            form.add_error(
                None,
                format_html(
                    "{} Nothing was saved. There is another draft now, started by {}. What "
                    "you typed is still below. Publish or discard that draft first, then "
                    "press Save draft here. {}",
                    lost,
                    starter,
                    other_tab("Open that draft in another tab", draft.pk),
                ),
            )
        elif lost and "again" not in request.POST:
            form.add_error(
                None,
                f"{lost} Nothing was saved. What you typed is still below. To keep it as "
                "a new draft, press Save draft.",
            )
        elif not lost and version != str(s.version):
            now = (s.start, s.end, s.reference, s.rates)
            if valid and (*form.cleaned_data.values(), typed) == now:
                messages.success(request, "Draft saved. It is not used until published.")
                return redirect(next_page, pk=pk)  # sent twice
            form.add_error(
                None,
                format_html(
                    "{} saved this draft while you were editing. What you typed is still "
                    "below, but it is not saved. {} first. If you then press Save draft "
                    "here, what you typed replaces it.",
                    by(s.changed_by, request.user),
                    other_tab("See the saved version in another tab"),
                ),
            )
            version = str(s.version)  # so the next save is a decision, not an accident
        elif clash:
            form.add_error("start", rates.clash_words(clash))
        elif wrong:
            form.add_error(
                None,
                f"Nothing was saved. {len(wrong)} of the rates below must be a whole "
                "number of rupees, 1 or more, like 2130 or 2,130.",
            )
        elif valid:
            s = form.save(commit=False)
            s.rates = typed
            s.version += 1
            s.changed_by = request.user
            s.save()
            messages.success(request, "Draft saved. It is not used until published.")
            return redirect(next_page, pk=s.pk)
    before = rates.previous(s)
    return render(
        request,
        "rate_form.html",
        {
            "s": s,
            "form": form,
            "lost": lost,
            "number": amounts.PATTERN,
            "version": version,
            "before": before,
            "types": rates.table(typed, before.rates, wrong),
        },
        status=400 if request.method == "POST" else 200,
    )


@admin
@same_data("rate_list")
def rate_publish(request, pk):
    """Shows what will change, and publishes the draft after a confirmation."""
    # Locked, so nobody can change, discard or publish it at the same moment.
    s = get_object_or_404(RateSchedule.objects.select_for_update(of=("self",)), pk=pk)
    if s.published_at or s.withdrawn_at:
        done = "published" if s.published_at else "discarded"
        text = f"These rates are {done} already. To change them, start new rates."
        messages.error(request, text)
        return redirect("rate_detail", pk=pk)
    problem = rates.problem(s)
    if problem:
        messages.error(request, problem)
        return redirect("rate_detail", pk=pk)
    before = rates.previous(s)
    types = rates.table(s.rates, before.rates)
    changed = sum(cell["change"] != 0 for cell in rates.cells(types))
    if request.method == "POST":
        if request.POST.get("version") != str(s.version):
            messages.error(request, "These rates have changed. Please check them again.")
            return redirect("rate_publish", pk=pk)
        if request.POST.get("checked") != "1":
            messages.error(request, "Tick the box to confirm that you checked the rates.")
            return redirect("rate_publish", pk=pk)
        s.published_by, s.published_at = request.user, timezone.now()
        s.save()
        detail = f"{rates.period(s)}. {s.reference}. {changed} of {rates.COUNT} changed"
        record_everywhere(request.user, "Building rates published", detail)
        messages.success(
            request,
            f"The rates for {rates.period(s)} are published. A sheet that is open now "
            "uses them after it is opened again.",
        )
        return redirect("rate_list")
    return render(
        request,
        "rate_publish.html",
        {
            "s": s,
            "before": before,
            "types": types,
            "changed": changed,
            "count": rates.COUNT,
            "warnings": rates.warnings(s, types),
        },
    )


def record_everywhere(user, action, detail):
    """The history belongs to an office, and building rates are used by every office."""
    for office in Office.objects.order_by("pk"):
        record(user, action, detail=detail, office=office)


@admin
@same_data("rate_list")
def rate_withdraw(request, pk):
    """Takes published rates out of use, after a reason and a confirmation."""
    s = get_object_or_404(RateSchedule.objects.select_for_update(of=("self",)), pk=pk)
    if not s.published_at or s.withdrawn_at:
        text = "These rates are not in use, so there is nothing to withdraw."
        messages.error(request, text)
        return redirect("rate_detail", pk=pk)
    form = WithdrawForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        reason = form.cleaned_data["reason"]
        s.withdraw(request.user, reason)
        detail = f"{rates.period(s)}. {s.reference}. Reason: {reason}"
        record_everywhere(request.user, "Building rates withdrawn", detail)
        messages.success(
            request,
            f"The rates for {rates.period(s)} are withdrawn. A sheet that is open now "
            "uses them until it is opened again.",
        )
        return redirect("rate_detail", pk=pk)
    return render(
        request,
        "rate_withdraw.html",
        {"s": s, "instead": rates.without(s), "form": form},
        status=400 if request.method == "POST" else 200,
    )
