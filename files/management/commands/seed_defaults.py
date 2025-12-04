# files/management/commands/seed_defaults.py
from django.core.management.base import BaseCommand
from django.contrib.auth import get_user_model

class Command(BaseCommand):
    help = "Crea usuario admin/admin123 si no existe"
    def handle(self, *args, **kwargs):
        U = get_user_model()
        if not U.objects.filter(username="admin").exists():
            U.objects.create_superuser(username="admin", password="admin123", email="admin@example.com", role="JEFE")
            self.stdout.write(self.style.SUCCESS("Usuario admin/admin123 creado (JEFE)."))
        else:
            self.stdout.write("Usuario admin ya existe.")
