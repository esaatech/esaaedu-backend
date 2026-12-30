import uuid
from string import Formatter

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils.text import slugify


class SmsRoutingLog(models.Model):
    """
    SMS delivery/routing memory for masked Twilio number flows.
    Outbound rows support reply matching; inbound rows record student texts.
    """

    class Direction(models.TextChoices):
        INBOUND = "inbound", "Inbound"
        OUTBOUND = "outbound", "Outbound"

    class InboundRouting(models.TextChoices):
        PENDING = "pending", "Pending"
        ROUTED = "routed", "Routed"
        GENERIC_ADMIN = "generic_admin", "Generic / admin"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    twilio_number = models.CharField(
        max_length=20,
        help_text="Our Twilio number (To on inbound, From on outbound) in E.164.",
    )
    student_phone = models.CharField(
        max_length=20,
        db_index=True,
        help_text="Family/student number (From on inbound, To on outbound), E.164.",
    )
    teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="sms_routing_logs",
        limit_choices_to={"role": "teacher"},
        null=True,
        blank=True,
        help_text="Teacher on outbound; set on inbound after routing (optional until processed).",
    )
    course = models.ForeignKey(
        "courses.Course",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sms_routing_logs",
        help_text="Course context for outbound and routed inbound.",
    )
    course_class = models.ForeignKey(
        "courses.Class",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sms_routing_logs",
    )
    inbound_routing = models.CharField(
        max_length=20,
        choices=InboundRouting.choices,
        null=True,
        blank=True,
        help_text="Inbound only: pending until routing runs; routed if matched to prior outbound; generic_admin otherwise. Null for outbound.",
    )
    direction = models.CharField(max_length=10, choices=Direction.choices)
    body = models.TextField(help_text="Message text as sent/received (after branding for outbound).")
    twilio_message_sid = models.CharField(
        max_length=34,
        unique=True,
        null=True,
        blank=True,
        help_text="Twilio Message SID for idempotency and support.",
    )
    related_outbound = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="inbound_replies",
        limit_choices_to={"direction": Direction.OUTBOUND},
        help_text="Inbound only: outbound row this SMS replies to when correlation succeeds.",
    )
    read_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text=(
            "Inbound only: when this inbound SMS was read or acknowledged in the UI "
            "(null while still notifying). Applies to every inbound row; who may set it depends on routing "
            "(e.g. assigned teacher, admin for generic handling)."
        ),
    )
    delivery_status = models.CharField(
        max_length=24,
        blank=True,
        default="",
        help_text=(
            "Outbound only: Twilio MessageStatus (e.g. queued, sent, delivered, undelivered, failed). "
            "Updated from the REST response and the status callback webhook."
        ),
    )
    delivery_error_code = models.CharField(
        max_length=32,
        blank=True,
        default="",
        help_text="Outbound only: Twilio ErrorCode when delivery failed or was not completed.",
    )
    delivery_error_message = models.CharField(
        max_length=500,
        blank=True,
        default="",
        help_text="Outbound only: optional provider error text.",
    )
    delivery_updated_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="When delivery_status was last updated (send response or status callback).",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "sms_routing_logs"
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["student_phone", "-created_at"],
                name="sms_routing_student_a140fb_idx",
            ),
            models.Index(
                fields=["teacher", "direction", "read_at"],
                name="sms_rt_tch_dir_read_idx",
            ),
            models.Index(
                fields=["direction", "delivery_status", "delivery_updated_at"],
                name="sms_rt_dir_deliver_idx",
            ),
        ]

    def __str__(self):
        return f"SMS {self.direction} {self.student_phone} @ {self.created_at}"


