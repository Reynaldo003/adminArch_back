from django.core.management.base import BaseCommand
from django.contrib.auth import get_user_model
User = get_user_model()

class Command(BaseCommand):
    def handle(self, *args, **kwargs):
        if not User.objects.filter(username="admin").exists():
            User.objects.create_superuser(username="admin", password="admin123", role="JEFE")
        for u, role in [("jefe","JEFE"), ("conta","CONTADORA"), ("secre","SECRETARIA")]:
            if not User.objects.filter(username=u).exists():
                User.objects.create_user(username=u, password="123456", role=role)
        self.stdout.write(self.style.SUCCESS(
            "Usuarios: admin/admin123 | jefe/123456 | conta/123456 | secre/123456"
        ))
