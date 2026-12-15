"""Modules 19-20 + 16: dashboards, the 10 ready reports and employee
self-service pages (my payslips, my attendance, my documents)."""
import calendar
from datetime import date, timedelta

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import redirect, render
from django.urls import path
from django.utils import timezone
from django.views.generic import View

from attendance.models import AttendanceRecord, CorrectionRequest
from common.access import RoleRequiredMixin, is_management, scoped_employees
from common.utils import csv_download
from employees.models import Employee, Licence
from leaves.models import LeaveApplication, LeaveBalance
from payroll.models import Payslip, PayrollRun
from roster.models import DutyAssignment, SwapRequest


def _count(qs):
    return qs.count()


class DashboardView(View):
    """Role-based home. Employees get six big buttons (Module 16);
    managers get today's numbers and approvals."""

    def get(self, request):
        user = request.user
        if not user.is_authenticated:
            return redirect("login")
        emp = getattr(user, "employee", None)
        today = timezone.localdate()
        ctx = {"today": today}
        if user.role == "employee" or (emp and user.role == "dept_head" and False):
            pass
        if user.role == "employee":
            return self._employee_home(request, emp, ctx)
        if user.role in ("management", "auditor") and not emp:
            return self._management_home(request, ctx)
        if user.role in ("hr_manager", "hr_officer", "superadmin"):
            return self._hr_home(request, ctx)
        if user.role == "dept_head" and emp:
            return self._head_home(request, emp, ctx)
        if user.role == "payroll":
            return self._payroll_home(request, ctx)
        return self._management_home(request, ctx)

    # ---------------- employee: six big buttons ----------------
    def _employee_home(self, request, emp, ctx):
        today = ctx["today"]
        if not emp:
            return render(request, "reports/dashboards/simple.html", dict(
                ctx, title="Welcome", message="Your login is not linked to an employee profile yet. Ask HR to link it."))
        this_sat = today - timedelta(days=(today.weekday() - 5) % 7)
        week_days = [this_sat + timedelta(days=i) for i in range(7)]
        duties = {d.date: d for d in emp.duties.filter(date__in=week_days).select_related("shift")}
        todays_duty = duties.get(today)
        balances = LeaveBalance.objects.filter(employee=emp, year=today.year).select_related("leave_type")
        month_att = AttendanceRecord.objects.filter(
            employee=emp, date__month=today.month, date__year=today.year)
        late_days = month_att.filter(status="late").count()
        absent_days = month_att.filter(status="absent").count()
        pending = emp.leave_apps.filter(status__in=["pending", "head_approved"])
        return render(request, "reports/dashboards/employee.html", dict(
            ctx, emp=emp, week_days=week_days, duties=duties, todays_duty=todays_duty,
            balances=balances, late_days=late_days, absent_days=absent_days,
            pending=pending.count()))

    # ---------------- HR ----------------
    def _hr_home(self, request, ctx):
        today = timezone.localdate()
        headcount = Employee.objects.filter(status__in=["active", "probation", "on_leave"]).count()
        present_today = AttendanceRecord.objects.filter(date=today, status="present").count()
        late_today = AttendanceRecord.objects.filter(date=today, status="late").count()
        on_leave = LeaveApplication.objects.filter(
            status="approved", from_date__lte=today, to_date__gte=today).count()
        pending_leave = LeaveApplication.objects.filter(status="pending").count()
        pending_swap = SwapRequest.objects.filter(status="pending").count()
        pending_corr = CorrectionRequest.objects.filter(status="pending").count()
        today_end = today + timedelta(days=30)
        expiring = Licence.objects.filter(
            expiry_date__lte=today_end, expiry_date__gte=today).select_related("employee")
        expired = Licence.objects.filter(expiry_date__lt=today).select_related("employee")
        probation = Employee.objects.filter(employment_type="probation", status="active")
        by_dept = []
        for dep in Department_all():
            by_dept.append((dep, Employee.objects.filter(department=dep, status__in=["active", "probation", "on_leave"]).count()))
        by_dept = sorted([x for x in by_dept if x[1]], key=lambda x: -x[1])[:8]
        max_dept = max([n for _, n in by_dept] or [1])
        return render(request, "reports/dashboards/hr.html", dict(
            ctx, headcount=headcount, present_today=present_today, late_today=late_today,
            on_leave=on_leave, pending_leave=pending_leave, pending_swap=pending_swap,
            pending_corr=pending_corr, expiring=expiring[:8], expired=expired[:8],
            probation=probation, by_dept=by_dept, max_dept=max_dept))

    # ---------------- department head ----------------
    def _head_home(self, request, emp, ctx):
        today = ctx["today"]
        dept_id = emp.department_id
        team = Employee.objects.filter(department_id=dept_id, status__in=["active", "probation", "on_leave"])
        today = timezone.localdate()
        from roster.models import DutyAssignment
        today_duty = DutyAssignment.objects.filter(date=today, employee__department_id=dept_id).select_related("employee", "shift")
        pending_leave = LeaveApplication.objects.filter(status="pending", employee__department_id=dept_id)
        pending_swap = SwapRequest.objects.filter(status="pending", to_employee__department_id=dept_id)
        week_start = today - timedelta(days=(today.weekday() - 5) % 7)
        week_duties = DutyAssignment.objects.filter(
            date__gte=week_start, date__lt=week_start + timedelta(days=7),
            employee__department_id=dept_id)
        expiring = Licence.objects.filter(
            employee__department_id=dept_id,
            expiry_date__lte=today + timedelta(days=90)).select_related("employee")
        return render(request, "reports/dashboards/head.html", dict(
            ctx, emp=emp, team_count=team.count(), today_duty=today_duty,
            pending_leave=pending_leave, pending_swap=pending_swap,
            week_days=[week_start + timedelta(days=i) for i in range(7)],
            week_duties=week_duties, expiring=expiring[:6]))

    # ---------------- payroll ----------------
    def _payroll_home(self, request, ctx):
        runs = PayrollRun.objects.all()[:6]
        last_locked = PayrollRun.objects.filter(status="locked").first()
        return render(request, "reports/dashboards/payroll.html", dict(
            ctx, runs=runs, last_locked=last_locked))

    # ---------------- management / MD ----------------
    def _management_home(self, request, ctx):
        today = timezone.localdate()
        headcount = Employee.objects.filter(status__in=["active", "probation", "on_leave"]).count()
        present_today = AttendanceRecord.objects.filter(date=today, status="present").count()
        on_leave = LeaveApplication.objects.filter(
            status="approved", from_date__lte=today, to_date__gte=today).count()
        # payroll cost trend: last 6 locked/calculated runs
        runs = PayrollRun.objects.filter(status__in=["calculated", "approved_hr", "approved_final", "locked"]).order_by("-month")[:6]
        runs = list(reversed(runs))
        max_cost = max([r.total_net for r in runs] or [1])
        turnover = Employee.objects.filter(status="resigned").count()
        expired = Licence.objects.filter(expiry_date__lt=today).count()
        return render(request, "reports/dashboards/management.html", dict(
            ctx, headcount=headcount, present_today=present_today, on_leave=on_leave,
            runs=runs, max_cost=max_cost, turnover=turnover, expired=expired))


