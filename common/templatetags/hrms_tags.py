"""Template tags: Bangla/English labels, BDT money, status badges, icons."""
from django import template
from django.urls import reverse, NoReverseMatch

from common.constants import MONTH_NAMES_BN, WEEKDAYS_BN
from common.translations import translate
from common.utils import to_bdt, to_bn_digits

register = template.Library()


@register.simple_tag(takes_context=True)
def t(context, text):
    """{% t "Leave" %} -> Bangla when the session language is bn."""
    lang = context.get("lang", "en")
    return translate(text, lang)


@register.filter
def bdt(value):
    return to_bdt(value)


@register.simple_tag(takes_context=True)
def bn(context, value):
    """Show Bangla numerals when the session language is bn."""
    if context.get("lang") == "bn":
        return to_bn_digits(value)
    return value


@register.simple_tag(takes_context=True)
def month_bn(context, d):
    """Month label in the current language, e.g. July 2026 / জুলাই ২০২৬."""
    if d is None:
        return ""
    if context.get("lang") == "bn":
        num = to_bn_digits(f"{d.day:02d} {MONTH_NAMES_BN[d.month]} {d.year}")
        return num
    return d.strftime("%d %b %Y")


@register.filter
def weekday(d):
    if d is None:
        return ""
    en, _bn = WEEKDAYS_BN[d.weekday()]
    return en


@register.filter
def weekday_bn(d):
    if d is None:
        return ""
    _en, bn_name = WEEKDAYS_BN[d.weekday()]
    return bn_name


BADGE_CLASSES = {
    # done / approved = green, waiting = amber, problem = red (rule 6)
    "approved": "bg-emerald-50 text-emerald-700", "paid": "bg-emerald-50 text-emerald-700",
    "active": "bg-emerald-50 text-emerald-700", "present": "bg-emerald-50 text-emerald-700",
    "joined": "bg-emerald-50 text-emerald-700", "closed": "bg-emerald-50 text-emerald-700",
    "cleared": "bg-emerald-50 text-emerald-700", "accepted": "bg-emerald-50 text-emerald-700",
    "final": "bg-emerald-50 text-emerald-700", "locked": "bg-emerald-50 text-emerald-700",
    "yes": "bg-emerald-50 text-emerald-700",
    "pending": "bg-amber-50 text-amber-700", "waiting": "bg-amber-50 text-amber-700",
    "draft": "bg-slate-100 text-slate-600", "calculated": "bg-sky-50 text-sky-700",
    "shortlisted": "bg-sky-50 text-sky-700", "interviewed": "bg-indigo-50 text-indigo-700",
    "offered": "bg-violet-50 text-violet-700", "applied": "bg-slate-100 text-slate-600",
    "on_leave": "bg-sky-50 text-sky-700", "half_day": "bg-amber-50 text-amber-700",
    "leave": "bg-sky-50 text-sky-700", "holiday": "bg-violet-50 text-violet-700",
    "weekend": "bg-slate-100 text-slate-500", "on_duty": "bg-sky-50 text-sky-700",
    "probation": "bg-amber-50 text-amber-700", "requested": "bg-amber-50 text-amber-700",
    "open": "bg-amber-50 text-amber-700", "open_case": "bg-amber-50 text-amber-700",
    "rejected": "bg-rose-50 text-rose-700", "absent": "bg-rose-50 text-rose-700",
    "terminated": "bg-rose-50 text-rose-700", "suspended": "bg-rose-50 text-rose-700",
    "resigned": "bg-rose-50 text-rose-700", "missed_punch": "bg-rose-50 text-rose-700",
    "expired": "bg-rose-50 text-rose-700", "cancelled": "bg-rose-50 text-rose-700",
    "late": "bg-amber-50 text-amber-700",
}


def _badge_class(value):
    if value is None:
        value = ""
    key = str(value).lower().replace(" ", "_")
    return BADGE_CLASSES.get(key, "bg-slate-100 text-slate-600")


@register.filter(name="badge")
def badge_filter(value):
    """Green/amber/red badge class for a status word (rule 6)."""
    return _badge_class(value)


@register.simple_tag(name="badge")
def badge_tag(value):
    """Same badge logic usable as an inline tag: {% badge emp.status %}."""
    return _badge_class(value)


@register.simple_tag(takes_context=True)
def status_label(context, value):
    key = str(value).lower().replace(" ", "_")
    titles = {
        "on_leave": "On Leave", "half_day": "Half Day", "missed_punch": "Missed Punch",
        "on_duty": "On Duty (Field)", "weekend": "Weekend", "calculated": "Calculated",
        "approved_hr": "HR Approved", "approved_final": "Final Approved",
    }
    text = titles.get(key, str(value).replace("_", " ").capitalize())
    return translate(text, context.get("lang", "en"))


@register.simple_tag
def url(name, *args):
    try:
        return reverse(name, args=args)
    except NoReverseMatch:
        return "#"


@register.filter
def get_item(dictionary, key):
    if dictionary is None:
        return None
    return dictionary.get(key)


@register.filter
def days_until(d):
    from django.utils import timezone
    if d is None:
        return None
    today = timezone.localdate()
    return (d - today).days


