"""Core records for the single-branch optical clinic."""

from decimal import Decimal

from django.conf import settings
from .validation import phone_validator
from .catalog_validation import catalog_image_path
from django.contrib.auth.models import AbstractUser
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils.crypto import salted_hmac


class User(AbstractUser):
    class Role(models.TextChoices):
        CUSTOMER = "customer", "Customer"
        STAFF = "staff", "Clinic staff"
        OWNER = "owner", "Owner / optometrist"

    email = models.EmailField(unique=True)
    phone = models.CharField(max_length=30, blank=True, validators=[phone_validator])
    role = models.CharField(max_length=10, choices=Role.choices, default=Role.CUSTOMER)
    session_version = models.PositiveIntegerField(default=0, editable=False)
    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["username"]

    def save(self, *args, **kwargs):
        self.email = self.email.strip().lower()
        super().save(*args, **kwargs)

    def _get_session_auth_hash(self, secret=None):
        return salted_hmac('clinic.User.session_auth', f'{self.password}:{self.session_version}', secret=secret, algorithm='sha256').hexdigest()


class CustomerRecord(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="customer_record")
    notes = models.TextField(blank=True, help_text="Restricted to clinic staff and owner.")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class ScheduleLock(models.Model):
    """One row per resource/day to serialize slot reservations on MySQL."""

    resource = models.CharField(max_length=20)
    day = models.DateField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["resource", "day"], name="unique_schedule_resource_day")]


class Appointment(models.Model):
    class Service(models.TextChoices):
        EYE_EXAM = "eye_exam", "Eye Examination"
        CONTACT_LENS = "contact_lens", "Contact Lens Consultation"
        FRAME_FITTING = "frame_fitting", "Frame Fitting"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        CONFIRMED = "confirmed", "Confirmed"
        CHECKED_IN = "checked_in", "Checked In"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    class Source(models.TextChoices):
        ONLINE = "online", "Online"
        WALK_IN = "walk_in", "Walk-in"

    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="appointments")
    service = models.CharField(max_length=20, choices=Service.choices)
    resource = models.CharField(max_length=20, choices=[("optometrist", "Optometrist"), ("staff", "Staff")])
    starts_at = models.DateTimeField(db_index=True)
    ends_at = models.DateTimeField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    source = models.CharField(max_length=10, choices=Source.choices, default=Source.ONLINE)
    note = models.TextField(blank=True)
    preferred_products = models.ManyToManyField('Product', blank=True, related_name='preferred_appointments')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_appointments")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["starts_at", "pk"]
        indexes = [models.Index(fields=["resource", "starts_at", "ends_at", "status"])]


class AppointmentChange(models.Model):
    class Kind(models.TextChoices):
        RESCHEDULE = "reschedule", "Reschedule"
        CANCEL = "cancel", "Cancel"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    appointment = models.ForeignKey(Appointment, on_delete=models.CASCADE, related_name="changes")
    kind = models.CharField(max_length=12, choices=Kind.choices)
    proposed_start = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    reason = models.TextField(blank=True)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="appointment_requests")
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="reviewed_appointment_requests")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class PrescriptionTemplate(models.Model):
    name = models.CharField(max_length=100)
    fields = models.JSONField(default=list)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='approved_prescription_templates')
    approved_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-approved_at', '-pk']


class Prescription(models.Model):
    appointment = models.OneToOneField(Appointment, on_delete=models.PROTECT, related_name="prescription")
    details = models.JSONField(default=dict, help_text="Clinic-approved prescription fields; draft until finalized.")
    form_template = models.ForeignKey(PrescriptionTemplate, on_delete=models.PROTECT, null=True, blank=True)
    revision = models.PositiveIntegerField(default=0)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="recorded_prescriptions")
    finalized_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class ProductCategory(models.Model):
    name = models.CharField(max_length=100, unique=True)
    image = models.ImageField(upload_to=catalog_image_path, blank=True, null=True)
    display_order = models.PositiveIntegerField(default=0)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ['display_order', 'name', 'pk']
        constraints = [models.UniqueConstraint(models.functions.Lower('name'), name='unique_category_name_ci')]

    def __str__(self):
        return self.name


class ProductFamily(models.Model):
    SHAPES=[('round','Round'),('square','Square'),('rectangle','Rectangle'),('cat_eye','Cat eye'),('pilot','Pilot'),('browline','Browline'),('other','Other')]
    name = models.CharField(max_length=150, unique=True)
    shape = models.CharField(max_length=20, choices=SHAPES, blank=True)
    material = models.CharField(max_length=100, blank=True)
    description = models.TextField(blank=True)
    class Meta:
        ordering = ['name','pk']
    def __str__(self):
        return self.name


class Product(models.Model):
    class Category(models.TextChoices):
        FRAME = "frame", "Frame"
        CONTACT_LENS = "contact_lens", "Contact Lens"
        PRESCRIPTION_LENS = "prescription_lens", "Prescription Lens"
        ACCESSORY = "accessory", "Accessory"

    sku = models.CharField(max_length=60, unique=True)
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    category = models.CharField(max_length=20, choices=Category.choices)
    family = models.ForeignKey(ProductFamily, on_delete=models.PROTECT, null=True, blank=True, related_name="variants")
    color = models.CharField(max_length=60, blank=True)
    size = models.CharField(max_length=40, blank=True)
    lens_width = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(Decimal("0.01"))])
    bridge_width = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(Decimal("0.01"))])
    temple_length = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(Decimal("0.01"))])
    featured = models.BooleanField(default=False)
    catalog_category = models.ForeignKey(ProductCategory, on_delete=models.PROTECT, null=True, blank=True, related_name="products")
    published = models.BooleanField(default=True)
    price = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(0)])
    reserved_quantity = models.PositiveIntegerField(default=0, editable=False)
    stock_quantity = models.PositiveIntegerField(default=0)
    reorder_minimum = models.PositiveIntegerField(default=0)
    target_stock = models.PositiveIntegerField(default=0)
    image = models.ImageField(upload_to=catalog_image_path, blank=True, null=True)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(models.functions.Lower('sku'), name='unique_product_sku_ci'),
                       models.CheckConstraint(condition=Q(reserved_quantity__lte=models.F("stock_quantity")), name="reservations_within_stock")]

    @property
    def available_quantity(self):
        return self.stock_quantity - self.reserved_quantity

    @property
    def available_to_order(self):
        return self.category == self.Category.PRESCRIPTION_LENS


