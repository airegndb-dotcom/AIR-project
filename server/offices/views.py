import secrets
from datetime import date
from functools import wraps
from urllib.parse import urlencode

from axes.utils import reset
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.views import LoginView, PasswordChangeView
from django.core.exceptions import PermissionDenied, TooManyFieldsSent
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.http import Http404, HttpResponse, JsonResponse, QueryDict
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404, redirect, render
from django.templatetags.static import static
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.html import format_html
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_GET, require_POST

from . import inspection, reader, report, sheetstore, worklist
from .forms import (
    CaseForm,
    LeaseInputsForm,
    LoginForm,
    NewPasswordForm,
    NewUserForm,
    OfficeForm,
    to_json,
)
from .lease import PAYMENT_TYPES, calculate, inr
from .models import HistoryEntry, LeaseCase, Office, User, record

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
admin = allow(lambda u: u.is_admin)


def same_person(view):
    """Refuses a page that was opened by another login in the same browser.

    Signing in again in another tab lets an open sheet carry on saving. Without this
    check, its rows could then be saved for the wrong person, or the wrong office.
    """

    @wraps(view)
    def checked(request, *args, **kwargs):
        if request.headers.get("X-Sheet-User", str(request.user.pk)) != str(
            request.user.pk
        ):
            return JsonResponse({"error": SIGNED_IN_AS_OTHER}, status=403)
        return view(request, *args, **kwargs)

    return checked


SIGNED_IN_AS_OTHER = (
    "Someone else has signed in on this browser since this page was opened. "
    "Sign in again with the login that opened it."
)


def cases_for(user):
    """The only way cases are read: always limited to the person's own office."""
    return LeaseCase.objects.filter(office_id=user.office_id)


def page(request, items, size=25):
    return Paginator(items, size).get_page(request.GET.get("page"))


# ---- Signing in ----


class SignIn(LoginView):
    authentication_form = LoginForm
    redirect_authenticated_user = True

    def form_valid(self, form):
        response = super().form_valid(form)
        if form.get_user().office:
            record(form.get_user(), "Signed in")
        return response


class ChangePassword(PasswordChangeView):
    form_class = NewPasswordForm
    success_url = reverse_lazy("home")

    def form_valid(self, form):
        form.user.must_change_password = False
        response = super().form_valid(form)
        if self.request.user.office:
            record(self.request.user, "Changed own password")
        messages.success(self.request, "Your password has been changed.")
        return response


def home(request):
    if request.user.is_admin:
        return redirect("admin_home")
    return redirect("sheet" if settings.SHEET_FILE.is_file() else "case_list")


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
        recent = recent.exclude(action="Signed in")  # often, and rarely of interest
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
    query = request.GET.get("q", "").strip()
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


def changes(before, after):
    return "; ".join(
        f"{key}: {before.get(key)} → {value}"
        for key, value in after.items()
        if before.get(key) != value
    )


@editor
def case_edit(request, pk=None):
    if pk is None:
        case = LeaseCase(office=request.user.office, created_by=request.user)
        initial = {}
    else:
        case = get_object_or_404(cases_for(request.user).select_for_update(), pk=pk)
        if case.status == LeaseCase.APPROVED:
            messages.error(request, "This calculation is approved and locked.")
            return redirect("case_detail", pk=pk)
        initial = dict(case.inputs)

    old = {f: getattr(case, f) for f in CaseForm.Meta.fields} | initial
    # The version the person started from, kept as posted if the form is shown again.
    version = request.POST.get("version", str(case.version))
    opened_by = request.POST.get("opened_by", str(request.user.pk))
    if request.method == "POST":
        case_form = CaseForm(request.POST, instance=case)
        inputs = LeaseInputsForm(request.POST)
        valid = case_form.is_valid() & inputs.is_valid()
        if opened_by != str(request.user.pk):
            case_form.add_error(None, SIGNED_IN_AS_OTHER)
        elif pk and version != str(case.version):
            case_form.add_error(
                None,
                "Someone else changed this calculation while you were editing. Nothing "
                "was saved. Open it again to see their changes.",
            )
        elif valid:
            case = case_form.save(commit=False)
            case.inputs = to_json(inputs.cleaned_data)
            case.result = calculate(inputs.cleaned_data)
            if pk:
                case.version += 1
            else:
                case.number = next_number(case.office)
            case.save()
            new = {f: getattr(case, f) for f in CaseForm.Meta.fields} | case.inputs
            record(
                request.user,
                "Edited" if pk else "Created",
                case,
                changes(old, new) if pk else f"Payable {total(case)}",
            )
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
            "opened_by": opened_by,
            "payment_types": PAYMENT_TYPES,
            "r": case.result if pk else None,
        },
        status=400 if request.method == "POST" else 200,
    )


def total(case):
    return inr(case.result["total_payable"])


@editor
@require_POST
def preview(request):
    form = LeaseInputsForm(request.POST)
    result = calculate(form.cleaned_data) if form.is_valid() else None
    return render(request, "_result.html", {"r": result, "form": form})


@member
def case_detail(request, pk):
    case = get_object_or_404(
        cases_for(request.user).select_related("created_by", "approved_by"), pk=pk
    )
    start, end = (
        date.fromisoformat(case.inputs[k]) for k in ("start_date", "end_date")
    )
    return render(
        request,
        "case_detail.html",
        {"case": case, "r": case.result, "start": start, "end": end},
    )


@officer
@require_POST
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
        detail = request.POST.get("reason", "").strip()[:500]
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