def Department_all():
    from organization.models import Department
    return Department.objects.all()


class ReportsIndexView(RoleRequiredMixin, View):
    """Ten ready reports as buttons - not a blank report builder (rule)."""
    allowed_roles = ["superadmin", "hr_manager", "payroll", "management", "auditor", "dept_head"]
    template_name = "reports/index.html"

    def get(self, request):
        return render(request, self.template_name, {})


@login_required
def report_download(request, report):
    """One dispatcher for all CSV reports."""
    user = request.user
    today = timezone.localdate()
    month_str = request.GET.get("month", today.strftime("%Y-%m"))
    try:
        y, m = int(month_str[:4]), int(month_str[5:7])
        month = date(y, m, 1)
    except ValueError:
        month = today.replace(day=1)
    month_end = date(y, m, calendar.monthrange(y, m)[1])
    emps = scoped_employees(user, Employee).select_related("department", "designation")

    if report == "muster_roll":
        header = ["Code", "Name", "Department", "Present", "Late", "Absent", "Half day", "Leave"]
        rows = []
        for e in emps.filter(status__in=["active", "probation", "on_leave"]):
            recs = AttendanceRecord.objects.filter(employee=e, date__gte=month, date__lte=month_end)
            rows.append([e.employee_code, e.name_en,
                         e.department.name if e.department else "",
                         recs.filter(status="present").count(), recs.filter(status="late").count(),
                         recs.filter(status="absent").count(), recs.filter(status="half_day").count(),
                         recs.filter(status="leave").count()])
        return csv_download(f"muster_roll_{month:%Y_%m}.csv", header, rows)

    if report == "leave_register":
        apps = LeaveApplication.objects.filter(applied_at__date__gte=month, applied_at__date__lte=month_end).select_related("employee", "leave_type")
        header = ["Code", "Name", "Leave type", "From", "To", "Days", "Status"]
        rows = [[a.employee.employee_code, a.employee.name_en, a.leave_type.name,
                 a.from_date, a.to_date, a.days, a.status] for a in apps]
        return csv_download(f"leave_register_{month:%Y_%m}.csv", header, rows)

    if report in ("salary_sheet", "bank_advice", "pf_statement", "tax_statement", "bonus_sheet"):
        run = PayrollRun.objects.filter(month__year=y, month__month=m).order_by("-id").first()
        if not run:
            return redirect("reports_index")
        slips = run.payslips.select_related("employee")
        if report == "salary_sheet":
            header = ["Code", "Name", "Basic", "Gross", "Deductions", "Net pay"]
            rows = [[s.employee.employee_code, s.employee.name_en, s.basic, s.gross,
                     s.total_deductions, s.net_pay] for s in slips]
            return csv_download(f"salary_sheet_{month:%Y_%m}.csv", header, rows)
        if report == "bank_advice":
            header = ["Code", "Name", "Bank", "Account", "Amount"]
            rows = [[s.employee.employee_code, s.employee.name_en, s.employee.bank_name,
                     s.employee.bank_account, s.net_pay]
                    for s in slips if s.payment_method == "bank"]
            return csv_download(f"bank_advice_{month:%Y_%m}.csv", header, rows)
        if report == "pf_statement":
            header = ["Code", "Name", "Basic", "PF employee", "PF employer", "Total PF"]
            rows = [[s.employee.employee_code, s.employee.name_en, s.basic,
                     s.pf_employee, s.pf_employer, s.pf_employee + s.pf_employer] for s in slips]
            return csv_download(f"pf_statement_{month:%Y_%m}.csv", header, rows)
        if report == "tax_statement":
            header = ["Code", "Name", "Tax this month", "Approx yearly (x12)"]
            rows = [[s.employee.employee_code, s.employee.name_en, s.tax, s.tax * 12] for s in slips]
            return csv_download(f"tax_statement_{month:%Y_%m}.csv", header, rows)
        if report == "bonus_sheet":
            header = ["Code", "Name", "Basic", "Bonus"]
            rows = [[s.employee.employee_code, s.employee.name_en, s.basic, s.bonus]
                    for s in slips if s.bonus]
            return csv_download(f"bonus_sheet_{month:%Y_%m}.csv", header, rows)

    if report == "attendance_sheet":
        header = ["Code", "Name", "Department"]
        rows = []
        for e in emps.filter(status__in=["active", "probation", "on_leave"]):
            row = [e.employee_code, e.name_en, e.department.name if e.department else ""]
            recs = {r.date.day: r.status for r in AttendanceRecord.objects.filter(employee=e, date__gte=month, date__lte=month_end)}
            for day in range(1, month_end.day + 1):
                row.append(recs.get(day, "-"))
            rows.append(row)
        return csv_download(f"attendance_sheet_{month:%Y_%m}.csv", header, rows)

    if report == "headcount":
        header = ["Code", "Name", "Department", "Designation", "Type", "Status", "Joining", "Basic salary"]
        rows = [[e.employee_code, e.name_en, e.department.name if e.department else "",
                 e.designation.name if e.designation else "", e.employment_type,
                 e.status, e.joining_date or "", e.basic_salary] for e in emps]
        return csv_download("headcount.csv", header, rows)

    if report == "licence_expiry":
        header = ["Code", "Name", "Licence type", "Number", "Expiry", "Days left"]
        rows = []
        for lic in Licence.objects.select_related("employee").order_by("expiry_date"):
            days = (lic.expiry_date - today).days if lic.expiry_date else ""
            rows.append([lic.employee.employee_code, lic.employee.name_en,
                         lic.reg_type, lic.number, lic.expiry_date or "", days])
        return csv_download("licence_expiry.csv", header, rows)

    return redirect("reports_index")


