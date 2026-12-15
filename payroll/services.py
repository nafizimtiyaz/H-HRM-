"""Payroll calculation service - pure functions so numbers are testable."""
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from attendance.models import AttendanceRecord
from employees.models import Employee
from loans.models import Loan
from organization.models import PolicySetting
from payroll.models import Payslip, SalaryStructure, yearly_tax
from roster.models import DutyAssignment

PAYABLE_TYPES = ["permanent", "probation", "contract", "part_time", "intern"]


def month_end(month_date):
    nxt = (month_date.replace(day=28) + timedelta(days=4)).replace(day=1)
    return nxt - timedelta(days=1)


def days_in_month(month_date):
    return month_end(month_date).day


def structure_from_policy(basic, policy):
    """Default structure from basic salary using policy percentages."""
    return {
        "basic": basic,
        "house_rent": basic * policy.house_rent_pct / 100,
        "medical": basic * policy.medical_pct / 100,
        "conveyance": policy.conveyance_fixed,
        "special": Decimal(0),
    }


def calculate_run(run):
    """Fill payslips for a run. Attendance must be locked first (wizard)."""
    policy = PolicySetting.load()
    qs = Employee.objects.filter(status__in=["active", "on_leave", "probation"])
    if run.department:
        qs = qs.filter(department=run.department)
    qs = qs.filter(employment_type__in=PAYABLE_TYPES)
    month_days = Decimal(days_in_month(run.month))
    night_shifts = set()
    from organization.models import Shift
    for shift in Shift.objects.all():
        if shift.allowance_amount and shift.allowance_amount > 0:
            night_shifts.add(shift.id)
    total_gross = total_ded = total_net = Decimal(0)
    old_slips = {}
    prev_month = (run.month - timedelta(days=1)).replace(day=1)
    for emp in qs:
        prev = Payslip.objects.filter(
            run__month=prev_month, employee=emp).first()
        old_net = prev.net_pay if prev else None
        struct = SalaryStructure.current_for(emp, run.month)
        if struct:
            comps = {
                "basic": struct.basic, "house_rent": struct.house_rent,
                "medical": struct.medical, "conveyance": struct.conveyance,
                "special": struct.special_allowance}
        else:
            comps = structure_from_policy(emp.basic_salary, policy)
        slip, _ = Payslip.objects.get_or_create(run=run, employee=emp)
        for key, value in comps.items():
            setattr(slip, key, value)
        # attendance of the month
        records = AttendanceRecord.objects.filter(
            employee=emp, date__gte=run.month, date__lte=month_end(run.month))
        absent_days = Decimal(records.filter(status="absent").count())
        slip.absent_days = absent_days
        if emp.basic_salary and absent_days:
            per_day = slip.basic / month_days
            slip.absent_deduction = (per_day * absent_days * policy.absent_deduction_days).quantize(Decimal("1"))
        else:
            slip.absent_deduction = Decimal(0)
        # overtime from real worked minutes
        ot_minutes = sum(r.overtime_minutes for r in records)
        slip.ot_hours = (Decimal(ot_minutes) / 60).quantize(Decimal("0.1"))
        if slip.ot_hours:
            hourly = slip.basic / Decimal(208)  # 26 days x 8h
            slip.ot_amount = (hourly * slip.ot_hours * policy.ot_hour_multiplier).quantize(Decimal("1"))
        else:
            slip.ot_amount = Decimal(0)
        # duty-linked allowances (night duty / on-call from the roster)
        duties = DutyAssignment.objects.filter(
            employee=emp, date__gte=run.month, date__lte=month_end(run.month),
            shift_id__in=night_shifts).select_related("shift")
        slip.night_duty_count = duties.count()
        slip.allowance_amount = sum(duty.shift.allowance_amount for duty in duties)
        # festival bonus
        slip.bonus = (slip.basic * run.bonus_multiplier) if run.include_bonus else Decimal(0)
        # provident fund
        slip.pf_employee = (slip.basic * policy.pf_employee_pct / 100).quantize(Decimal("1"))
        slip.pf_employer = (slip.basic * policy.pf_employer_pct / 100).quantize(Decimal("1"))
        # tax at source: project the yearly gross from this month
        monthly_gross = slip.basic + slip.house_rent + slip.medical + slip.conveyance + slip.special
        slip.tax = (yearly_tax(monthly_gross * 12) / 12).quantize(Decimal("1"))
        # loan instalment due this month
        slip.loan_instalment = loan_instalment_for(emp, run.month)
        slip.payment_method = emp.salary_method
        slip.recompute()
        slip.save()
        slip._prev_net = old_net  # used by the review screen
        total_gross += slip.gross
        total_ded += slip.total_deductions
        total_net += slip.net_pay
    run.total_gross = total_gross
    run.total_deductions = total_ded
    run.total_net = total_net
    run.status = "calculated"
    run.calculated_by = run._current_user
    run.save()
    return run


def loan_instalment_for(employee, month_date):
    """Min(instalment, outstanding) for active loans this month."""
    total = Decimal(0)
    for loan in Loan.objects.filter(employee=employee, status="active"):
        if loan.next_instalment_month() and loan.next_instalment_month() <= month_date:
            total += min(loan.instalment_amount, loan.outstanding())
        elif not loan.instalments.exists():
            total += min(loan.instalment_amount, loan.outstanding())
    return total.quantize(Decimal("1"))
