from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers
from .validation import TextField, PhoneField, WholeNumberField, MoneyField, checked_password

from .models import Appointment, AppointmentChange, CustomerRecord, Order, OrderItem, Payment, Prescription, Product, StockMovement, User, ProductCategory, ProductFamily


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
        fields = ["id", "customer", "service", "resource", "starts_at", "ends_at", "status", "source", "note", "preferred_products", "created_at"]
        read_only_fields = fields


class AppointmentChangeSerializer(serializers.ModelSerializer):
    class Meta:
        model = AppointmentChange
        fields = ["id", "appointment", "kind", "proposed_start", "status", "reason", "requested_by", "reviewed_by", "reviewed_at", "created_at"]
        read_only_fields = fields


class PrescriptionSerializer(serializers.ModelSerializer):
    form_fields = serializers.JSONField(source="form_template.fields", read_only=True)
    form_name = serializers.CharField(source="form_template.name", read_only=True)
    customer_id = serializers.IntegerField(source="appointment.customer_id", read_only=True)

    class Meta:
        model = Prescription
        fields = ["id", "appointment", "customer_id", "details", "form_template", "form_fields", "form_name", "revision", "recorded_by", "finalized_at", "created_at", "updated_at"]
        read_only_fields = fields


class ProductPublicSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source="catalog_category.name", read_only=True)
    family_name = serializers.CharField(source="family.name", read_only=True)
    available_to_order = serializers.BooleanField(read_only=True)
    availability = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = ["id", "sku", "name", "description", "category", "price", "catalog_category", "category_name", "family", "family_name", "color", "size", "lens_width", "bridge_width", "temple_length", "image", "availability", "available_to_order"]

    def get_availability(self, obj):
        if obj.available_to_order:
            return "available_to_order_after_exam"
        return "in_stock" if obj.available_quantity > 0 else "out_of_stock"


class ProductWriteSerializer(serializers.ModelSerializer):
    active = serializers.BooleanField(required=False, default=True)
    name = TextField(max_length=150)
    description = TextField(max_length=2000, required=False, allow_blank=True)
    price = MoneyField()
    reorder_minimum = WholeNumberField(min_value=0, max_value=2147483647, required=False)
    target_stock = WholeNumberField(min_value=0, max_value=2147483647, required=False)

    def validate_image(self, value):
        from .catalog_validation import validate_catalog_image
        validate_catalog_image(value)
        return value

    def validate_sku(self, value):
        query = Product.objects.filter(sku__iexact=value.strip())
        if self.instance:
            query = query.exclude(pk=self.instance.pk)
        if query.exists():
            raise serializers.ValidationError('This SKU already exists.')
        return value.strip().upper()

    def validate_catalog_category(self, value):
        if value and not value.active and (not self.instance or self.instance.catalog_category_id != value.pk):
            raise serializers.ValidationError('Select an active category.')
        return value

    class Meta:
        model = Product
        fields = ["id", "sku", "name", "description", "category", "price", "reorder_minimum", "target_stock", "image", "active", "published", "catalog_category", "family", "color", "size", "lens_width", "bridge_width", "temple_length", "featured"]
        read_only_fields = ["id"]

    def validate(self, attrs):
        minimum = attrs.get("reorder_minimum", self.instance.reorder_minimum if self.instance else 0)
        target = attrs.get("target_stock", self.instance.target_stock if self.instance else 0)
        if target < minimum:
            raise serializers.ValidationError({"target_stock": "Target stock must meet or exceed the minimum."})
        kind = attrs.get('category', self.instance.category if self.instance else None)
        if kind == 'prescription_lens' and (minimum or target):
            raise serializers.ValidationError({'reorder_minimum':'Prescription lenses have no shelf-stock thresholds.'})
        if self.instance and 'category' in attrs and attrs['category'] != self.instance.category and (self.instance.stock_quantity or self.instance.order_items.exists()):
            raise serializers.ValidationError({'category':'Product type is locked after stock or sales activity. Create a new SKU for a different type.'})
        if not self.instance and not attrs.get('catalog_category'):
            names = {'frame':'Frames','contact_lens':'Contact Lenses','prescription_lens':'Prescription Lenses','accessory':'Accessories'}
            attrs['catalog_category'] = ProductCategory.objects.filter(name=names.get(attrs.get('category')), active=True).first()
            if not attrs['catalog_category']:
                raise serializers.ValidationError({'catalog_category':'Select an active category.'})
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
        fields = ["id", "customer", "prescription", "status", "total", "paid", "balance", "items", "payments", "created_at"]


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
    preferred_products = serializers.ListField(child=WholeNumberField(min_value=1), max_length=10, required=False)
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
    prescription_id = WholeNumberField(min_value=1, required=False)
    submission_key = serializers.UUIDField(required=False)
    customer = WholeNumberField(min_value=1)
    items = ItemInput(many=True, allow_empty=False, max_length=100)


class PaymentInput(serializers.Serializer):
    submission_key = serializers.UUIDField(required=False)
    method = serializers.ChoiceField(choices=Payment.Method.choices)
    amount = MoneyField()
    cash_tendered = MoneyField(required=False)
    gcash_reference = TextField(max_length=100, required=False, allow_blank=True, default='')


class PrescriptionInput(serializers.Serializer):
    template_id = WholeNumberField(min_value=1, required=False)
    revision = WholeNumberField(min_value=0, required=False)
    appointment = WholeNumberField(min_value=1)
    details = serializers.JSONField()
    finalize = serializers.BooleanField(required=False, default=False)

    def validate_details(self, value):
        import json
        if not isinstance(value, dict):
            raise serializers.ValidationError('Enter prescription details as an object.')
        if len(json.dumps(value)) > 20000:
            raise serializers.ValidationError('Prescription details are too long.')
        return value
