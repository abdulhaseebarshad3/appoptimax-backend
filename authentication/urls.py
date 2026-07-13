from django.urls import path
from rest_framework_simplejwt.views import TokenVerifyView, TokenRefreshView
# from django_rest_passwordreset.views import reset_password_request_token, reset_password_confirm
from .views import (
    RegisterView, LoginView, LogoutView, VerifyEmailView,
    ForgotPasswordView, ResetPasswordView, MeView
)

urlpatterns = [
    path('register/', RegisterView.as_view(), name='auth-register'),
    path('login/', LoginView.as_view(), name='auth-login'),
    path('logout/', LogoutView.as_view(), name='auth-logout'),
    path('verify-email/', VerifyEmailView.as_view(), name='auth-verify-email'),

    # Password Reset
    path('forgot-password/', ForgotPasswordView.as_view(), name='auth-forgot'),
    path('reset-password/', ResetPasswordView.as_view(), name='auth-reset'),

    # Standard JWT helpers
    path('token/refresh/', TokenRefreshView.as_view(), name='token-refresh'),
    path('token/verify/',  TokenVerifyView.as_view(),  name='token-verify'),

    # Auth check
    path('me/', MeView.as_view(), name='auth-me'),
]