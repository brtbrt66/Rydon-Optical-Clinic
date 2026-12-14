from datetime import timedelta
from django.core.management.base import BaseCommand
from django.utils import timezone
from clinic.models import AuthWindow
class Command(BaseCommand):
    help='Remove expired authentication rate-limit buckets older than two days.'
    def handle(self,*args,**options):
        count,_=AuthWindow.objects.filter(created_at__lt=timezone.now()-timedelta(days=2)).delete()
        self.stdout.write(f'Removed {count} expired rate-limit buckets.')
