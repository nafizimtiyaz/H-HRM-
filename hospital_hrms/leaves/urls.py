from django.urls import include, path

from common.crud import crud_urls
from leaves.views import LeaveTypeCrud, urlpatterns as leave_pages

urlpatterns = [
    path("types/", include(crud_urls(LeaveTypeCrud()))),
] + leave_pages
