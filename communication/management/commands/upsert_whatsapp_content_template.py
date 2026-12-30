from django.core.management.base import BaseCommand, CommandError

from communication.models import WhatsAppContentTemplate


class Command(BaseCommand):
    help = "Register or update a Meta-approved WhatsApp Content SID for teacher send."

    def add_arguments(self, parser):
        parser.add_argument("--name", required=True)
        parser.add_argument("--sid", required=True)
        parser.add_argument("--label", default="")
        parser.add_argument("--inactive", action="store_true")

    def handle(self, *args, **options):
        name = (options["name"] or "").strip()
        sid = (options["sid"] or "").strip()
        if not name or not sid:
            raise CommandError("name and sid are required")
        if not sid.startswith("HX") or len(sid) != 34:
            raise CommandError("sid must be a 34-character Twilio Content SID starting with HX")

        tpl, _ = WhatsAppContentTemplate.objects.get_or_create(name=name)
        tpl.content_sid = sid
        if options["label"]:
            tpl.label = options["label"]
        tpl.is_active = not options["inactive"]
        tpl.save()
        self.stdout.write(self.style.SUCCESS(f"Saved {tpl.name} → {tpl.content_sid} active={tpl.is_active}"))
