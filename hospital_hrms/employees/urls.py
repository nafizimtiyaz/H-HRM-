from django.urls import include, path

from common.crud import crud_urls
from employees.views import (
    licence_cfg, nominee_cfg, urlpatterns as employee_pages, workhistory_cfg,
)

urlpatterns = [
    path("licences/", include(crud_urls(licence_cfg))),
    path("nominees/", include(crud_urls(nominee_cfg))),
    path("history/", include(crud_urls(workhistory_cfg))),
] + employee_pages
