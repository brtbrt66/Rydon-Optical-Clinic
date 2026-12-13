from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy
from . import web_views as web
from . import appointment_views as appointments
from . import customer_views as customers
from . import catalog_views as catalog

urlpatterns = [
    path('eyewear/', catalog.catalog, name='public-catalog'),
    path('clinic/products/', catalog.products, name='catalog-products'),
    path('clinic/products/add/', catalog.product_edit, name='catalog-product-add'),
    path('clinic/products/<int:pk>/edit/', catalog.product_edit, name='catalog-product-edit'),
    path('clinic/products/<int:pk>/state/', catalog.archive, {'kind':'product'}, name='catalog-product-state'),
    path('clinic/products/<int:pk>/stock/', catalog.stock, name='catalog-stock'),
    path('clinic/categories/', catalog.categories, name='catalog-categories'),
    path('clinic/categories/options/', catalog.category_options, name='catalog-category-options'),
    path('clinic/categories/add/', catalog.category_edit, name='catalog-category-add'),
    path('clinic/categories/<int:pk>/edit/', catalog.category_edit, name='catalog-category-edit'),
    path('clinic/categories/<int:pk>/state/', catalog.archive, {'kind':'category'}, name='catalog-category-state'),
    path('clinic/customers/', customers.customer_list, name='customer-list'),
    path('clinic/customers/add/', customers.customer_create, name='customer-create'),
    path('clinic/customers/<int:pk>/', customers.customer_detail, name='customer-detail'),
    path('clinic/customers/<int:pk>/edit/', customers.customer_edit, name='customer-edit'),
    path('clinic/customers/<int:pk>/state/', customers.customer_state, name='customer-state'),
    path('account/profile/', customers.my_profile, name='my-profile'),
    path('account/profile/edit/', customers.my_profile_edit, name='my-profile-edit'),
    path('account/orders/<int:pk>/', customers.order_detail, name='account-order-detail'),
    path('account/prescriptions/<int:pk>/', customers.prescription_detail, name='account-prescription-detail'),
    path('appointments/', appointments.appointment_list, name='appointment-list'),
    path('appointments/book/', appointments.book, name='appointment-book'),
    path('appointments/available/', appointments.availability, name='appointment-availability'),
    path('appointments/<int:pk>/', appointments.detail, name='appointment-detail'),
    path('appointments/<int:pk>/reschedule/', appointments.change_request, {'kind':'reschedule'}, name='appointment-reschedule'),
    path('appointments/<int:pk>/cancel/', appointments.change_request, {'kind':'cancel'}, name='appointment-cancel'),
    path('clinic/appointments/walk-in/', appointments.book, {'walk_in':True}, name='appointment-walk-in'),
    path('clinic/appointments/<int:pk>/status/', appointments.status_update, name='appointment-status'),
    path('clinic/appointment-changes/<int:pk>/review/', appointments.review, name='appointment-review'),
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
