from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy
from . import web_views as web

urlpatterns = [
    path('', web.home, name='home'),
    path('login/', web.sign_in, name='customer-login'),
    path('register/', web.register, name='customer-register'),
    path('clinic/login/', web.sign_in, {'team': True}, name='team-login'),
    path('logout/', web.sign_out, name='logout'),
    path('account/', web.customer_dashboard, name='customer-dashboard'),
    path('clinic/', web.clinic_dashboard, name='clinic-dashboard'),
    path('forgot-password/', auth_views.PasswordResetView.as_view(template_name='clinic/auth.html', email_template_name='clinic/reset_link_email.txt', success_url=reverse_lazy('password-reset-done'), extra_context={'title':'Forgot your password?', 'subtitle':'Enter your email to receive a reset link.', 'submit_label':'Send reset link'}), name='password-reset'),
    path('forgot-password/sent/', auth_views.PasswordResetDoneView.as_view(template_name='clinic/auth.html', extra_context={'title':'Check your email', 'subtitle':'If an active account matches that email, a password reset link has been sent.'}), name='password-reset-done'),
    path('reset-password/<uidb64>/<token>/', web.ResetPasswordView.as_view(template_name='clinic/auth.html', success_url=reverse_lazy('password-reset-complete'), extra_context={'title':'Choose a new password', 'submit_label':'Save new password', 'mode':'reset'}), name='password_reset_confirm'),
    path('reset-password/complete/', auth_views.PasswordResetCompleteView.as_view(template_name='clinic/auth.html', extra_context={'title':'Password updated', 'subtitle':'You can now sign in using your new password.'}), name='password-reset-complete'),
]
