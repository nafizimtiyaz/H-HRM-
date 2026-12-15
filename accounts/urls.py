from django.urls import path

from accounts import views

urlpatterns = [
    path("login/", views.LoginView.as_view(), name="login"),
    path("logout/", views.LogoutView.as_view(), name="logout"),
    path("lang/<str:lang>/", views.SetLanguageView.as_view(), name="set_lang"),
    path("profile/", views.ProfileView.as_view(), name="profile"),
    path("users/", views.UserListView.as_view(), name="user_list"),
    path("users/add/", views.UserEditView.as_view(), name="user_add"),
    path("users/<int:pk>/", views.UserEditView.as_view(), name="user_edit"),
    path("audit/", views.AuditListView.as_view(), name="audit_list"),
]