class MessageTemplate(models.Model):
    """
    Reusable outbound copy per channel (SMS, email, WhatsApp, …).
    body_template uses Python format placeholders, e.g. {course_title} for Course.title.
    """

    class Channel(models.TextChoices):
        SMS = "sms", "SMS"
        EMAIL = "email", "Email"
        WHATSAPP = "whatsapp", "WhatsApp"

    CHANNEL_ALLOWED_VARIABLES = {
        Channel.SMS: ("course_title", "student_name"),
        Channel.EMAIL: ("course_title", "student_name"),
        Channel.WHATSAPP: ("course_title", "student_name"),
    }

    channel = models.CharField(max_length=20, choices=Channel.choices, db_index=True)
    slug = models.SlugField(
        max_length=80,
        help_text="Stable id per channel (e.g. class-started).",
    )
    label = models.CharField(max_length=200, help_text="Short title in teacher/admin UI.")
    body_template = models.TextField(
        help_text="Body with placeholders, e.g. Hello — {course_title} has started.",
    )
    subject_template = models.CharField(
        max_length=200,
        blank=True,
        default="",
        help_text="Optional; used when channel is email.",
    )
    variables = models.JSONField(
        default=list,
        help_text='List of placeholder names the client must supply, e.g. ["course_title"].',
    )
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(
        default=0,
        help_text="Lower numbers appear first in lists.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "message_templates"
        ordering = ["channel", "sort_order", "label"]
        unique_together = [["channel", "slug"]]
        indexes = [
            models.Index(
                fields=["channel", "is_active", "sort_order"],
                name="message_tem_channel_ffe528_idx",
            ),
        ]

    def __str__(self):
        return f"{self.get_channel_display()}: {self.label} ({self.slug})"

    @classmethod
    def allowed_variables_for_channel(cls, channel: str) -> tuple[str, ...]:
        return cls.CHANNEL_ALLOWED_VARIABLES.get(channel, ())

    def _extract_variables(self) -> list[str]:
        vars_found: set[str] = set()
        for _, field_name, _, _ in Formatter().parse(self.body_template or ""):
            if not field_name:
                continue
            # Keep simple names only. Attribute/index expressions are unsupported.
            cleaned = field_name.strip()
            if cleaned:
                vars_found.add(cleaned)
        return sorted(vars_found)

    def clean(self):
        extracted = self._extract_variables()
        allowed = set(self.allowed_variables_for_channel(self.channel))
        unknown = sorted(v for v in extracted if v not in allowed)
        if unknown:
            raise ValidationError(
                {
                    "body_template": (
                        f"Unsupported variables: {', '.join(unknown)}. "
                        f"Allowed variables: {', '.join(sorted(allowed))}."
                    )
                }
            )
        # Derived from template body to avoid manual drift.
        self.variables = extracted

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify((self.label or "").strip())[:80] or "template"
            candidate = base
            i = 2
            while MessageTemplate.objects.filter(channel=self.channel, slug=candidate).exclude(
                pk=self.pk
            ).exists():
                suffix = f"-{i}"
                candidate = f"{base[: max(1, 80 - len(suffix))]}{suffix}"
                i += 1
            self.slug = candidate
        self.full_clean()
        return super().save(*args, **kwargs)


class WhatsAppMessagingSettings(models.Model):
    """Singleton: global WhatsApp handler default."""

    class DefaultHandlerMode(models.TextChoices):
        MUSE = "muse", "Muse"
        BACKEND_AGENT = "backend_agent", "Agent"
        MANUAL = "manual", "Manual"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    default_handler_mode = models.CharField(
        max_length=20,
        choices=DefaultHandlerMode.choices,
        default=DefaultHandlerMode.MUSE,
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "whatsapp_messaging_settings"
        verbose_name = "WhatsApp messaging settings"

    @classmethod
    def get_solo(cls):
        row = cls.objects.first()
        if row:
            return row
        return cls.objects.create()

    def __str__(self):
        return f"WhatsApp settings (default={self.default_handler_mode})"


class WhatsAppConversation(models.Model):
    """One thread per parent WhatsApp number (academy sender)."""

    class HandlerModeOverride(models.TextChoices):
        MUSE = "muse", "Muse"
        BACKEND_AGENT = "backend_agent", "Agent"
        MANUAL = "manual", "Manual"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        NEEDS_HUMAN = "needs_human", "Needs human"
        CLOSED = "closed", "Closed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    parent_phone_e164 = models.CharField(max_length=20, db_index=True, unique=True)
    profile_name = models.CharField(max_length=120, blank=True, default="")
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="whatsapp_conversations",
        limit_choices_to={"role": "student"},
    )
    handler_mode_override = models.CharField(
        max_length=20,
        choices=HandlerModeOverride.choices,
        blank=True,
        default="",
        help_text="Empty = use global default.",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.OPEN,
    )
    escalation_note = models.TextField(blank=True, default="")
    last_inbound_at = models.DateTimeField(null=True, blank=True)
    last_outbound_at = models.DateTimeField(null=True, blank=True)
    opted_out_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "whatsapp_conversations"
        ordering = ["-last_inbound_at", "-created_at"]

    def __str__(self):
        return f"WhatsApp {self.parent_phone_e164}"


class WhatsAppHandlerModeAudit(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    conversation = models.ForeignKey(
        WhatsAppConversation,
        on_delete=models.CASCADE,
        related_name="handler_mode_audits",
    )
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    from_mode = models.CharField(max_length=40, blank=True, default="")
    to_mode = models.CharField(max_length=40, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "whatsapp_handler_mode_audits"
        ordering = ["-created_at"]


class WhatsAppMessage(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    conversation = models.ForeignKey(
        WhatsAppConversation,
        on_delete=models.CASCADE,
        related_name="messages",
    )

    class Direction(models.TextChoices):
        INBOUND = "inbound", "Inbound"
        OUTBOUND = "outbound", "Outbound"

    class SentBy(models.TextChoices):
        PARENT = "parent", "Parent"
        MUSE = "muse", "Muse"
        BACKEND_AGENT = "backend_agent", "Backend agent"
        HUMAN = "human", "Human"
        TEACHER = "teacher", "Teacher"
        SYSTEM = "system", "System"

    class DeliveryStatus(models.TextChoices):
        RECEIVED = "received", "Received"
        QUEUED = "queued", "Queued"
        SENT = "sent", "Sent"
        DELIVERED = "delivered", "Delivered"
        READ = "read", "Read"
        FAILED = "failed", "Failed"
        UNDELIVERED = "undelivered", "Undelivered"

    direction = models.CharField(max_length=10, choices=Direction.choices)
    twilio_message_sid = models.CharField(max_length=34, unique=True, null=True, blank=True)
    body = models.TextField(blank=True, default="")
    media = models.JSONField(default=list, blank=True)
    sent_by = models.CharField(max_length=20, choices=SentBy.choices, blank=True, default="")
    status = models.CharField(
        max_length=20,
        choices=DeliveryStatus.choices,
        default=DeliveryStatus.RECEIVED,
    )
    error_code = models.CharField(max_length=32, blank=True, default="")
    error_message = models.CharField(max_length=500, blank=True, default="")
    template_name = models.CharField(max_length=80, blank=True, default="")
    read_at = models.DateTimeField(null=True, blank=True)
    handled_at = models.DateTimeField(null=True, blank=True)
    handled_by = models.CharField(max_length=20, blank=True, default="")
    claimed_by = models.CharField(max_length=20, blank=True, default="")
    claimed_at = models.DateTimeField(null=True, blank=True)
    in_reply_to = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="replies",
    )
    teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="whatsapp_messages_sent",
        limit_choices_to={"role": "teacher"},
    )
    course = models.ForeignKey(
        "courses.Course",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="whatsapp_messages",
    )
    course_class = models.ForeignKey(
        "courses.Class",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="whatsapp_messages",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "whatsapp_messages"
        ordering = ["created_at"]
        indexes = [
            models.Index(fields=["conversation", "created_at"], name="wa_msg_conv_created_idx"),
            models.Index(
                fields=["direction", "handled_at", "claimed_at"],
                name="wa_msg_pending_idx",
            ),
        ]


class WhatsAppContentTemplate(models.Model):
    """Registry: template_name → Twilio Content SID (Meta-approved)."""

    name = models.SlugField(max_length=80, unique=True)
    content_sid = models.CharField(max_length=34, blank=True, default="")
    variables = models.JSONField(
        default=list,
        blank=True,
        help_text=(
            'Twilio ContentVariables mapping, e.g. '
            '[{"key":"1","source":"student_name"},{"key":"2","source":"course_title"}].'
        ),
    )
    body_template = models.TextField(
        blank=True,
        default="",
        help_text="Approved WhatsApp body with {{1}} / {{2}} placeholders, used for teacher preview.",
    )
    label = models.CharField(max_length=200, blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "whatsapp_content_templates"

    def __str__(self):
        return self.name


class WhatsAppBridgeIdempotency(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    idempotency_key = models.CharField(max_length=128)
    conversation = models.ForeignKey(WhatsAppConversation, on_delete=models.CASCADE)
    response_payload = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "whatsapp_bridge_idempotency"
        unique_together = [["idempotency_key", "conversation"]]
