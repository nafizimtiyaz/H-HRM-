"""Demo data for a Bangladeshi hospital: LiberalCare Hospital.

Run:  python manage.py seed_demo
Creates staff logins (password hrms1234), the full organization setup,
roster for this week, attendance, leave, payroll, and sample records for
every module so a new hospital can see how the system works.
"""
import random
from datetime import timedelta, datetime

from django.core.management.base import BaseCommand
from django.utils import timezone

from accounts.models import AuditLog, User
from attendance.models import AttendanceRecord
from comms.models import Notice, Notification
from common.constants import ROLE_DEPT_HEAD
from common.utils import saturday_of_week
from employees.models import ChangeRequest, Employee, Licence, Nominee
from leaves.models import LeaveApplication, LeaveBalance, LeaveType
from loans.models import Loan
from organization.models import (
    Branch, CostCentre, Department, Designation, Holiday, Hospital,
    PolicySetting, Shift,
)
from payroll.models import ConsultantVisit, PayrollRun, SalaryStructure, TaxSlab
from payroll.services import calculate_run
from performance.models import (
    Appraisal, Training, TrainingParticipant, TrainingSession,
)
from recruitment.models import Applicant, Interview, JoiningChecklist, Vacancy
from roster.models import DutyAssignment, SwapRequest

PASSWORD = "hrms1234"


