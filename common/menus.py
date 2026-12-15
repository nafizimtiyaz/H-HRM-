"""
Sidebar menu definition.

Each item: url name, English label, icon name, roles allowed to see it.
The context processor filters this per user role, so a nurse never sees
payroll setup and an auditor sees read-only sections.
"""

from .constants import (
    ROLE_AUDITOR, ROLE_DEPT_HEAD, ROLE_EMPLOYEE, ROLE_HR_MANAGER,
    ROLE_HR_OFFICER, ROLE_MANAGEMENT, ROLE_PAYROLL, ROLE_SUPERADMIN,
)

ALL = [r[0] for r in [
    (ROLE_SUPERADMIN,), (ROLE_HR_MANAGER,), (ROLE_HR_OFFICER,),
    (ROLE_PAYROLL,), (ROLE_DEPT_HEAD,), (ROLE_EMPLOYEE,),
    (ROLE_MANAGEMENT,), (ROLE_AUDITOR,),
]]

MENU = [
    ("My Work", [
        ("dashboard", "Dashboard", "grid", ALL),
        ("self_duty", "My Duty", "calendar", [ROLE_EMPLOYEE, ROLE_DEPT_HEAD]),
        ("leave_apply", "Apply Leave", "plane", [ROLE_EMPLOYEE, ROLE_DEPT_HEAD, ROLE_HR_OFFICER, ROLE_HR_MANAGER]),
        ("self_payslips", "My Payslip", "wallet", ALL),
        ("notice_list", "Notices", "megaphone", ALL),
    ]),
    ("Organization", [
        ("org_hospital", "Hospital", "building", [ROLE_SUPERADMIN, ROLE_HR_MANAGER]),
        ("org_branch_list", "Branches", "git-branch", [ROLE_SUPERADMIN, ROLE_HR_MANAGER]),
        ("org_department_list", "Departments", "grid", [ROLE_SUPERADMIN, ROLE_HR_MANAGER, ROLE_HR_OFFICER]),
        ("org_designation_list", "Designations", "badge", [ROLE_SUPERADMIN, ROLE_HR_MANAGER, ROLE_HR_OFFICER]),
        ("org_shift_list", "Shifts", "clock", [ROLE_SUPERADMIN, ROLE_HR_MANAGER]),
        ("org_holiday_list", "Holidays", "calendar", [ROLE_SUPERADMIN, ROLE_HR_MANAGER]),
        ("org_policy", "Policy Settings", "settings", [ROLE_SUPERADMIN, ROLE_HR_MANAGER]),
        ("org_costcentre_list", "Cost Centres", "layers", [ROLE_SUPERADMIN, ROLE_HR_MANAGER, ROLE_PAYROLL]),
    ]),
    ("People", [
        ("employee_list", "Employees", "users", [ROLE_SUPERADMIN, ROLE_HR_MANAGER, ROLE_HR_OFFICER, ROLE_DEPT_HEAD, ROLE_MANAGEMENT, ROLE_AUDITOR, ROLE_PAYROLL]),
        ("licence_board", "Licences", "shield", [ROLE_SUPERADMIN, ROLE_HR_MANAGER, ROLE_HR_OFFICER, ROLE_MANAGEMENT, ROLE_AUDITOR]),
        ("vacancy_list", "Recruitment", "briefcase", [ROLE_SUPERADMIN, ROLE_HR_MANAGER, ROLE_HR_OFFICER, ROLE_DEPT_HEAD]),
    ]),
    ("Duty & Time", [
        ("roster_week", "Duty Roster", "calendar", [ROLE_SUPERADMIN, ROLE_HR_MANAGER, ROLE_HR_OFFICER, ROLE_DEPT_HEAD, ROLE_EMPLOYEE]),
        ("swap_list", "Swap Requests", "repeat", [ROLE_SUPERADMIN, ROLE_HR_MANAGER, ROLE_HR_OFFICER, ROLE_DEPT_HEAD, ROLE_EMPLOYEE]),
        ("attendance_board", "Attendance", "clock", [ROLE_SUPERADMIN, ROLE_HR_MANAGER, ROLE_HR_OFFICER, ROLE_DEPT_HEAD, ROLE_MANAGEMENT, ROLE_AUDITOR]),
        ("attendance_list", "Attendance Records", "list", [ROLE_SUPERADMIN, ROLE_HR_MANAGER, ROLE_HR_OFFICER, ROLE_AUDITOR]),
        ("correction_list", "Corrections", "pencil", [ROLE_SUPERADMIN, ROLE_HR_MANAGER, ROLE_HR_OFFICER, ROLE_DEPT_HEAD, ROLE_EMPLOYEE]),
        ("leave_list", "Leave Applications", "plane", [ROLE_SUPERADMIN, ROLE_HR_MANAGER, ROLE_HR_OFFICER, ROLE_DEPT_HEAD, ROLE_EMPLOYEE]),
        ("leave_calendar", "Leave Calendar", "calendar", [ROLE_SUPERADMIN, ROLE_HR_MANAGER, ROLE_HR_OFFICER, ROLE_DEPT_HEAD, ROLE_MANAGEMENT]),
        ("leavetype_list", "Leave Types", "layers", [ROLE_SUPERADMIN, ROLE_HR_MANAGER]),
    ]),
    ("Money", [
        ("payroll_runs", "Payroll", "wallet", [ROLE_SUPERADMIN, ROLE_HR_MANAGER, ROLE_PAYROLL, ROLE_MANAGEMENT, ROLE_AUDITOR]),
        ("structure_list", "Salary Structures", "list", [ROLE_SUPERADMIN, ROLE_HR_MANAGER, ROLE_PAYROLL]),
        ("visitfee_list", "Visiting Fees", "stethoscope", [ROLE_SUPERADMIN, ROLE_HR_MANAGER, ROLE_PAYROLL, ROLE_AUDITOR]),
        ("loan_list", "Loans", "banknote", [ROLE_SUPERADMIN, ROLE_HR_MANAGER, ROLE_PAYROLL, ROLE_EMPLOYEE]),
        ("taxslab_list", "Tax Slabs", "percent", [ROLE_SUPERADMIN, ROLE_PAYROLL, ROLE_HR_MANAGER]),
    ]),
    ("People Growth", [
        ("appraisal_list", "Appraisals", "award", [ROLE_SUPERADMIN, ROLE_HR_MANAGER, ROLE_HR_OFFICER, ROLE_DEPT_HEAD, ROLE_EMPLOYEE]),
        ("training_list", "Trainings", "book", [ROLE_SUPERADMIN, ROLE_HR_MANAGER, ROLE_HR_OFFICER]),
        ("session_list", "Training Sessions", "calendar", [ROLE_SUPERADMIN, ROLE_HR_MANAGER, ROLE_HR_OFFICER]),
    ]),
    ("Lifecycle", [
        ("discipline_list", "Discipline", "alert", [ROLE_SUPERADMIN, ROLE_HR_MANAGER, ROLE_HR_OFFICER, ROLE_MANAGEMENT]),
        ("grievance_list", "Grievances", "message", [ROLE_SUPERADMIN, ROLE_HR_MANAGER, ROLE_HR_OFFICER, ROLE_EMPLOYEE]),
        ("resignation_list", "Exit / Resignation", "logout", [ROLE_SUPERADMIN, ROLE_HR_MANAGER, ROLE_HR_OFFICER]),
        ("lettertemplate_list", "Letter Templates", "file", [ROLE_SUPERADMIN, ROLE_HR_MANAGER]),
        ("letter_list", "Letters", "file", [ROLE_SUPERADMIN, ROLE_HR_MANAGER, ROLE_HR_OFFICER]),
    ]),
    ("Communication", [
        ("notice_admin", "Notice Admin", "megaphone", [ROLE_SUPERADMIN, ROLE_HR_MANAGER, ROLE_HR_OFFICER]),
        ("bulk_message", "Bulk Message", "send", [ROLE_SUPERADMIN, ROLE_HR_MANAGER]),
    ]),
    ("Insight", [
        ("reports_index", "Reports", "chart", [ROLE_SUPERADMIN, ROLE_HR_MANAGER, ROLE_PAYROLL, ROLE_MANAGEMENT, ROLE_AUDITOR, ROLE_DEPT_HEAD]),
        ("audit_list", "Audit Log", "list", [ROLE_SUPERADMIN, ROLE_AUDITOR]),
    ]),
    ("System", [
        ("user_list", "Users", "users", [ROLE_SUPERADMIN]),
        ("profile", "My Profile", "user", ALL),
    ]),
]
