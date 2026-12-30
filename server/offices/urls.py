from django.contrib.auth.views import LogoutView
from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("dashboard/", views.dashboard, name="dashboard"),
    path("login/", views.SignIn.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("password/", views.ChangePassword.as_view(), name="password_change"),
    path("lease/", views.case_list, name="case_list"),
    path("lease/new/", views.case_edit, name="case_new"),
    path("lease/preview/", views.preview, name="preview"),
    path("lease/<int:pk>/", views.case_detail, name="case_detail"),
    path("lease/<int:pk>/edit/", views.case_edit, name="case_edit"),
    path("lease/<int:pk>/status/", views.case_status, name="case_status"),
    path("lease/<int:pk>/report/", views.case_report, name="case_report"),
    path("sheet/", views.sheet, name="sheet"),
    path("sheet/file/", views.sheet_file, name="sheet_file"),
    path("sheet/read/", views.sheet_read, name="sheet_read"),
    path("sheet/store/", views.sheet_store, name="sheet_store"),
    path("sheet/mark/", views.sheet_mark, name="sheet_mark"),
    path("records/", views.records, name="records"),
    path("records/<int:pk>/heirs/", views.record_heirs, name="record_heirs"),
    path("records/<int:pk>/status/", views.record_status, name="record_status"),
    path("sheet/work-list/", views.work_list_save, name="work_list_save"),
    path("history/", views.history, name="history"),
    path("admin/", views.admin_home, name="admin_home"),
    path("admin/office/<int:pk>/", views.admin_office, name="admin_office"),
    path(
        "admin/office/<int:pk>/status/",
        views.admin_office_status,
        name="admin_office_status",
    ),
    path("admin/rates/", views.rate_list, name="rate_list"),
    path("admin/rates/new/", views.rate_new, name="rate_new"),
    path("admin/rates/built-in/", views.rate_detail, name="rate_built_in"),
    path("admin/rates/<int:pk>/", views.rate_detail, name="rate_detail"),
    path("admin/rates/<int:pk>/publish/", views.rate_publish, name="rate_publish"),
    path("admin/rates/<int:pk>/withdraw/", views.rate_withdraw, name="rate_withdraw"),
    path("admin/rates/<int:pk>/discard/", views.rate_discard, name="rate_discard"),
    path("admin/user/<int:pk>/", views.admin_user, name="admin_user"),
]