class Command(BaseCommand):
    help = "Load demo data for LiberalCare Hospital"

    def handle(self, *args, **options):
        if User.objects.filter(email="admin@hrms.local").exists():
            self.stdout.write(self.style.WARNING("Demo data already loaded. Skipping."))
            return
        random.seed(42)
        today = timezone.localdate()
        self._org_setup(today)
        self._shifts()
        self._leave_types()
        self._tax_slabs()
        self._people(today)
        self._roster_and_attendance(today)
        self._leave_demo(today)
        self._payroll_demo(today)
        self._extras(today)
        self._letters()
        self._recruitment_demo(today)
        self._growth_demo(today)
        self.stdout.write(self.style.SUCCESS("Demo data loaded. Logins use password: " + PASSWORD))

    # ---------------------------------------------------------- setup
    def _org_setup(self, today):
        Hospital.objects.create(
            name="LiberalCare Hospital", name_bn="লিবারেলকেয়ার হাসপাতাল",
            hospital_type="private", address="12/B Green Road, Dhaka 1205",
            phone="01711000000", email="info@liberalcare.example",
            bin_no="BIN-1234567-0101",
            letter_footer="LiberalCare Hospital · Dhaka · www.liberalcare.example")
        Branch.objects.create(name="Main Campus", name_bn="মূল শাখা", address="Green Road, Dhaka")
        cc = CostCentre.objects.create(code="CC-OPD", name="OPD & Diagnostics")
        self.depts = {}
        for name, name_bn, code in [
            ("ICU", "আইসিইউ", "ICU"), ("Emergency", "ইমার্জেন্সি", "EMG"),
            ("OPD", "বহির্বিভাগ", "OPD"), ("Inpatient Ward", "ভর্তি বিভাগ", "IPD"),
            ("Operation Theatre", "অপারেশন থিয়েটার", "OT"), ("Laboratory", "পরীক্ষাগার", "LAB"),
            ("Radiology", "রেডিওলজি", "RAD"), ("Pharmacy", "ফার্মেসি", "PHR"),
            ("Admin & HR", "প্রশাসন ও এইচআর", "ADM"), ("Housekeeping", "পরিচ্ছন্নতা", "HSK"),
        ]:
            self.depts[code] = Department.objects.create(
                name=name, name_bn=name_bn, code=code, cost_centre=cc,
                weekend_days="4" if code in ("ADM", "HSK") else "")
        self.desigs = {}
        for name, name_bn, cat, rank in [
            ("Consultant", "কনসালট্যান্ট", "doctor", 1),
            ("Registrar", "রেজিস্ট্রার", "doctor", 2),
            ("Medical Officer", "মেডিকেল অফিসার", "doctor", 3),
            ("Matron", "মেট্রন", "nurse", 4),
            ("Senior Staff Nurse", "সিনিয়র স্টাফ নার্স", "nurse", 5),
            ("Staff Nurse", "স্টাফ নার্স", "nurse", 6),
            ("Technologist", "টেকনোলজিস্ট", "technologist", 7),
            ("HR Officer", "এইচআর অফিসার", "admin", 8),
            ("Accountant", "হিসাবরক্ষক", "admin", 9),
            ("Ward Boy", "ওয়ার্ড বয়", "support", 20),
            ("Aya", "আয়া", "support", 21),
        ]:
            self.desigs[name] = Designation.objects.create(name=name, name_bn=name_bn, category=cat, rank=rank)
        for d in (datetime.strptime(s, "%Y-%m-%d").date() for s in
                  ["2026-12-16", "2026-12-25", "2027-02-21", "2027-03-17", "2027-03-26",
                   "2027-05-01", "2027-03-20", "2027-03-21"]):
            Holiday.objects.get_or_create(
                date=d, defaults={"name": "Government holiday", "name_bn": "সরকারি ছুটি"})

    def _shifts(self):
        self.shifts = {}
        for name, name_bn, code, color, s, e, allowance in [
            ("Morning", "সকাল", "M", "teal", "08:00", "14:00", 0),
            ("Evening", "বিকাল", "E", "sky", "14:00", "20:00", 0),
            ("Night", "রাত", "N", "violet", "20:00", "08:00", 200),
            ("Long Duty", "লম্বা ডিউটি", "L", "amber", "08:00", "20:00", 0),
            ("On-call", "অন-কল", "OC", "slate", "18:00", "08:00", 100),
        ]:
            from datetime import time
            self.shifts[code] = Shift.objects.create(
                name=name, name_bn=name_bn, code=code, color=color,
                start_time=time.fromisoformat(s), end_time=time.fromisoformat(e),
                allowance_amount=allowance, is_on_call=(code == "OC"))

    def _leave_types(self):
        self.leave_types = {}
        for name, name_bn, code, days, paid, doc in [
            ("Casual Leave", "ক্যাজুয়াল ছুটি", "casual", 20, True, False),
            ("Sick Leave", "অসুস্থতার ছুটি", "sick", 14, True, True),
            ("Annual / Earned Leave", "বার্ষিক ছুটি", "annual", 20, True, False),
            ("Festival Leave", "উৎসবের ছুটি", "festival", 2, True, False),
            ("Maternity Leave", "মাতৃত্বকালীন ছুটি", "maternity", 180, True, False),
            ("Paternity Leave", "পিতৃত্বকালীন ছুটি", "paternity", 14, True, False),
            ("Study Leave", "স্টাডি লিভ", "study", 0, True, False),
            ("Unpaid Leave", "বেতনহীন ছুটি", "unpaid", 0, False, False),
            ("Compensatory Off", "কম্পেনসেটরি ছুটি", "comp_off", 0, True, False),
            ("Hajj Leave", "হজ ছুটি", "hajj", 0, False, False),
        ]:
            self.leave_types[code] = LeaveType.objects.create(
                name=name, name_bn=name_bn, code=code, default_days=days,
                paid=paid, requires_document=doc,
                applicable_to="permanent,probation,contract,part_time" if code != "comp_off"
                else "permanent,probation,contract,part_time,intern")

    def _tax_slabs(self):
        for frm, to, rate in [(0, 100000, 5), (100000, 300000, 10),
                              (300000, 400000, 15), (400000, 500000, 20),
                              (500000, None, 22.5)]:
            TaxSlab.objects.create(fiscal_label="FY 2026-27", from_amount=frm,
                                   to_amount=to, rate_pct=rate)

    # ---------------------------------------------------------- people
    def _person(self, code, name_en, name_bn, dept_code, desig, etype,
                basic, phone, role=None, email=None, joining=None, gender="female",
                licence=None, salary_method="bank", fee=0):
        today = timezone.localdate()
        emp = Employee.objects.create(
            employee_code=code, name_en=name_en, name_bn=name_bn,
            department=self.depts[dept_code], designation=self.desigs[desig],
            employment_type=etype, joining_date=joining, phone=phone,
            gender=gender, blood_group=random.choice(["A+", "B+", "O+"]),
            basic_salary=basic, salary_method=salary_method,
            bank_name="DBBL" if salary_method == "bank" else "",
            bank_account=f"1041{random.randint(10000000, 99999999)}" if salary_method == "bank" else "",
            wallet_number=phone if salary_method in ("bkash", "nagad") else "",
            visiting_fee_rate=fee,
            nid=f"199{random.randint(1000000000, 9999999999)}",
            present_address="Dhaka", emergency_name="Family member",
            emergency_phone="017" + str(random.randint(10000000, 99999999)),
        )
        if licence:
            kind, number, days = licence
            Licence.objects.create(
                employee=emp, reg_type=kind, number=number,
                issue_date=joining, expiry_date=today + timedelta(days=days),
                specialty=desig)
        Nominee.objects.create(employee=emp, name="Spouse", relation="Spouse",
                               phone=emp.emergency_phone, is_nominee=True)
        if role:
            user = User.objects.create_user(
                email=email, password=PASSWORD, full_name=name_en,
                role=role, phone=phone,
                department=self.depts[dept_code] if role in ("dept_head",) else None)
            user.employee = emp
            user.save()
            emp.user_account = user
            emp.save()
        return emp

    def _people(self, today):
        users = []
        User.objects.create_superuser("admin@hrms.local", "admin123", full_name="Mahmud Hasan (IT)")
        self.hr_mgr = User.objects.create_user("hr@hrms.local", PASSWORD, full_name="Nasrin Akter", role="hr_manager")
        User.objects.create_user("hro@hrms.local", PASSWORD, full_name="Tanvir Ahmed", role="hr_officer")
        User.objects.create_user("pay@hrms.local", PASSWORD, full_name="Rafiqul Islam", role="payroll")
        User.objects.create_user("md@hrms.local", PASSWORD, full_name="Anwar Hossain", role="management")
        User.objects.create_user("audit@hrms.local", PASSWORD, full_name="Golam Rabbani", role="auditor")
        self.e_matron = self._person(
            "EMP-0001", "Salma Khatum", "সালমা খাতুন", "IPD", "Matron", "permanent",
            32000, "01711000001", role="dept_head", email="matron@hrms.local",
            joining=today - timedelta(days=2200))
        self.depts["IPD"].head = self.e_matron
        self.depts["IPD"].save()
        self.e_nurse = self._person(
            "EMP-0002", "Ruma Begum", "রুমা বেগুম", "IPD", "Senior Staff Nurse", "permanent",
            21000, "01711000002", role="employee", email="nurse@hrms.local",
            joining=today - timedelta(days=1100), licence=("BNMC", "BNMC-56789", 60))
        self.e_doctor = self._person(
            "EMP-0003", "Kamrul Hasan", "কামরুল হাসান", "EMG", "Medical Officer", "permanent",
            45000, "01711000003", role="employee", email="doctor@hrms.local", gender="male",
            joining=today - timedelta(days=700), licence=("BMDC", "A-54321", 400))
        self.e_icu_nurse = self._person(
            "EMP-0004", "Nazma Akter", "নাজমা আক্তার", "ICU", "Senior Staff Nurse", "permanent",
            23000, "01711000004", joining=today - timedelta(days=900),
            licence=("BNMC", "BNMC-45678", 25))
        self.e_consultant = self._person(
            "EMP-0005", "Farhana Yasmin", "ফারহানা ইয়াসমিন", "ICU", "Consultant", "permanent",
            90000, "01711000005", joining=today - timedelta(days=3000),
            licence=("BMDC", "A-11223", 800))
        self.e_visiting = self._person(
            "EMP-0006", "Rahim Uddin", "রহিম উদ্দিন", "OPD", "Consultant", "visiting",
            0, "01711000006", gender="male", salary_method="bkash", fee=800,
            joining=today - timedelta(days=400), licence=("BMDC", "A-99001", 300))
        self.e_lab = self._person(
            "EMP-0007", "Shahin Alam", "শাহিন আলম", "LAB", "Technologist", "permanent",
            18000, "01711000007", gender="male", joining=today - timedelta(days=1300),
            licence=("Pharmacy Council", "PC-7788", 500))
        self.e_aya = self._person(
            "EMP-0008", "Jahanara Begum", "জাহানারা বেগুম", "IPD", "Aya", "permanent",
            12000, "01711000008", joining=today - timedelta(days=500))
        self.e_wardboy = self._person(
            "EMP-0009", "Rafiq Miah", "রফিক মিয়া", "HSK", "Ward Boy", "outsourced",
            0, "01711000009", gender="male", joining=today - timedelta(days=300))
        Employee.objects.filter(pk=self.e_wardboy.pk).update(agency_name="CleanCo Services")
        self.e_hro = self._person(
            "EMP-0010", "Tanvir Ahmed", "তানভীর আহমেদ", "ADM", "HR Officer", "permanent",
            25000, "01711000010", gender="male", joining=today - timedelta(days=1500))
        for emp in (self.e_matron, self.e_nurse, self.e_icu_nurse, self.e_doctor, self.e_lab, self.e_aya):
            SalaryStructure.objects.create(
                employee=emp, effective_from=emp.joining_date, basic=emp.basic_salary,
                house_rent=emp.basic_salary * 40 / 100, medical=emp.basic_salary * 10 / 100,
                conveyance=1500)
        self.people = [self.e_matron, self.e_nurse, self.e_doctor, self.e_icu_nurse,
                       self.e_consultant, self.e_lab, self.e_aya, self.e_hro]
        LeaveBalance.allocate_for(self.e_nurse, self.leave_types["casual"], today.year)
        for lt in ("sick", "annual", "festival"):
            LeaveBalance.allocate_for(self.e_nurse, self.leave_types[lt], today.year)
        for emp in self.people:
            for lt in ("casual", "sick", "annual", "festival"):
                LeaveBalance.allocate_for(emp, self.leave_types[lt], today.year)

    # ---------------------------------------------------------- roster + attendance
    def _roster_and_attendance(self, today):
        sat = saturday_of_week(today)
        pattern = ["M", "E", "N", "M", "E", "N", "M"]
        team = [self.e_nurse, self.e_icu_nurse, self.e_doctor, self.e_matron, self.e_aya]
        for week_offset in (0, 1):
            for i, emp in enumerate(team):
                for day_i in range(7):
                    d = sat + timedelta(days=7 * week_offset + day_i)
                    code = pattern[(i + day_i + week_offset) % len(pattern)]
                    if week_offset == 1 and day_i > 3:
                        continue  # next week partially planned
                    DutyAssignment.objects.get_or_create(
                        employee=emp, date=d, shift=self.shifts[code],
                        defaults={"published": week_offset == 0,
                                  "published_at": timezone.now() if week_offset == 0 else None})
        # attendance for the last 7 days from the roster
        for day_i in range(7):
            d = today - timedelta(days=6 - day_i)
            for duty in DutyAssignment.objects.filter(date=d):
                shift = duty.shift
                start_dt = datetime.combine(d, shift.start_time)
                end_dt = datetime.combine(d, shift.end_time)
                if shift.crosses_midnight:
                    end_dt += timedelta(days=1)
                roll = random.random()
                if roll < 0.08:
                    AttendanceRecord.objects.create(
                        employee=duty.employee, date=d, shift=shift,
                        status="absent", source="biometric")
                    continue
                late_min = random.choice([0, 0, 0, 8, 25]) if day_i else 0
                ot_min = random.choice([0, 0, 30, 60]) if shift.code != "OC" else 0
                def aware(base, minutes):
                    from datetime import timedelta as td
                    return timezone.make_aware(base + td(minutes=minutes))
                AttendanceRecord.objects.create(
                    employee=duty.employee, date=d, shift=shift,
                    check_in=aware(start_dt, late_min),
                    check_out=aware(end_dt, ot_min if ot_min else random.choice([0, -10])),
                    late_minutes=max(0, late_min - 10), overtime_minutes=ot_min,
                    status="late" if late_min > 20 else "present",
                    source="biometric")
        SwapRequest.objects.create(
            requester=self.e_nurse,
            assignment=DutyAssignment.objects.filter(employee=self.e_nurse).order_by("-date").first(),
            to_employee=self.e_icu_nurse, reason="Family matter")

    # ---------------------------------------------------------- leave
    def _leave_demo(self, today):
        LeaveApplication.objects.create(
            employee=self.e_nurse, leave_type=self.leave_types["sick"],
            from_date=today + timedelta(days=2), to_date=today + timedelta(days=3),
            reason="Fever, doctor advised rest")
        app = LeaveApplication.objects.create(
            employee=self.e_icu_nurse, leave_type=self.leave_types["casual"],
            from_date=today + timedelta(days=5), to_date=today + timedelta(days=5),
            reason="Personal work")
        app.approve_head(self.hr_mgr, "OK")
        past = LeaveApplication.objects.create(
            employee=self.e_aya, leave_type=self.leave_types["casual"],
            from_date=today - timedelta(days=20), to_date=today - timedelta(days=19),
            reason="Village home visit")
        past.approve_head(self.hr_mgr)
        past.approve_hr(self.hr_mgr, "Done")
        ChangeRequest.objects.create(
            employee=self.e_nurse, field="phone", new_value="01811234567",
            reason="Changed my mobile number")

    # ---------------------------------------------------------- payroll
    def _payroll_demo(self, today):
        run = PayrollRun.objects.create(
            month=(today.replace(day=1) - timedelta(days=1)).replace(day=1),
            include_bonus=False)
        run._current_user = self.hr_mgr
        calculate_run(run)
        PayrollRun.objects.create(
            month=today.replace(day=1), include_bonus=True, bonus_multiplier=1,
            status="draft")
        for i in range(4):
            ConsultantVisit.objects.create(
                employee=self.e_visiting, date=today - timedelta(days=i + 1),
                visits=random.randint(2, 6), rate=800)
        loan = Loan.objects.create(
            employee=self.e_nurse, kind="loan", amount=20000, instalment_amount=2000,
            start_month=today.replace(day=1), reason="Home repair",
            status="active", approved_by=self.hr_mgr)
        loan.approve(self.hr_mgr)
        Loan.objects.create(
            employee=self.e_hro, kind="advance", amount=10000, instalment_amount=5000,
            start_month=(today.replace(day=28) + timedelta(days=8)).replace(day=1),
            reason="Festival advance")

    # ---------------------------------------------------------- extras
    def _extras(self, today):
        Notice.objects.create(
            title="Fire safety drill on Thursday", title_bn="বৃহস্পতিবার ফায়ার ড্রিল",
            body="All staff must join the fire safety drill at 3 PM in the lobby.",
            body_bn="সব কর্মচারীকে বিকাল ৩টায় লবিতে ফায়ার ড্রিলে যোগ দিতে হবে।",
            pinned=True, posted_by=self.hr_mgr)
        Notice.objects.create(
            title="Payslip for this month", title_bn="এই মাসের বেতন স্লিপ",
            body="Payslips are available in the app after payroll approval.",
            body_bn="বেতন অনুমোদনের পর অ্যাপে বেতন স্লিপ দেখা যাবে।",
            department=self.depts["IPD"], posted_by=self.hr_mgr)
        Notification.push(User.objects.get(email="nurse@hrms.local"), "welcome",
                          "Welcome to LiberalCare HRMS. Your duty and leave are in this app.",
                          "/roster/my/")
        Notification.push(self.hr_mgr, "licence",
                          "Licence of Nazma Akter expires within 30 days.",
                          "/employees/licences/")
        from lifecycle.models import ClearanceItem, DisciplineCase, Grievance, Resignation
        DisciplineCase.objects.create(
            employee=self.e_wardboy, case_type="verbal", date=today - timedelta(days=30),
            description="Late on evening duty three times in a week.",
            decision="Verbal warning given; improvement noted.",
            status="closed", created_by=self.hr_mgr)
        g = Grievance.objects.create(
            employee=self.e_aya, subject="Night duty food",
            details="No food arrangement on night shift in IPD.")
        g.status = "reviewing"
        g.save()
        res = Resignation.objects.create(
            employee=self.e_wardboy, resignation_date=today - timedelta(days=10),
            notice_start=today - timedelta(days=10),
            last_working_day=today + timedelta(days=20), reason="Moving to village")
        res.status = "accepted"
        res.accepted_by = self.hr_mgr
        res.save()
        for dept, _label in ClearanceItem.DEPTS:
            ClearanceItem.objects.get_or_create(resignation=res, department=dept)

    def _letters(self):
        from lifecycle.models import Letter, LetterTemplate
        tpl_en = LetterTemplate.objects.create(
            code="appointment", title="Appointment Letter", language="en",
            body="""Dear {{employee_name}},

We are pleased to appoint you as {{designation}} of the {{department}} department at {{hospital_name}}, effective {{joining_date}}. Your employee code is {{employee_code}}.

Your monthly basic salary is BDT {{salary}} plus applicable allowances as per hospital policy. You will serve a probation period as per policy before confirmation.

Welcome to the LiberalCare family.

HR Department
{{hospital_name}}""")
        tpl_bn = LetterTemplate.objects.create(
            code="appointment_bn", title="নিয়োগপত্র", title_bn="নিয়োগপত্র", language="bn",
            body="""প্রিয় {{employee_name_bn}},

আমরা আনন্দের সাথে জানাচ্ছি যে আপনি {{hospital_name}}-এর {{department}} বিভাগে {{designation}} হিসেবে {{joining_date}} তারিখ থেকে যোগদান করছেন। আপনার কর্মচারী কোড {{employee_code}}।

আপনার মাসিক মূল বেতন {{salary}} টাকা এবং প্রযোজ্য ভাতাদি হাসপাতালের নীতিমালা অনুযায়ী প্রদান করা হবে।

স্বাগতম।

এইচআর বিভাগ
{{hospital_name}}""")
        LetterTemplate.objects.create(
            code="experience", title="Experience Certificate", language="en",
            body="""To whom it may concern,

This is to certify that {{employee_name}} (Employee code {{employee_code}}) worked at {{hospital_name}} as {{designation}} in the {{department}} department from {{joining_date}} until the date of release. Their conduct and performance were satisfactory.

We wish them success.
HR Department, {{hospital_name}}""")
        LetterTemplate.objects.create(
            code="salary_certificate", title="Salary Certificate", language="en",
            body="""This is to certify that {{employee_name}} ({{employee_code}}), {{designation}} of {{department}}, draws a monthly basic salary of BDT {{salary}} at {{hospital_name}} as of {{today}}.

Issued on request for official purposes.
HR Department""")
        Letter.objects.create(
            template=tpl_en, employee=self.e_nurse,
            body=tpl_en.body.replace("{{employee_name}}", self.e_nurse.name_en)
            .replace("{{designation}}", "Senior Staff Nurse")
            .replace("{{department}}", "Inpatient Ward")
            .replace("{{hospital_name}}", "LiberalCare Hospital")
            .replace("{{joining_date}}", str(self.e_nurse.joining_date))
            .replace("{{employee_code}}", self.e_nurse.employee_code)
            .replace("{{salary}}", str(self.e_nurse.basic_salary)),
            issued_by=self.hr_mgr)

    def _recruitment_demo(self, today):
        vac = Vacancy.objects.create(
            department=self.depts["IPD"], designation=self.desigs["Staff Nurse"],
            headcount=3, reason="Ward expansion", opened_by=self.hr_mgr,
            approved_by=self.hr_mgr, status="open")
        a1 = Applicant.objects.create(
            vacancy=vac, name="Mita Rani Das", phone="01812000001",
            email="mita@example.com", expected_salary=18000, status="shortlisted")
        a2 = Applicant.objects.create(
            vacancy=vac, name="Shirin Sultana", phone="01812000002",
            email="shirin@example.com", expected_salary=20000, status="interviewed")
        a3 = Applicant.objects.create(
            vacancy=vac, name="Nargis Parvin", phone="01812000003", status="applied")
        Interview.objects.create(
            applicant=a2, date=timezone.now() + timedelta(days=2),
            panel="Matron, HR Manager", score=8, recommendation="hire")
        JoiningChecklist.objects.create(employee=self.e_hro,
                                        documents=True, id_card=True, login=True)

    def _growth_demo(self, today):
        infection = Training.objects.create(
            title="Infection Control Basic", category="infection control",
            mandatory=True, validity_months=12, cme_points=2)
        bls = Training.objects.create(
            title="BLS for Healthcare Providers", category="BLS",
            mandatory=True, validity_months=24, cme_points=4)
        s1 = TrainingSession.objects.create(
            training=infection, date=today - timedelta(days=10),
            trainer="Dr. Farhana Yasmin", location="Training room, 3rd floor")
        s2 = TrainingSession.objects.create(
            training=bls, date=today + timedelta(days=15),
            trainer="Dr. Kamrul Hasan", location="Auditorium")
        for emp in (self.e_nurse, self.e_icu_nurse, self.e_aya):
            TrainingParticipant.objects.create(
                session=s1, employee=emp, attended=True)
        p = TrainingParticipant.objects.get(session=s1, employee=self.e_nurse)
        p.expires_on = today + timedelta(days=350)
        p.save(update_fields=["expires_on"])
        Appraisal.objects.create(
            employee=self.e_nurse, kind="yearly", period=str(today.year - 1),
            reviewer=self.hr_mgr, self_rating=4, manager_rating=4,
            strengths="Punctual, caring with patients",
            improvements="Can join ACLS training",
            result="increment", increment_pct=5, status="final")
        Appraisal.objects.create(
            employee=self.e_lab, kind="probation",
            period="Probation review", self_rating=4,
            result="confirm", status="draft")