class MyPayslipsView(RoleRequiredMixin, View):
    """Employee self-service: payslip list."""
    template_name = "reports/my_payslips.html"

    def get(self, request):
        emp = getattr(request.user, "employee", None)
        slips = Payslip.objects.filter(employee=emp).select_related("run") if emp else Payslip.objects.none()
        return render(request, self.template_name, {"slips": slips[:24], "emp": emp})


class MyAttendanceView(RoleRequiredMixin, View):
    template_name = "reports/my_attendance.html"

    def get(self, request):
        emp = getattr(request.user, "employee", None)
        month_str = request.GET.get("month", timezone.localdate().strftime("%Y-%m"))
        records = AttendanceRecord.objects.none()
        if emp:
            try:
                y, m = int(month_str[:4]), int(month_str[5:7])
                records = AttendanceRecord.objects.filter(
                    employee=emp, date__year=y, date__month=m)
            except ValueError:
                pass
        return render(request, self.template_name, {
            "emp": emp, "records": records, "month": month_str,
            "statuses": AttendanceRecord.STATUS})


urlpatterns = [
    path("dashboard/", DashboardView.as_view(), name="dashboard"),
    path("reports/", ReportsIndexView.as_view(), name="reports_index"),
    path("reports/<str:report>.csv", report_download, name="report_download"),
    path("my/payslips/", MyPayslipsView.as_view(), name="self_payslips"),
    path("my/attendance/", MyAttendanceView.as_view(), name="self_attendance"),
]