@officer
def history(request):
    entries = HistoryEntry.objects.filter(office_id=request.user.office_id)
    query = request.GET.get("q", "").replace("\0", "").strip()
    if query:
        entries = entries.filter(
            Q(who__icontains=query)
            | Q(action__icontains=query)
            | Q(detail__icontains=query)
            | Q(case__number__icontains=query)
        )
    shown = page(request, entries.select_related("case"), 50)
    return render(request, "history.html", {"page": shown, "query": query})


# ---- The full sheet ----

# The sheet is one file with its scripts inside it. It also uses Google Fonts, and
# Google Translate when someone clicks it. Nothing else may be loaded or contacted.
GOOGLE = (
    "https://translate.google.com https://translate.googleapis.com "
    "https://translate-pa.googleapis.com https://www.gstatic.com"
)
SHEET_CSP = (
    f"default-src 'none'; script-src 'self' 'unsafe-inline' {GOOGLE}; "
    f"style-src 'unsafe-inline' https://fonts.googleapis.com {GOOGLE}; "
    "font-src data: https://fonts.gstatic.com; "
    f"img-src data: blob: https://fonts.gstatic.com https://www.google.com {GOOGLE}; "
    f"connect-src 'self' {GOOGLE}; frame-src 'self'; frame-ancestors 'self'; "
    "form-action 'none'; base-uri 'none'; object-src 'none'"
)


@member
def sheet(request):
    wanted = wanted_item(request)
    return render(
        request,
        "sheet.html",
        {"ready": settings.SHEET_FILE.is_file(), "open": wanted.pk if wanted else ""},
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
        file = settings.SHEET_FILE.open("rb")
    except FileNotFoundError:
        raise Http404 from None
    # The file stays as it is; the saved rows and our script are added on the way out.
    with file:
        page = file.read()
    page, saving = worklist.fill(page, request.user)
    store = format_html(
        '<script src="{}" data-url="{}" data-token="{}"></script>',
        static("sheet-store.js"),
        reverse("sheet_store"),
        get_token(request),
    )
    page = sheetstore.fill(page, request.user, store, wanted_item(request))
    if request.user.can_edit:
        start, end, rest = page.rpartition(b"</body>")
        script = format_html(
            '<script src="{}" data-url="{}" data-save="{}" data-token="{}" '
            'data-user="{}"></script>',
            static("doc-reader.js"),
            reverse("sheet_read"),
            reverse("work_list_save") if saving else "",
            get_token(request),
            request.user.pk,
        )
        page = start + script.encode() + end + rest
    response = HttpResponse(page)
    response["Content-Security-Policy"] = SHEET_CSP
    return response


@same_person
@editor
@require_POST
def work_list_save(request):
    """Saves or deletes one row of the work list."""
    try:
        item = worklist.parse(request.body)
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
            request.user, **sheetstore.parse(request.body)
        )
    except ValueError as error:
        return JsonResponse({"error": str(error)}, status=400)
    except sheetstore.Locked as error:
        return JsonResponse({"error": str(error), "locked": True}, status=423)
    return JsonResponse(answer, status=status)


@member
def records(request):
    """Everything the office has saved in the sheet, except the work list."""
    query = request.GET.get("q", "").replace("\0", "").strip()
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
    for item in shown:
        if item.area == sheetstore.INSPECTION:
            item.figures = figures_note(item.data)
    return render(
        request,
        "records.html",
        {
            "page": shown,
            "query": query,
            "kind": kind,
            "kinds": kinds.items(),
            "status": status,
        },
    )


def figures_note(data):
    """The browser worked out the figures, so they are worked out again here."""
    try:
        wrong = inspection.check(data)["differs"]
    except ValueError:
        return "Figures could not be checked. Open the inspection and save it again."
    return "Figures differ from the rules: " + ", ".join(wrong) if wrong else "ok"


def back_to_records(request):
    """The Records page with the filter that was in use. Only known filters are kept."""
    try:
        sent = QueryDict(request.POST.get("filter", "")[:1000])
    except (ValueError, TooManyFieldsSent):
        sent = QueryDict()
    kept = {k: sent[k] for k in ("q", "kind", "status", "page") if sent.get(k)}
    return redirect(reverse("records") + ("?" + urlencode(kept) if kept else ""))


@officer
@require_POST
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
        reason = request.POST.get("reason", "").replace("\0", "").strip()[:500]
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
            raise reader.ReadError("This file is larger than 15 MB.")
        text, notes = reader.read_text(file.name, file.read())
    except reader.ReadError as error:
        return JsonResponse({"error": str(error)}, status=400)
    fields, more = reader.find_details(text)
    return JsonResponse({"fields": fields, "notes": notes + more, "text": text[:50000]})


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
        request, "admin_office.html", {"office": office, "users": users, "form": form}
    )


@admin
@require_POST
def admin_office_status(request, pk):
    office = get_object_or_404(Office, pk=pk)
    office.active = request.POST.get("active") == "1"
    office.save()
    word = "opened" if office.active else "closed"
    record(request.user, f"Office {word}", office=office)
    messages.success(request, f"{office.name} is now {word}.")
    return redirect("admin_office", pk=pk)


@admin
@require_POST
def admin_user(request, pk):
    # Administrators have no office, so they can never be changed from here.
    person = get_object_or_404(User, pk=pk, office__isnull=False)
    action = request.POST.get("action")
    if action == "password":
        password = new_password()
        person.set_password(password)
        person.must_change_password = True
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
        done = f"Login {action}d"
        record(request.user, done, detail=person.username, office=person.office)
        messages.success(request, f"{person.username}: {done.lower()}.")
    return redirect("admin_office", pk=person.office_id)
