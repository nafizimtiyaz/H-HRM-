"""Shared constants and helpers for the whole HRMS."""
from datetime import date

# ------------------------------------------------------------------
# Roles (Section 3 of the functional documentation)
# ------------------------------------------------------------------
ROLE_SUPERADMIN = "superadmin"
ROLE_HR_MANAGER = "hr_manager"
ROLE_HR_OFFICER = "hr_officer"
ROLE_PAYROLL = "payroll"
ROLE_DEPT_HEAD = "dept_head"
ROLE_EMPLOYEE = "employee"
ROLE_MANAGEMENT = "management"
ROLE_AUDITOR = "auditor"

ROLE_CHOICES = [
    (ROLE_SUPERADMIN, "Super Admin"),
    (ROLE_HR_MANAGER, "HR Manager"),
    (ROLE_HR_OFFICER, "HR Officer"),
    (ROLE_PAYROLL, "Payroll / Accounts"),
    (ROLE_DEPT_HEAD, "Department Head"),
    (ROLE_EMPLOYEE, "Employee"),
    (ROLE_MANAGEMENT, "Management / MD"),
    (ROLE_AUDITOR, "Auditor"),
]

# Groups of roles used by menu permissions / view guards.
ROLES_HR = [ROLE_SUPERADMIN, ROLE_HR_MANAGER, ROLE_HR_OFFICER]
ROLES_PAYROLL = [ROLE_SUPERADMIN, ROLE_PAYROLL, ROLE_HR_MANAGER]
ROLES_MANAGEMENT = [ROLE_SUPERADMIN, ROLE_MANAGEMENT, ROLE_AUDITOR, ROLE_HR_MANAGER]
ROLES_MANAGERS = [ROLE_SUPERADMIN, ROLE_HR_MANAGER, ROLE_HR_OFFICER, ROLE_DEPT_HEAD]

# ------------------------------------------------------------------
# Employment types (Module 3)
# ------------------------------------------------------------------
EMPLOYMENT_TYPES = [
    ("permanent", "Permanent"),
    ("probation", "Probation"),
    ("contract", "Contract"),
    ("part_time", "Part-time"),
    ("visiting", "Visiting Consultant"),
    ("intern", "Intern / Trainee"),
    ("outsourced", "Outsourced (Agency)"),
    ("honorary", "Honorary"),
]

EMPLOYEE_STATUS = [
    ("active", "Active"),
    ("on_leave", "On Leave"),
    ("suspended", "Suspended"),
    ("resigned", "Resigned"),
    ("terminated", "Terminated"),
]

BLOOD_GROUPS = ["A+", "A-", "B+", "B-", "O+", "O-", "AB+", "AB-"]

GENDERS = [("male", "Male"), ("female", "Female"), ("other", "Other")]

REGISTRATION_TYPES = [
    ("BMDC", "BMDC (Doctor)"),
    ("BNMC", "BNMC (Nurse / Midwife)"),
    ("Pharmacy Council", "Pharmacy Council"),
    ("Other Council", "Other Council"),
]

# ------------------------------------------------------------------
# Week helpers (Saturday is the first working day in Bangladesh)
# ------------------------------------------------------------------
WEEKDAYS_BN = {
    0: ("Monday", "সোমবার"),
    1: ("Tuesday", "মঙ্গলবার"),
    2: ("Wednesday", "বুধবার"),
    3: ("Thursday", "বৃহস্পতিবার"),
    4: ("Friday", "শুক্রবার"),
    5: ("Saturday", "শনিবার"),
    6: ("Sunday", "রবিবার"),
}

WEEK_DAYS_SAT_FIRST = [5, 6, 0, 1, 2, 3, 4]  # Sat Sun Mon Tue Wed Thu Fri

MONTH_NAMES_BN = {
    1: "জানুয়ারি", 2: "ফেব্রুয়ারি", 3: "মার্চ", 4: "এপ্রিল",
    5: "মে", 6: "জুন", 7: "জুলাই", 8: "আগস্ট",
    9: "সেপ্টেম্বর", 10: "অক্টোবর", 11: "নভেম্বর", 12: "ডিসেম্বর",
}


def month_first(day):
    """First day of the month that contains `day`."""
    return day.replace(day=1)


def add_months(day, months):
    """Return the same day shifted by N months (clamped to month end)."""
    import calendar

    month = day.month - 1 + months
    year = day.year + month // 12
    month = month % 12 + 1
    last = calendar.monthrange(year, month)[1]
    return date(year, month, min(day.day, last))


def current_fiscal_year(today=None):
    """Bangladesh fiscal year runs July-June. Returns (start, end, label)."""
    today = today or date.today()
    if today.month >= 7:
        start = date(today.year, 7, 1)
        end = date(today.year + 1, 6, 30)
    else:
        start = date(today.year - 1, 7, 1)
        end = date(today.year, 6, 30)
    return start, end, f"FY {start.year}-{str(end.year)[2:]}"


def saturday_of_week(day):
    """Saturday that starts the (Sat-Fri) week containing `day`."""
    weekday = day.weekday()          # Mon=0 .. Sun=6
    offset = (weekday - 5) % 7       # Sat=5 -> 0
    return day - __import__("datetime").timedelta(days=offset)
