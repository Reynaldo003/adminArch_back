from django.core.management.base import BaseCommand
from django.conf import settings
from django.utils import timezone
import os
from files.models import Folder, File

class Command(BaseCommand):
    help = "Crea una carpeta y archivos de demo en MEDIA_ROOT para pruebas."

    def handle(self, *args, **kwargs):
        os.makedirs(settings.MEDIA_ROOT, exist_ok=True)
        root_dir = "folders"
        os.makedirs(os.path.join(settings.MEDIA_ROOT, root_dir), exist_ok=True)

        folder, _ = Folder.objects.get_or_create(name="Documentación", parent=None, defaults={"code":"doc"})
        demo_abs = os.path.join(settings.MEDIA_ROOT, folder.dir)
        os.makedirs(demo_abs, exist_ok=True)

        # crea un archivo de texto
        txt_name = "README_demo.txt"
        txt_rel = f"{folder.dir}/{txt_name}"
        with open(os.path.join(demo_abs, txt_name), "w", encoding="utf-8") as f:
            f.write("Archivo de demostración para descargar y renombrar.\n")

        File.objects.update_or_create(
            path=txt_rel,
            defaults={"name": txt_name, "size": os.path.getsize(os.path.join(demo_abs, txt_name)), "mime_type": "text/plain", "folder": folder},
        )

        self.stdout.write(self.style.SUCCESS("Archivos de demo creados."))
