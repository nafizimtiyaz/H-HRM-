"""Context processor: language, hospital, sidebar menu, notification count."""
from .constants import (
    ROLE_DEPT_HEAD, ROLE_HR_MANAGER, ROLE_HR_OFFICER, ROLE_SUPERADMIN,
)
from .menus import MENU
from .translations import translate


def get_lang(request):
    return request.session.get("lang", "en")


def hrms_context(request):
    context = {
        "lang": "en",
        "hospital_name": "LiberalCare Hospital",
        "menus": [],
        "unread_count": 0,
        "pending_approvals": 0,
    }
    if not hasattr(request, "user"):
        return context
    user = request.user
    context["lang"] = get_lang(request)

    from organization.models import Hospital, PolicySetting
    hosp = Hospital.objects.first()
    if hosp:
        context["hospital_name"] = hosp.name

    if user.is_authenticated:
        role = user.role
        menus = []
        for section, items in MENU:
            visible = []
            for url_name, label, icon, roles in items:
                if role == ROLE_SUPERADMIN or role in roles:
                    visible.append({"url": url_name, "label": label, "icon": icon})
            if visible:
                menus.append({"section": section, "items": visible})
        context["menus"] = menus

        from comms.models import Notification
        context["unread_count"] = Notification.objects.filter(
            recipient=user, is_read=False).count()
        context["recent_notifications"] = Notification.objects.filter(
            recipient=user)[:6]

        # Pending approvals for managers (leave + swaps + corrections).
        if role in (ROLE_SUPERADMIN, ROLE_HR_MANAGER, ROLE_HR_OFFICER, ROLE_DEPT_HEAD):
            from leaves.models import LeaveApplication
            from roster.models import SwapRequest
            from attendance.models import CorrectionRequest
            if role == ROLE_DEPT_HEAD and user.employee_id:
                emp_ids = None
                if user.department_id:
                    emp_ids = list(__import__("employees").models.Employee.objects.filter(
                        department_id=user.department_id).values_list("id", flat=True))
                context["pending_approvals"] = (
                    LeaveApplication.objects.filter(status="pending", employee_id__in=emp_ids or [0]).count()
                    + SwapRequest.objects.filter(status="pending", to_employee_id__in=emp_ids or [0]).count()
                    + CorrectionRequest.objects.filter(status="pending", employee__department_id=user.department_id).count()
                )
            else:
                context["pending_approvals"] = (
                    LeaveApplication.objects.filter(status="pending").count()
                    + SwapRequest.objects.filter(status="pending").count()
                    + CorrectionRequest.objects.filter(status="pending").count()
                )
    return context
