from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers
from .validation import TextField, PhoneField, WholeNumberField, MoneyField, checked_password

from .models import Appointment, AppointmentChange, CustomerRecord, Order, OrderItem, Payment, Prescription, Product, StockMovement, User


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "email", "first_name", "last_name", "phone", "role", "is_active"]
        read_only_fields = ["id", "role", "is_active"]


class RegisterSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=150)
    first_name = TextField(max_length=150)
    last_name = TextField(max_length=150)
    phone = PhoneField(required=False, allow_blank=True)
    password = TextField(max_length=128, trim_whitespace=False, write_only=True)

    def validate_email(self, value):
        value = value.strip().lower()
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("An account with this email already exists.")
        return value

    def validate(self, attrs):
        user = User(email=attrs["email"], first_name=attrs["first_name"], last_name=attrs["last_name"])
        checked_password(attrs["password"], user, "password")
        return attrs

    def create(self, validated_data):
        password = validated_data.pop("password")
        email = validated_data["email"]
        user = User.objects.create_user(username=email, password=password, role=User.Role.CUSTOMER, **validated_data)
        CustomerRecord.objects.create(user=user)
        return user


class StaffCreateSerializer(RegisterSerializer):
    def create(self, validated_data):
        password = validated_data.pop("password")
        email = validated_data["email"]
        return User.objects.create_user(username=email, password=password, role=User.Role.STAFF, **validated_data)


class CustomerRecordSerializer(serializers.ModelSerializer):
    user = UserSerializer(read_only=True)

    class Meta:
        model = CustomerRecord
        fields = ["user", "notes", "created_at", "updated_at"]


class AppointmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Appointment
        fields = ["id", "customer", "service", "resource", "starts_at", "ends_at", "status", "source", "note", "created_at"]
        read_only_fields = fields


class AppointmentChangeSerializer(serializers.ModelSerializer):
    class Meta:
        model = AppointmentChange
        fields = ["id", "appointment", "kind", "proposed_start", "status", "reason", "requested_by", "reviewed_by", "reviewed_at", "created_at"]
        read_only_fields = fields


class PrescriptionSerializer(serializers.ModelSerializer):
    customer_id = serializers.IntegerField(source="appointment.customer_id", read_only=True)

    class Meta:
        model = Prescription
        fields = ["id", "appointment", "customer_id", "details", "recorded_by", "finalized_at", "created_at", "updated_at"]
        read_only_fields = fields


class ProductPublicSerializer(serializers.ModelSerializer):
    available_to_order = serializers.BooleanField(read_only=True)
    availability = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = ["id", "sku", "name", "description", "category", "price", "stock_quantity", "image", "availability", "available_to_order"]

    def get_availability(self, obj):
        if obj.available_to_order:
            return "available_to_order_after_exam"
        return "in_stock" if obj.stock_quantity > 0 else "out_of_stock"


class ProductWriteSerializer(serializers.ModelSerializer):
    active = serializers.BooleanField(required=False, default=True)
    name = TextField(max_length=150)
    description = TextField(max_length=2000, required=False, allow_blank=True)
    price = MoneyField()
    reorder_minimum = WholeNumberField(min_value=0, max_value=2147483647, required=False)
    target_stock = WholeNumberField(min_value=0, max_value=2147483647, required=False)

    def validate_image(self, value):
        if value and (value.size > 5 * 1024 * 1024 or value.image.format not in ['JPEG', 'PNG', 'WEBP']):
            raise serializers.ValidationError('Use a JPEG, PNG, or WebP image no larger than 5 MB.')
        return value

    class Meta:
        model = Product
        fields = ["id", "sku", "name", "description", "category", "price", "reorder_minimum", "target_stock", "image", "active"]
        read_only_fields = ["id"]

    def validate(self, attrs):
        minimum = attrs.get("reorder_minimum", self.instance.reorder_minimum if self.instance else 0)
        target = attrs.get("target_stock", self.instance.target_stock if self.instance else 0)
        if target < minimum:
            raise serializers.ValidationError({"target_stock": "Target stock must meet or exceed the minimum."})
        return attrs


class OrderItemSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)

    class Meta:
        model = OrderItem
        fields = ["product", "product_name", "quantity", "unit_price"]


class PaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Payment
        fields = ["id", "method", "amount", "cash_tendered", "change", "gcash_reference", "created_at"]


class OrderSerializer(serializers.ModelSerializer):
    items = OrderItemSerializer(many=True, read_only=True)
    payments = PaymentSerializer(many=True, read_only=True)
    paid = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    balance = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)

    class Meta:
        model = Order
        fields = ["id", "customer", "status", "total", "paid", "balance", "items", "payments", "created_at"]


class StockMovementSerializer(serializers.ModelSerializer):
    class Meta:
        model = StockMovement
        fields = ["id", "product", "delta", "balance_after", "reason", "order", "created_at"]


class ProfileInput(serializers.Serializer):
    first_name = TextField(max_length=150, required=False)
    last_name = TextField(max_length=150, required=False)
    phone = PhoneField(required=False, allow_blank=True)


class CustomerInput(ProfileInput):
    email = serializers.EmailField(max_length=150)
    first_name = TextField(max_length=150)
    last_name = TextField(max_length=150)
    notes = TextField(max_length=2000, required=False, allow_blank=True, default='')

    def validate_email(self, value):
        value = value.lower()
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError('An account with this email already exists.')
        return value


class CustomerUpdateInput(ProfileInput):
    notes = TextField(max_length=2000, required=False, allow_blank=True)
    is_active = serializers.BooleanField(required=False)


class LoginInput(serializers.Serializer):
    email = serializers.EmailField(max_length=150)
    password = TextField(max_length=128, trim_whitespace=False, write_only=True)


class PasswordInput(serializers.Serializer):
    new_password = TextField(max_length=128, trim_whitespace=False, write_only=True)


class PasswordChangeInput(PasswordInput):
    current_password = TextField(max_length=128, trim_whitespace=False, write_only=True)


class AppointmentInput(serializers.Serializer):
    service = serializers.ChoiceField(choices=Appointment.Service.choices)
    starts_at = serializers.DateTimeField()
    customer = WholeNumberField(min_value=1, required=False)
    note = TextField(max_length=2000, required=False, allow_blank=True, default='')


class ChangeInput(serializers.Serializer):
    kind = serializers.ChoiceField(choices=AppointmentChange.Kind.choices)
    proposed_start = serializers.DateTimeField(required=False)
    reason = TextField(max_length=2000, required=False, allow_blank=True, default='')


class StockInput(serializers.Serializer):
    delta = WholeNumberField(min_value=-2147483647, max_value=2147483647)
    reason = serializers.ChoiceField(choices=['receipt', 'adjustment'])

    def validate(self, attrs):
        if attrs['delta'] == 0 or (attrs['reason'] == 'receipt' and attrs['delta'] < 0):
            raise serializers.ValidationError({'delta': 'Receipts must add stock; adjustments must be nonzero.'})
        return attrs


class ItemInput(serializers.Serializer):
    product = WholeNumberField(min_value=1)
    quantity = WholeNumberField(min_value=1, max_value=2147483647)


class OrderInput(serializers.Serializer):
    customer = WholeNumberField(min_value=1)
    items = ItemInput(many=True, allow_empty=False, max_length=100)


class PaymentInput(serializers.Serializer):
    method = serializers.ChoiceField(choices=Payment.Method.choices)
    amount = MoneyField()
    cash_tendered = MoneyField(required=False)
    gcash_reference = TextField(max_length=100, required=False, allow_blank=True, default='')


class PrescriptionInput(serializers.Serializer):
    appointment = WholeNumberField(min_value=1)
    details = serializers.JSONField()
    finalize = serializers.BooleanField(required=False, default=False)

    def validate_details(self, value):
        import json
        if not isinstance(value, dict) or not value:
            raise serializers.ValidationError('Enter prescription details as a nonempty object.')
        if len(json.dumps(value)) > 20000:
            raise serializers.ValidationError('Prescription details are too long.')
        return value
