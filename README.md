# LiberalCare Hospital HRMS (Django)

A complete, lightweight Human Resource Management System for Bangladeshi
hospitals, built with **server-rendered Django (no Django REST Framework)**.
It follows the "Hospital HRMS Functional Documentation": organization setup,
360° employee master, duty roster, attendance, leave, payroll, self-service
and the growth modules.

## What is inside (modules)

| Area | Screens |
|---|---|
| Organization setup | hospital, branches, departments (weekend + min staff per dept), designations & grades, shifts with colour + allowance, holiday calendar, HR policy settings (leave/PF/bonus/tax values editable by HR), guided setup checklist |
| Employee master | 360° profile with tabs (Personal / Job / Documents / Pay / History), profile completeness bar, BMDC/BNMC licences with 90/30/expired alert board, document vault, family & nominee, work history, CSV import (Excel), CSV export, employee change requests |
| Duty roster | weekly Sat–Fri grid, **paint mode** (pick shift → click cells), double/triple duty, 2–7 days-together entry, copy last week, coverage row with red zeros, safety warnings (leave clash, >2 shifts, max consecutive days), one-click publish + notifications, print view, shift swap requests |
| Attendance | daily board (roster vs attendance, exceptions first), records with filters, manual entry kept in audit log, missed-punch correction workflow, overtime minutes, biometric CSV import, punch API endpoint for devices (`POST /attendance/api/punch/` with `employee_code` + `timestamp`) |
| Leave | configurable leave types, yearly balances by employment type, 4-field apply form with balance display and department-shortage warning, dept-head → HR approval chain, calendar, leave-year opening with carry-forward |
| Payroll | salary structures (auto from basic using policy %), 5-step wizard (attendance locked → review → calculate → HR approve → final approve → pay & lock), payslips in Bangla/English (print), diff vs last month, festival (Eid) bonus, PF, TDS via editable tax slabs, bank advice / bKash / Nagad / cash CSV files, salary sheet |
| Money | loans & salary advances with automatic monthly instalment deduction and "no second loan" rule, visiting-consultant per-visit fee register + monthly sheet |
| People growth | recruitment board (Applied → … → Joined) with joining checklist, appraisals & probation reviews, trainings & sessions with attendance, certificates with auto expiry, CME points board |
| Lifecycle | discipline cases (immutable), grievance box with confidential flag, resignation → clearance → final settlement → close (login disabled), letter templates in Bangla & English with auto-fill and print |
| Communication | notice board with read receipts, in-app notifications (bell), bulk message to a department (SMS-gateway ready log) |
| Insight | role dashboards (HR, department head, payroll, management, employee), 10 ready reports as CSV buttons (muster roll, attendance sheet, leave register, salary sheet, bank advice, PF, tax, bonus, headcount, licence expiry) |
| Security | role-based menus (nurse never sees payroll), department scoping for heads, audit log of every change, payslip privacy |

## Quick start

```bash
cd hospital_hrms
python -m venv .venv && source .venv/bin/activate     # optional
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo          # loads LiberalCare Hospital demo data
python manage.py runserver
```

Open http://127.0.0.1:8000/ — you land on the login page.

### Demo logins (password `hrms1234`, admin uses `admin123`)

| Email | Role |
|---|---|
| admin@hrms.local | Super Admin |
| hr@hrms.local | HR Manager |
| hro@hrms.local | HR Officer |
| pay@hrms.local | Payroll / Accounts |
| matron@hrms.local | Department Head (Inpatient Ward) |
| nurse@hrms.local | Employee (Senior Staff Nurse) |
| doctor@hrms.local | Employee (Medical Officer) |
| md@hrms.local | Management / MD |
| audit@hrms.local | Auditor |

## Go-live for a real hospital (no demo data)

```bash
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Then follow the **Setup checklist** (Organization → Setup): hospital info →
branches → departments → designations → shifts → holidays → policy values →
import employees from CSV. Recommended order from the documentation is the
same. Confirm every labour-law number in *Policy Settings* with the
hospital's legal adviser — the shipped values are configurable defaults
based on common practice under the Bangladesh Labour Act 2006 (and
amendments), not legal advice.

### Employee CSV import columns

`code, name, name_bn, department, designation, employment_type, joining_date, phone, nid, basic_salary`

- `department` must match an existing department name exactly.
- `joining_date` format `YYYY-MM-DD`. In Excel: *File → Save As → CSV UTF-8*.

## Design notes

- **Bangla / English** switch on every page (top-right, EN | বাংলা). Words
  are translated through `common/translations.py` — a developer (or HR with
  help) can append more words any time; missing words simply stay English.
- **Mobile first**: built with the Liberalsoft Tailwind design (teal/slate,
  rounded cards). Tables scroll inside their own card on phones, the sidebar
  becomes a drawer, and the employee home is six large buttons.
- **Lightweight**: SQLite by default (change `DATABASES` in
  `hospital_hrms/settings.py` for PostgreSQL later), only Django + Pillow in
  requirements, no JS framework — one small `static/shell.js`.
- **Time zone** Asia/Dhaka, fiscal year July–June, money formatted
  ৳1,25,000 (lakh-crore), phone format 01XXXXXXXXX.

## Production checklist

1. `DEBUG = False`, set `ALLOWED_HOSTS`, a strong `SECRET_KEY`.
2. Serve with gunicorn/uwsgi behind nginx; collect static files
   (`python manage.py collectstatic`).
3. Schedule database backups (and test a restore).
4. Point biometric devices at `POST /attendance/api/punch/`
   (`employee_code`, `timestamp` ISO, optional `device_id`, `location`) —
   add device authentication in `attendance/views.py::punch_api` before
   exposing it publicly.
5. Connect an SMS gateway inside `comms/views.py::BulkMessageView` (marked
   in code) for SMS delivery.
