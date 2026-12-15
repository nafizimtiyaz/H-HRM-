from django.shortcuts import redirect
from django.urls import include, path

from common.crud import crud_urls
from organization.views import (
    branch_cfg, costcentre_cfg, department_cfg, designation_cfg,
    holiday_cfg, shift_cfg, urlpatterns as org_pages,
)

urlpatterns = [
    path("", lambda r: redirect("org_setup")),
    path("branch/", include(crud_urls(branch_cfg))),
    path("department/", include(crud_urls(department_cfg))),
    path("designation/", include(crud_urls(designation_cfg))),
    path("shift/", include(crud_urls(shift_cfg))),
    path("holiday/", include(crud_urls(holiday_cfg))),
    path("costcentre/", include(crud_urls(costcentre_cfg))),
] + org_pages
