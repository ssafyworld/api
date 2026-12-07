from django.urls import path

from apps.users.views import (
    AppearanceView,
    CsrfView,
    LoginView,
    LogoutView,
    MattermostCodeView,
    MeView,
    NicknameView,
    SignupView,
)

urlpatterns = [
    path("csrf/", CsrfView.as_view(), name="auth-csrf"),
    path("mattermost/code/", MattermostCodeView.as_view(), name="auth-mattermost-code"),
    path("signup/", SignupView.as_view(), name="auth-signup"),
    path("login/", LoginView.as_view(), name="auth-login"),
    path("logout/", LogoutView.as_view(), name="auth-logout"),
    path("me/", MeView.as_view(), name="auth-me"),
    path("me/nickname/", NicknameView.as_view(), name="auth-nickname"),
    path("me/appearance/", AppearanceView.as_view(), name="auth-appearance"),
]
