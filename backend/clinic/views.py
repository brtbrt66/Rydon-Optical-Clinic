"""Token-authenticated JSON API. Role checks are enforced on every endpoint."""

from datetime import date, datetime, time, timedelta
import secrets
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.forms import PasswordResetForm
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.db import transaction
from django.db.models import Count, F, Sum
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from rest_framework import permissions, serializers, status
from rest_framework.authtoken.models import Token
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from . import services
from .models import Appointment, AppointmentChange, CustomerRecord, Order, OrderItem, Payment, Prescription, Product, StockMovement, User
from .serializers import (
    AppointmentChangeSerializer, AppointmentSerializer, CustomerRecordSerializer,
    OrderSerializer, PaymentSerializer, PrescriptionSerializer, ProductPublicSerializer,
    ProductWriteSerializer, RegisterSerializer, StaffCreateSerializer, StockMovementSerializer, UserSerializer,
)


class IsCustomer(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(request.user.is_authenticated and request.user.role == User.Role.CUSTOMER)


class IsTeam(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(request.user.is_authenticated and request.user.role in [User.Role.STAFF, User.Role.OWNER])


class IsOwner(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(request.user.is_authenticated and request.user.role == User.Role.OWNER)


def team(user):
    return user.role in [User.Role.STAFF, User.Role.OWNER]


class HealthView(APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        return Response({"status": "ok"})


class RegisterView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            user = serializer.save()
        token = Token.objects.create(user=user)
        return Response({"user": UserSerializer(user).data, "token": token.key}, status=status.HTTP_201_CREATED)


class LoginView(APIView):
    permission_classes = [permissions.AllowAny]
    allowed_roles = []

    def post(self, request):
        email = str(request.data.get("email", "")).strip().lower()
        password = request.data.get("password", "")
        user = authenticate(request, email=email, password=password)
        if not user or not user.is_active or user.role not in self.allowed_roles:
            raise ValidationError({"credentials": "Invalid credentials for this login."})
        token, _ = Token.objects.get_or_create(user=user)
        return Response({"user": UserSerializer(user).data, "token": token.key})


class CustomerLoginView(LoginView):
    allowed_roles = [User.Role.CUSTOMER]


class TeamLoginView(LoginView):
    allowed_roles = [User.Role.STAFF, User.Role.OWNER]


class LogoutView(APIView):
    def post(self, request):
        if request.auth:
            request.auth.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    def get(self, request):
        return Response(UserSerializer(request.user).data)

    def patch(self, request):
        user = request.user
        for name in ["first_name", "last_name", "phone"]:
            if name in request.data:
                value = str(request.data[name]).strip()
                if len(value) > (30 if name == "phone" else 150):
                    raise ValidationError({name: "Value is too long."})
                setattr(user, name, value)
        user.save(update_fields=["first_name", "last_name", "phone"])
        return Response(UserSerializer(user).data)


class ChangePasswordView(APIView):
    def post(self, request):
        if not request.user.check_password(request.data.get("current_password", "")):
            raise ValidationError({"current_password": "Incorrect password."})
        password = request.data.get("new_password", "")
        validate_password(password, request.user)
        request.user.set_password(password)
        request.user.save(update_fields=["password"])
        Token.objects.filter(user=request.user).delete()
        return Response({"detail": "Password changed. Sign in again."})


class PasswordResetRequestView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        form = PasswordResetForm({"email": request.data.get("email", "")})
        if form.is_valid():
            form.save(request=request._request, use_https=request.is_secure(), email_template_name="clinic/password_reset_email.txt")
        # Same response for existing, unknown, and invalid addresses.
        return Response({"detail": "If that email has an active account, a reset message will be sent."})


class PasswordResetConfirmView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request, uidb64, token):
        try:
            user = User.objects.get(pk=force_str(urlsafe_base64_decode(uidb64)))
        except (User.DoesNotExist, ValueError, TypeError, OverflowError):
            raise ValidationError({"token": "Invalid or expired reset link."})
        if not default_token_generator.check_token(user, token):
            raise ValidationError({"token": "Invalid or expired reset link."})
        password = request.data.get("new_password", "")
        validate_password(password, user)
        user.set_password(password)
        user.save(update_fields=["password"])
        Token.objects.filter(user=user).delete()
        return Response({"detail": "Password reset. Sign in with your new password."})


class StaffView(APIView):
    permission_classes = [IsOwner]

    def get(self, request):
        return Response(UserSerializer(User.objects.filter(role=User.Role.STAFF).order_by("id"), many=True).data)

    def post(self, request):
        serializer = StaffCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        services.audit(request.user, "staff_account_created", user)
        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)


class StaffDetailView(APIView):
    permission_classes = [IsOwner]

    def patch(self, request, pk):
        user = get_object_or_404(User, pk=pk, role=User.Role.STAFF)
        if "is_active" not in request.data or not isinstance(request.data["is_active"], bool):
            raise ValidationError({"is_active": "Supply true or false."})
        user.is_active = request.data["is_active"]
        user.save(update_fields=["is_active"])
        if not user.is_active:
            Token.objects.filter(user=user).delete()
        services.audit(request.user, "staff_account_state_changed", user)
        return Response(UserSerializer(user).data)


class CustomersView(APIView):
    permission_classes = [IsTeam]

    def get(self, request):
        records = CustomerRecord.objects.select_related("user").order_by("user__last_name", "user__first_name")
        return Response(CustomerRecordSerializer(records, many=True).data)

    def post(self, request):
        email = str(request.data.get("email", "")).strip().lower()
        email_field = serializers.EmailField()
        email = email_field.run_validation(email)
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError({"email": "An account with this email already exists."})
        with transaction.atomic():
            user = User(username=email, email=email, role=User.Role.CUSTOMER,
                        first_name=str(request.data.get("first_name", ""))[:150],
                        last_name=str(request.data.get("last_name", ""))[:150],
                        phone=str(request.data.get("phone", ""))[:30])
            # An undisclosed random password keeps reset-by-email available.
            user.set_password(secrets.token_urlsafe(48))
            user.save()
            record = CustomerRecord.objects.create(user=user, notes=str(request.data.get("notes", "")))
            services.audit(request.user, "customer_record_created", record)
        return Response(CustomerRecordSerializer(record).data, status=status.HTTP_201_CREATED)


class CustomerDetailView(APIView):
    permission_classes = [IsTeam]

    def get(self, request, pk):
        return Response(CustomerRecordSerializer(get_object_or_404(CustomerRecord.objects.select_related("user"), user_id=pk)).data)

    def patch(self, request, pk):
        record = get_object_or_404(CustomerRecord.objects.select_related("user"), user_id=pk)
        for key in ["first_name", "last_name", "phone"]:
            if key in request.data:
                val = str(request.data[key]).strip()
                if len(val) > (30 if key == "phone" else 150):
                    raise ValidationError({key: "Value is too long."})
                setattr(record.user, key, val)
        record.user.save(update_fields=["first_name", "last_name", "phone"])
        if "is_active" in request.data:
            if not isinstance(request.data["is_active"], bool):
                raise ValidationError({"is_active": "Supply true or false."})
            record.user.is_active = request.data["is_active"]
            record.user.save(update_fields=["is_active"])
            if not record.user.is_active:
                Token.objects.filter(user=record.user).delete()
        if "notes" in request.data:
            record.notes = str(request.data["notes"])
            record.save(update_fields=["notes", "updated_at"])
        services.audit(request.user, "customer_record_updated", record)
        return Response(CustomerRecordSerializer(record).data)


class AppointmentsView(APIView):
    def get(self, request):
        appointments = Appointment.objects.select_related("customer")
        if not team(request.user):
            appointments = appointments.filter(customer=request.user)
        day = request.query_params.get("date")
        if day:
            try:
                date.fromisoformat(day)
            except ValueError:
                raise ValidationError({"date": "Use YYYY-MM-DD."})
            appointments = appointments.filter(starts_at__date=day)
        return Response(AppointmentSerializer(appointments[:200], many=True).data)

    def post(self, request):
        service = request.data.get("service", "")
        start = serializers.DateTimeField().run_validation(request.data.get("starts_at"))
        if team(request.user):
            customer = get_object_or_404(User, pk=request.data.get("customer"), role=User.Role.CUSTOMER)
            source = Appointment.Source.WALK_IN
        else:
            customer = request.user
            source = Appointment.Source.ONLINE
        appointment = services.create_appointment(customer=customer, service=service, start=start, actor=request.user, source=source, note=str(request.data.get("note", "")))
        return Response(AppointmentSerializer(appointment).data, status=status.HTTP_201_CREATED)


class AvailabilityView(APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        try:
            day = date.fromisoformat(request.query_params.get("date", ""))
        except ValueError:
            raise ValidationError({"date": "Use YYYY-MM-DD."})
        service = request.query_params.get("service", "")
        resource = services.service_resource(service)
        step = timedelta(minutes=30)
        current = timezone.make_aware(datetime.combine(day, time(8, 0)))
        closing = timezone.make_aware(datetime.combine(day, time(18, 0)))
        slots = []
        while services.slot_end(current) <= closing:
            if current > timezone.now():
                try:
                    services.ensure_free(resource, current)
                except ValidationError:
                    pass
                else:
                    slots.append(current.isoformat())
            current += step
        return Response({"date": day.isoformat(), "service": service, "available_starts": slots})


class AppointmentDetailView(APIView):
    def get(self, request, pk):
        appointment = get_object_or_404(Appointment, pk=pk)
        if not team(request.user) and appointment.customer_id != request.user.pk:
            raise Http404
        return Response(AppointmentSerializer(appointment).data)

    def patch(self, request, pk):
        if not team(request.user):
            raise PermissionDenied()
        get_object_or_404(Appointment, pk=pk)
        appointment = services.set_appointment_status(pk, request.data.get("status", ""), request.user)
        return Response(AppointmentSerializer(appointment).data)


class AppointmentChangesView(APIView):
    def get(self, request):
        changes = AppointmentChange.objects.select_related("appointment").order_by("-created_at")
        if not team(request.user):
            changes = changes.filter(appointment__customer=request.user)
        return Response(AppointmentChangeSerializer(changes[:200], many=True).data)

    def post(self, request, pk):
        appointment = get_object_or_404(Appointment, pk=pk)
        if not team(request.user) and appointment.customer_id != request.user.pk:
            raise Http404
        proposed = request.data.get("proposed_start")
        proposed = serializers.DateTimeField().run_validation(proposed) if proposed else None
        change = services.request_appointment_change(appointment, kind=request.data.get("kind"), actor=request.user, proposed_start=proposed, reason=str(request.data.get("reason", "")))
        return Response(AppointmentChangeSerializer(change).data, status=status.HTTP_201_CREATED)


class AppointmentChangeReviewView(APIView):
    permission_classes = [IsTeam]

    def post(self, request, pk):
        get_object_or_404(AppointmentChange, pk=pk)
        approve = request.data.get("approve")
        if not isinstance(approve, bool):
            raise ValidationError({"approve": "Supply true to approve or false to reject."})
        change = services.review_appointment_change(pk, approve=approve, actor=request.user)
        return Response(AppointmentChangeSerializer(change).data)


class PrescriptionsView(APIView):
    def get(self, request):
        prescriptions = Prescription.objects.select_related("appointment").order_by("-created_at")
        if request.user.role == User.Role.CUSTOMER:
            prescriptions = prescriptions.filter(appointment__customer=request.user, finalized_at__isnull=False)
        elif request.user.role == User.Role.STAFF:
            prescriptions = prescriptions.filter(finalized_at__isnull=False)
        return Response(PrescriptionSerializer(prescriptions[:200], many=True).data)

    def post(self, request):
        if request.user.role != User.Role.OWNER:
            raise PermissionDenied()
        appointment = get_object_or_404(Appointment, pk=request.data.get("appointment"))
        finalize = request.data.get("finalize", False)
        if not isinstance(finalize, bool):
            raise ValidationError({"finalize": "Supply true or false."})
        prescription = services.save_prescription(appointment=appointment, details=request.data.get("details"), actor=request.user, finalize=finalize)
        return Response(PrescriptionSerializer(prescription).data, status=status.HTTP_201_CREATED)


class PrescriptionDetailView(APIView):
    def get(self, request, pk):
        prescription = get_object_or_404(Prescription.objects.select_related("appointment"), pk=pk)
        if request.user.role == User.Role.CUSTOMER and (prescription.appointment.customer_id != request.user.pk or not prescription.finalized_at):
            raise Http404
        if request.user.role == User.Role.STAFF and not prescription.finalized_at:
            raise Http404
        return Response(PrescriptionSerializer(prescription).data)


class ProductsView(APIView):
    def get_permissions(self):
        return [permissions.AllowAny() if self.request.method == "GET" else IsOwner()]

    def get(self, request):
        products = Product.objects.filter(active=True).order_by("name")
        return Response(ProductPublicSerializer(products[:200], many=True, context={"request": request}).data)

    def post(self, request):
        serializer = ProductWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        product = serializer.save()
        services.audit(request.user, "product_created", product)
        return Response(ProductPublicSerializer(product, context={"request": request}).data, status=status.HTTP_201_CREATED)


class ProductDetailView(APIView):
    def get_permissions(self):
        return [permissions.AllowAny() if self.request.method == "GET" else IsOwner()]

    def get(self, request, pk):
        return Response(ProductPublicSerializer(get_object_or_404(Product, pk=pk, active=True), context={"request": request}).data)

    def patch(self, request, pk):
        product = get_object_or_404(Product, pk=pk)
        serializer = ProductWriteSerializer(product, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        services.audit(request.user, "product_updated", product)
        return Response(ProductPublicSerializer(product, context={"request": request}).data)


class StockView(APIView):
    permission_classes = [IsTeam]

    def get(self, request, pk):
        get_object_or_404(Product, pk=pk)
        return Response(StockMovementSerializer(StockMovement.objects.filter(product_id=pk).order_by("-created_at")[:200], many=True).data)

    def post(self, request, pk):
        get_object_or_404(Product, pk=pk)
        raw = request.data.get("delta")
        try:
            if isinstance(raw, bool) or str(int(raw)) != str(raw):
                raise ValueError
            delta = int(raw)
        except (ValueError, TypeError):
            raise ValidationError({"delta": "Use a nonzero whole-number quantity."})
        reason = request.data.get("reason")
        if reason not in [StockMovement.Reason.RECEIPT, StockMovement.Reason.ADJUSTMENT]:
            raise ValidationError({"reason": "Use receipt or adjustment."})
        if reason == StockMovement.Reason.RECEIPT and delta < 0:
            raise ValidationError({"delta": "A receipt must add stock."})
        movement = services.change_stock(product_id=pk, delta=delta, reason=reason, actor=request.user)
        return Response(StockMovementSerializer(movement).data, status=status.HTTP_201_CREATED)


class OrdersView(APIView):
    def get(self, request):
        orders = Order.objects.prefetch_related("items__product", "payments").order_by("-created_at")
        if not team(request.user):
            orders = orders.filter(customer=request.user)
        return Response(OrderSerializer(orders[:100], many=True).data)

    def post(self, request):
        if not team(request.user):
            raise PermissionDenied()
        customer = get_object_or_404(User, pk=request.data.get("customer"), role=User.Role.CUSTOMER)
        items = request.data.get("items")
        if not isinstance(items, list):
            raise ValidationError({"items": "Supply a list of products and quantities."})
        clean = []
        for row in items:
            if not isinstance(row, dict):
                raise ValidationError({"items": "Each item needs a product and quantity."})
            try:
                product_id = int(row["product"])
                quantity = int(row["quantity"])
                if isinstance(row["quantity"], bool) or str(row["quantity"]) != str(quantity):
                    raise ValueError
            except (KeyError, TypeError, ValueError):
                raise ValidationError({"items": "Use integer product IDs and quantities."})
            clean.append({"product_id": product_id, "quantity": quantity})
        order = services.create_order(customer=customer, item_data=clean, actor=request.user)
        return Response(OrderSerializer(order).data, status=status.HTTP_201_CREATED)


class OrderDetailView(APIView):
    def get(self, request, pk):
        order = get_object_or_404(Order.objects.prefetch_related("items__product", "payments"), pk=pk)
        if not team(request.user) and order.customer_id != request.user.pk:
            raise Http404
        return Response(OrderSerializer(order).data)

    def patch(self, request, pk):
        if not team(request.user):
            raise PermissionDenied()
        get_object_or_404(Order, pk=pk)
        order = services.set_order_status(pk, request.data.get("status", ""), request.user)
        return Response(OrderSerializer(order).data)


class PaymentView(APIView):
    permission_classes = [IsTeam]

    def post(self, request, pk):
        get_object_or_404(Order, pk=pk)
        amount = serializers.DecimalField(max_digits=12, decimal_places=2).run_validation(request.data.get("amount"))
        tendered = request.data.get("cash_tendered")
        if tendered is not None:
            tendered = serializers.DecimalField(max_digits=12, decimal_places=2).run_validation(tendered)
        payment = services.record_payment(order_id=pk, amount=amount, method=request.data.get("method", ""), actor=request.user, cash_tendered=tendered, gcash_reference=str(request.data.get("gcash_reference", "")))
        return Response(PaymentSerializer(payment).data, status=status.HTTP_201_CREATED)


class DashboardView(APIView):
    permission_classes = [IsTeam]

    def get(self, request):
        today = timezone.localdate()
        appointments = Appointment.objects.filter(starts_at__date=today)
        result = {
            "date": today, "appointments_today": appointments.exclude(status=Appointment.Status.CANCELLED).count(),
            "pending_bookings": Appointment.objects.filter(status=Appointment.Status.PENDING).count(),
            "orders_ready": Order.objects.filter(status=Order.Status.READY).count(),
            "low_stock": Product.objects.filter(active=True).exclude(category=Product.Category.PRESCRIPTION_LENS).filter(stock_quantity__lte=F("reorder_minimum")).count(),
            "schedule": AppointmentSerializer(appointments.order_by("starts_at")[:20], many=True).data,
        }
        return Response(result)


class ReportsView(APIView):
    permission_classes = [IsOwner]

    def get(self, request):
        today = timezone.localdate()
        received = Payment.objects.filter(created_at__date=today).aggregate(value=Sum("amount"))["value"] or Decimal("0.00")
        total_sales = Payment.objects.aggregate(value=Sum("amount"))["value"] or Decimal("0.00")
        total_ordered = Order.objects.aggregate(value=Sum("total"))["value"] or Decimal("0.00")
        bestsellers = OrderItem.objects.values("product__sku", "product__name").annotate(units=Sum("quantity")).order_by("-units")[:10]
        return Response({
            "payments_received_today": received, "payments_received_total": total_sales,
            "outstanding_balance": total_ordered - total_sales,
            "orders_count": Order.objects.count(),
            "appointments_by_status": list(Appointment.objects.values("status").annotate(count=Count("id")).order_by("status")),
            "bestsellers": list(bestsellers),
        })


class InventoryAdviceView(APIView):
    permission_classes = [IsOwner]

    def get(self, request):
        products = Product.objects.filter(active=True).exclude(category=Product.Category.PRESCRIPTION_LENS).order_by("sku")
        earliest = Order.objects.order_by("created_at").values_list("created_at", flat=True).first()
        history_days = (timezone.localdate() - timezone.localtime(earliest).date()).days + 1 if earliest else 0
        recent = timezone.now() - timedelta(days=30)
        advice = []
        for product in products:
            units = OrderItem.objects.filter(product=product, order__created_at__gte=recent).aggregate(qty=Sum("quantity"))["qty"] or 0
            low = product.stock_quantity <= product.reorder_minimum
            advice.append({
                "product_id": product.pk, "sku": product.sku, "stock": product.stock_quantity,
                "reorder_minimum": product.reorder_minimum,
                "units_sold_last_30_days": units,
                "suggested_restock": max(0, product.target_stock - product.stock_quantity) if low else 0,
                "reason": "at_or_below_reorder_minimum" if low else "stock_above_minimum",
            })
        return Response({
            "method": "rule_based", "history_days": history_days,
            "data_note": "Limited history; no trained machine-learning forecast or supplier lead-time calculation.",
            "recommendations": advice,
        })
