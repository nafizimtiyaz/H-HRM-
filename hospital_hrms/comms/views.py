"""Notice board, notifications dropdown page and bulk department message."""
from django.urls import path
from django.contrib import messages
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.generic import View

from common.access import RoleRequiredMixin
from common.context import get_lang
from common.translations import translate
from common.utils import audit
from comms.models import Notice, NoticeRead, Notification
from organization.models import Department


class NoticeListView(View):
    """Everyone sees notices for their department + hospital-wide ones."""

    def get(self, request):
        emp = getattr(request.user, "employee", None)
        notices = Notice.objects.all()
        if emp and emp.department_id:
            from django.db.models import Q
            notices = notices.filter(Q(department__isnull=True) | Q(department_id=emp.department_id))
        read_ids = set()
        if emp:
            read_ids = set(NoticeRead.objects.filter(
                employee=emp, notice__in=notices).values_list("notice_id", flat=True))
        page = Paginator(notices, 15).get_page(request.GET.get("page"))
        return render(request, "comms/notices.html", {
            "page": page, "read_ids": read_ids,
            "lang_bn": request.session.get("lang") == "bn"})

    def post(self, request, pk):
        emp = getattr(request.user, "employee", None)
        if emp:
            NoticeRead.objects.get_or_create(
                notice_id=pk, employee=emp)
        return redirect("notice_list")


class NoticeAdminView(RoleRequiredMixin, View):
    allowed_roles = ["superadmin", "hr_manager", "hr_officer"]
    template_name = "comms/notice_admin.html"

    def get(self, request):
        notices = Notice.objects.all()[:30]
        read_counts = {}
        for n in notices:
            read_counts[n.pk] = n.reads.count()
        return render(request, self.template_name, {
            "notices": notices, "read_counts": read_counts,
            "departments": Department.objects.all()})

    def post(self, request):
        notice = Notice.objects.create(
            title=request.POST.get("title", "")[:200],
            title_bn=request.POST.get("title_bn", "")[:200],
            body=request.POST.get("body", ""),
            body_bn=request.POST.get("body_bn", ""),
            department_id=request.POST.get("department") or None,
            pinned=bool(request.POST.get("pinned")),
            posted_by=request.user)
        audit("notice_post", request, notice)
        messages.success(request, translate("Notice posted to the board.", get_lang(request)))
        return redirect("notice_admin")


class NoticeReadReceiptsView(RoleRequiredMixin, View):
    allowed_roles = ["superadmin", "hr_manager", "hr_officer"]
    template_name = "comms/read_receipts.html"

    def get(self, request, pk):
        notice = get_object_or_404(Notice, pk=pk)
        read = {r.employee_id: r.read_at for r in notice.reads.all()}
        rows = []
        for emp in notice.audience_employees():
            rows.append((emp, read.get(emp.id)))
        return render(request, self.template_name, {"notice": notice, "rows": rows})


class NotificationListView(View):
    def get(self, request):
        items = Notification.objects.filter(recipient=request.user)[:50]
        return render(request, "comms/notifications.html", {"items": items})

    def post(self, request):
        action = request.POST.get("action", "read_all")
        if action == "read_all":
            Notification.objects.filter(recipient=request.user, is_read=False).update(is_read=True)
        else:
            Notification.objects.filter(pk=request.POST.get("id"), recipient=request.user).update(is_read=True)
        return redirect("notification_list")


class BulkMessageView(RoleRequiredMixin, View):
    """SMS-style bulk message to a department (SMS gateway logs for now)."""
    allowed_roles = ["superadmin", "hr_manager"]
    template_name = "comms/bulk_message.html"

    def get(self, request):
        return render(request, self.template_name, {"departments": Department.objects.all()})

    def post(self, request):
        from employees.models import Employee
        message = request.POST.get("message", "").strip()[:300]
        dept_id = request.POST.get("department")
        qs = Employee.objects.filter(status__in=["active", "probation", "on_leave"])
        if dept_id:
            qs = qs.filter(department_id=dept_id)
        count = 0
        for emp in qs:
            if getattr(emp, "user_account", None):
                Notification.objects.create(
                    recipient=emp.user_account, verb="sms",
                    message=message, url="")
            # an SMS gateway integration logs the text for each phone:
            # sms_gateway.send(emp.phone, message)
            count += 1
        audit("bulk_message", request, None, f"{count} staff, dept={dept_id or 'all'}")
        messages.success(request, translate(
            f"Message queued for {count} staff (in-app; connect an SMS gateway in settings).",
            get_lang(request)))
        return redirect("bulk_message")


urlpatterns = [
    path("notices/", NoticeListView.as_view(), name="notice_list"),
    path("notices/admin/", NoticeAdminView.as_view(), name="notice_admin"),
    path("notices/<int:pk>/read/", NoticeListView.as_view(), name="notice_read"),
    path("notices/<int:pk>/receipts/", NoticeReadReceiptsView.as_view(), name="notice_receipts"),
    path("notifications/", NotificationListView.as_view(), name="notification_list"),
    path("bulk-message/", BulkMessageView.as_view(), name="bulk_message"),
]