class ProductPhoto(models.Model):
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name='photos')
    image = models.ImageField(upload_to=catalog_image_path)
    alt_text = models.CharField(max_length=150, blank=True)
    display_order = models.PositiveIntegerField(default=0)
    active = models.BooleanField(default=True)
    class Meta:
        ordering = ['display_order','pk']


class Order(models.Model):
    class Status(models.TextChoices):
        ORDERED = "ordered", "Ordered"
        PREPARING = "preparing", "Preparing"
        READY = "ready", "Ready for Pickup"
        RELEASED = "released", "Released"

    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="orders")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.ORDERED)
    prescription = models.ForeignKey(Prescription, on_delete=models.PROTECT, null=True, blank=True, related_name="orders")
    submission_key = models.UUIDField(unique=True, null=True, blank=True, editable=False)
    submission_fingerprint = models.CharField(max_length=64, blank=True, editable=False)
    total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_orders")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def paid(self):
        return self.payments.aggregate(amount=models.Sum("amount"))["amount"] or 0

    @property
    def balance(self):
        return self.total - self.paid


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="order_items")
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["order", "product"], name="unique_product_per_order")]


class StockMovement(models.Model):
    class Reason(models.TextChoices):
        RECEIPT = "receipt", "Stock Receipt"
        ADJUSTMENT = "adjustment", "Adjustment"
        SALE = "sale", "Sale"

    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="movements")
    delta = models.IntegerField()
    balance_after = models.PositiveIntegerField()
    reason = models.CharField(max_length=12, choices=Reason.choices)
    order = models.ForeignKey(Order, on_delete=models.PROTECT, null=True, blank=True, related_name="stock_movements")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="stock_movements")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=~Q(delta=0), name="stock_movement_nonzero")]


class Payment(models.Model):
    class Method(models.TextChoices):
        CASH = "cash", "Cash"
        GCASH = "gcash", "GCash"

    submission_key = models.UUIDField(unique=True, null=True, blank=True, editable=False)
    submission_fingerprint = models.CharField(max_length=64, blank=True, editable=False)
    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="payments")
    method = models.CharField(max_length=6, choices=Method.choices)
    amount = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    cash_tendered = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    change = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    gcash_reference = models.CharField(max_length=100, blank=True, null=True, unique=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="recorded_payments")
    created_at = models.DateTimeField(auto_now_add=True)


class AuditEvent(models.Model):
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    action = models.CharField(max_length=80)
    object_type = models.CharField(max_length=40)
    object_id = models.PositiveBigIntegerField()
    changed_fields = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(default=timezone.now)


class Favorite(models.Model):
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='favorites')
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name='favorites')
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['customer','product'], name='unique_customer_favorite')]
        ordering = ['-created_at','-pk']

class ClinicContent(models.Model):
    KINDS=[('guide','Eyewear guide'),('faq','Frequently asked question'),('policy','Clinic policy')]
    title = models.CharField(max_length=150)
    slug = models.SlugField(max_length=160, unique=True)
    kind = models.CharField(max_length=10, choices=KINDS, default='guide')
    body = models.TextField(max_length=12000)
    display_order = models.PositiveIntegerField(default=0)
    published = models.BooleanField(default=False)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    updated_at = models.DateTimeField(auto_now=True)
    class Meta:
        ordering = ['display_order','title','pk']


class AuthWindow(models.Model):
    key = models.CharField(max_length=64, unique=True)
    attempts = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)


class StockHold(models.Model):
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name='holds')
    customer = models.ForeignKey(User, on_delete=models.PROTECT, related_name='stock_holds')
    created_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    submission_key = models.UUIDField(unique=True)
    quantity = models.PositiveIntegerField()
    remaining = models.PositiveIntegerField()
    released_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name='+', null=True)
    released_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0, remaining__lte=models.F('quantity')), name='valid_hold_balance'),
        ]


class HoldUse(models.Model):
    hold = models.ForeignKey(StockHold, on_delete=models.PROTECT, related_name='uses')
    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name='hold_uses')
    quantity = models.PositiveIntegerField()


class InventoryReview(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name='+')
    source = models.CharField(max_length=20)
    model_name = models.CharField(max_length=80, blank=True)
    rows = models.JSONField()


class InventoryDecision(models.Model):
    review = models.ForeignKey(InventoryReview, on_delete=models.PROTECT, related_name='decisions')
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    actor = models.ForeignKey(User, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    action = models.CharField(max_length=10)
    note = models.CharField(max_length=300, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['review','product'], name='one_review_decision')]


class DurationApproval(models.Model):
    minutes = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    approved_by = models.ForeignKey(User, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)


class AcceptanceCheck(models.Model):
    task = models.CharField(max_length=40)
    actor = models.ForeignKey(User, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    result = models.CharField(max_length=10)
    version = models.CharField(max_length=64)
    observation = models.CharField(max_length=500)
