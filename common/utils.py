"""Small utilities shared by all HRMS apps."""
import csv
from datetime import date, timedelta

from django.http import HttpResponse

BN_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")


def to_bdt(value):
    """Format a number in BDT with lakh-crore grouping: 1,25,000."""
    try:
        value = int(round(float(value)))
    except (TypeError, ValueError):
        return value
    sign = "-" if value < 0 else ""
    value = abs(value)
    s = str(value)
    if len(s) <= 3:
        return sign + "৳" + s
    last3 = s[-3:]
    rest = s[:-3]
    parts = []
    while len(rest) > 2:
        parts.insert(0, rest[-2:])
        rest = rest[:-2]
    if rest:
        parts.insert(0, rest)
    return sign + "৳" + ",".join(parts) + "," + last3


def to_bn_digits(value):
    return str(value).translate(BN_DIGITS)


def month_options(count=18):
    """Recent months as (first_day, label) for dropdowns, newest first."""
    out = []
    d = date.today().replace(day=1)
    for _ in range(count):
        out.append((d, d.strftime("%b %Y")))
        d = (d - timedelta(days=1)).replace(day=1)
    return out


def days_in_month(year, month):
    import calendar
    return calendar.monthrange(year, month)[1]


def add_days(d, n):
    return d + timedelta(days=n)


def csv_download(filename, header, rows):
    """Build a CSV response that opens directly in Excel."""
    resp = HttpResponse(content_type="text/csv; charset=utf-8-sig")
    resp["Content-Disposition"] = f'attachment; filename="{filename}"'
    writer = csv.writer(resp)
    writer.writerow(header)
    for row in rows:
        writer.writerow(row)
    return resp


def next_employee_code(last_code):
    """EMP-0001 style sequential code."""
    if not last_code or "-" not in last_code:
        return "EMP-0001"
    try:
        return "EMP-%04d" % (int(last_code.split("-")[-1]) + 1)
    except ValueError:
        return "EMP-0001"


def saturday_of_week(day):
    """Saturday that starts the (Sat-Fri) week containing `day`."""
    from datetime import timedelta
    weekday = day.weekday()          # Mon=0 .. Sun=6
    offset = (weekday - 5) % 7       # Sat=5 -> 0
    return day - timedelta(days=offset)


def audit(action, request, obj, detail=""):
    """Append a line to the audit log (who changed what)."""
    from accounts.models import AuditLog
    user = getattr(request, "user", None)
    AuditLog.objects.create(
        user=user if getattr(user, "is_authenticated", False) else None,
        action=action[:200],
        model=obj.__class__.__name__ if obj is not None else "",
        object_repr=str(obj)[:200] if obj is not None else "",
        detail=detail[:500],
        ip=request.META.get("REMOTE_ADDR", "") if request else "",
    )
