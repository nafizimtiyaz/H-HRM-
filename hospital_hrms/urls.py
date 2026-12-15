from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

urlpatterns = [
    path("", RedirectView.as_view(url="/dashboard/", permanent=False)),
    path("admin/", admin.site.urls),
    path("", include("accounts.urls")),
    path("", include("reports.urls")),
    path("organization/", include("organization.urls")),
    path("employees/", include("employees.urls")),
    path("recruitment/", include("recruitment.urls")),
    path("roster/", include("roster.urls")),
    path("attendance/", include("attendance.urls")),
    path("leave/", include("leaves.urls")),
    path("payroll/", include("payroll.urls")),
    path("loans/", include("loans.urls")),
    path("performance/", include("performance.urls")),
    path("lifecycle/", include("lifecycle.urls")),
    path("comms/", include("comms.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATICFILES_DIRS[0])
