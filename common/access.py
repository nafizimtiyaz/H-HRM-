"""Role-based access helpers: decorators, mixins and query-set scoping."""
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.http import Http404

from .constants import (
    ROLE_AUDITOR, ROLE_DEPT_HEAD, ROLE_HR_MANAGER, ROLE_HR_OFFICER,
    ROLE_MANAGEMENT, ROLE_PAYROLL, ROLE_SUPERADMIN,
)

HR_ROLES = [ROLE_SUPERADMIN, ROLE_HR_MANAGER, ROLE_HR_OFFICER]
PAYROLL_ROLES = [ROLE_SUPERADMIN, ROLE_PAYROLL, ROLE_HR_MANAGER]
MANAGEMENT_ROLES = [ROLE_SUPERADMIN, ROLE_MANAGEMENT, ROLE_AUDITOR, ROLE_HR_MANAGER]


class RoleRequiredMixin:
    """Block the page unless request.user.role is in allowed_roles."""

    allowed_roles = None

    def dispatch(self, request, *args, **kwargs):
        user = request.user
        if not user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        allowed = self.allowed_roles
        if allowed is not None:
            if user.role == ROLE_SUPERADMIN:
                pass
            elif user.role not in allowed:
                raise PermissionDenied("Your role cannot open this page.")
        return super().dispatch(request, *args, **kwargs)


def is_hr(user):
    return user.is_authenticated and user.role in HR_ROLES


def is_payroll(user):
    return user.is_authenticated and user.role in PAYROLL_ROLES


def is_management(user):
    return user.is_authenticated and user.role in MANAGEMENT_ROLES


def is_dept_head(user):
    return user.is_authenticated and user.role == ROLE_DEPT_HEAD


def scoped_employees(user, employee_model):
    """Employees a user may see: HR sees all, a department head sees
    only their own department, others only themselves."""
    if not user.is_authenticated:
        return employee_model.objects.none()
    if user.role in (ROLE_SUPERADMIN, ROLE_HR_MANAGER, ROLE_HR_OFFICER,
                     ROLE_PAYROLL, ROLE_MANAGEMENT, ROLE_AUDITOR):
        return employee_model.objects.all()
    if user.role == ROLE_DEPT_HEAD and user.department_id:
        qs = employee_model.objects.filter(department_id=user.department_id)
        # their own record too, in case it is another department
        if user.employee_id:
            qs = employee_model.objects.filter(
                department_id=user.department_id) | employee_model.objects.filter(pk=user.employee_id)
        return qs.distinct()
    if user.employee_id:
        return employee_model.objects.filter(pk=user.employee_id)
    return employee_model.objects.none()


def get_employee_or_404(user, employee_model):
    """The employee record that belongs to the logged-in user."""
    emp = getattr(user, "employee", None)
    if emp is None:
        raise Http404("No employee profile is linked to this login.")
    return emp