ICONS = {
    "grid": '<rect width="7" height="9" x="3" y="3" rx="1"/><rect width="7" height="5" x="14" y="3" rx="1"/><rect width="7" height="9" x="14" y="12" rx="1"/><rect width="7" height="5" x="3" y="16" rx="1"/>',
    "calendar": '<path d="M8 2v4"/><path d="M16 2v4"/><rect width="18" height="18" x="3" y="4" rx="2"/><path d="M3 10h18"/>',
    "users": '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
    "user": '<path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>',
    "clock": '<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>',
    "wallet": '<path d="M19 7V4a1 1 0 0 0-1-1H5a2 2 0 0 0 0 4h15a1 1 0 0 1 1 1v4h-3a2 2 0 0 0 0 4h3a1 1 0 0 0 1-1v-2a1 1 0 0 0-1-1"/><path d="M3 5v14a2 2 0 0 0 2 2h15a1 1 0 0 0 1-1v-4"/>',
    "banknote": '<rect width="20" height="12" x="2" y="6" rx="2"/><circle cx="12" cy="12" r="2"/><path d="M6 12h.01M18 12h.01"/>',
    "chart": '<path d="M13 17V9"/><path d="M18 17V5"/><path d="M3 3v16a2 2 0 0 0 2 2h16"/><path d="M8 17v-3"/>',
    "bell": '<path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0"/>',
    "settings": '<path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z"/><circle cx="12" cy="12" r="3"/>',
    "megaphone": '<path d="m3 11 18-5v12L3 14v-3z"/><path d="M11.6 16.8a3 3 0 1 1-5.8-1.6"/>',
    "shield": '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/><path d="m9 12 2 2 4-4"/>',
    "briefcase": '<path d="M16 20V4a2 2 0 0 0-2-2h-4a2 2 0 0 0-2 2v16"/><rect width="20" height="14" x="2" y="6" rx="2"/>',
    "repeat": '<path d="m17 2 4 4-4 4"/><path d="M3 11v-1a4 4 0 0 1 4-4h14"/><path d="m7 22-4-4 4-4"/><path d="M21 13v1a4 4 0 0 1-4 4H3"/>',
    "pencil": '<path d="M17 3a2.85 2.83 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5Z"/><path d="m15 5 4 4"/>',
    "list": '<line x1="8" x2="21" y1="6" y2="6"/><line x1="8" x2="21" y1="12" y2="12"/><line x1="8" x2="21" y1="18" y2="18"/><line x1="3" x2="3.01" y1="6" y2="6"/><line x1="3" x2="3.01" y1="12" y2="12"/><line x1="3" x2="3.01" y1="18" y2="18"/>',
    "plane": '<path d="M17.8 19.2 16 11l3.5-3.5C21 6 21.5 4 21 3c-1-.5-3 0-4.5 1.5L13 8 4.8 6.2c-.5-.1-.9.1-1.1.5l-.3.5c-.2.5-.1 1 .3 1.3L9 12l-2 3H4l-1 1 3 2 2 3 1-1v-3l3-2 3.5 5.3c.3.4.8.5 1.3.3l.5-.2c.4-.3.6-.7.5-1.2z"/>',
    "building": '<rect width="16" height="20" x="4" y="2" rx="2"/><path d="M9 22v-4h6v4"/><path d="M8 6h.01M16 6h.01M12 6h.01M12 10h.01M12 14h.01M16 10h.01M16 14h.01M8 10h.01M8 14h.01"/>',
    "git-branch": '<line x1="6" x2="6" y1="3" y2="15"/><circle cx="18" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><path d="M18 9a9 9 0 0 1-9 9"/>',
    "badge": '<path d="M3.85 8.62a4 4 0 0 1 4.78-4.77 4 4 0 0 1 6.74 0 4 4 0 0 1 4.78 4.78 4 4 0 0 1 0 6.74 4 4 0 0 1-4.77 4.78 4 4 0 0 1-6.75 0 4 4 0 0 1-4.78-4.77 4 4 0 0 1 0-6.76Z"/><path d="m9 12 2 2 4-4"/>',
    "layers": '<polygon points="12 2 2 7 12 12 22 7 12 2"/><polyline points="2 17 12 22 22 17"/><polyline points="2 12 12 17 22 12"/>',
    "stethoscope": '<path d="M11 2v2"/><path d="M5 2v2"/><path d="M5 3H4a2 2 0 0 0-2 2v4a6 6 0 0 0 12 0V5a2 2 0 0 0-2-2h-1"/><path d="M8 15a6 6 0 0 0 12 0v-3"/><circle cx="20" cy="10" r="2"/>',
    "percent": '<line x1="19" x2="5" y1="5" y2="19"/><circle cx="6.5" cy="6.5" r="2.5"/><circle cx="17.5" cy="17.5" r="2.5"/>',
    "award": '<circle cx="12" cy="8" r="6"/><path d="M15.477 12.89 17 22l-5-3-5 3 1.523-9.11"/>',
    "book": '<path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0 1 0-5H20"/>',
    "alert": '<circle cx="12" cy="12" r="10"/><line x1="12" x2="12" y1="8" y2="12"/><line x1="12" x2="12.01" y1="16" y2="16"/>',
    "message": '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
    "logout": '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><polyline points="16 17 21 12 16 7"/><line x1="21" x2="9" y1="12" y2="12"/>',
    "file": '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/><path d="M14 2v4a2 2 0 0 0 2 2h4"/>',
    "send": '<path d="m22 2-7 20-4-9-9-4Z"/><path d="M22 2 11 13"/>',
    "heart": '<path d="M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.76 0-3 .5-4.5 2-1.5-1.5-2.74-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4.05 3 5.5l7 7Z"/>',
}


@register.simple_tag
def icon(name, cls="h-[18px] w-[18px]"):
    paths = ICONS.get(name, ICONS["grid"])
    return template.Template(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" '
        f'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" '
        f'stroke-linejoin="round" class="{cls}" aria-hidden="true">{paths}</svg>'
    ).render(template.Context())
