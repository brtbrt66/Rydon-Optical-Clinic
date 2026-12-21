from functools import wraps
from django.contrib.auth import login, logout
from django.contrib.auth.views import PasswordResetConfirmView
from rest_framework.authtoken.models import Token
from django.db.models import F
from django.http import HttpResponseForbidden
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.views.decorators.cache import never_cache
from .catalog_services import visible_products
from .forms import CustomerRegistrationForm, LoginForm
from .models import Appointment, Order, Product, User
from .services import day_bounds


def dashboard_route(user):
    return 'clinic-dashboard' if user.role in [User.Role.STAFF, User.Role.OWNER] else 'customer-dashboard'


def role_page(*roles):
    def decorator(view):
        @wraps(view)
        @never_cache
        def wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect('customer-login' if User.Role.CUSTOMER in roles and not request.path.startswith('/clinic/') else 'team-login')
            if request.user.role not in roles:
                return HttpResponseForbidden('Your account does not have access to this page.')
            return view(request, *args, **kwargs)
        return wrapped
    return decorator


def home(request):
    return render(request, 'clinic/home.html', {'products': visible_products()[:4]})


@never_cache
def sign_in(request, team=False):
    if request.user.is_authenticated:
        return redirect(dashboard_route(request.user))
    form = LoginForm(request.POST if request.method == 'POST' else None, request=request, team=team)
    if request.method == 'POST' and form.is_valid():
        login(request, form.user)
        return redirect(dashboard_route(form.user))
    return render(request, 'clinic/auth.html', {'form': form, 'title': 'Clinic team login' if team else 'Welcome back', 'subtitle': 'Sign in with the account provided by the clinic owner.' if team else 'Sign in to your Rydon account.', 'submit_label': 'Sign in', 'mode': 'team' if team else 'login'})


@never_cache
def register(request):
    if request.user.is_authenticated:
        return redirect(dashboard_route(request.user))
    form = CustomerRegistrationForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        user = form.save()
        login(request, user, backend='django.contrib.auth.backends.ModelBackend')
        return redirect('customer-dashboard')
    return render(request, 'clinic/auth.html', {'form': form, 'title': 'Create your account', 'subtitle': 'Your appointments and eye care records, in one place.', 'submit_label': 'Create account', 'mode': 'register'})


@require_POST
def sign_out(request):
    logout(request)
    return redirect('home')


@role_page(User.Role.CUSTOMER)
def customer_dashboard(request):
    appointments = Appointment.objects.filter(customer=request.user).exclude(status__in=['cancelled','completed']).filter(starts_at__gte=timezone.now()).order_by('starts_at')
    return render(request, 'clinic/customer_dashboard.html', {'appointment': appointments.first(), 'orders': request.user.orders.prefetch_related('payments').order_by('-created_at')[:5]})


@role_page(User.Role.STAFF, User.Role.OWNER)
def clinic_dashboard(request):
    begin, end = day_bounds(timezone.localdate())
    appointments = Appointment.objects.filter(starts_at__gte=begin, starts_at__lt=end).exclude(status='cancelled').select_related('customer').order_by('starts_at')
    return render(request, 'clinic/clinic_dashboard.html', {'appointments': appointments, 'appointment_count': appointments.count(), 'pending_count': Appointment.objects.filter(status='pending').count(), 'ready_count': Order.objects.filter(status='ready').count(), 'low_stock_count': Product.objects.filter(active=True, stock_quantity__lte=F('reorder_minimum') + F('reserved_quantity')).exclude(category='prescription_lens').count(), 'is_owner': request.user.role == User.Role.OWNER})


class ResetPasswordView(PasswordResetConfirmView):
    def form_valid(self, form):
        response = super().form_valid(form)
        Token.objects.filter(user=form.user).delete()
        return response
