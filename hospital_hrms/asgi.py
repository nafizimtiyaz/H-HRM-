ASGI config for the Hospital HRMS project.
"""
import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "hospital_hrms.settings")

application = get_asgi_application()
