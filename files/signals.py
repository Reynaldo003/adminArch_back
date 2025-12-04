# files/signals.py
import os, shutil
from django.conf import settings
from django.db.models.signals import post_delete
from django.dispatch import receiver
from .models import File, Folder

def safe_join_media(rel_path: str) -> str:
    """Une MEDIA_ROOT + ruta relativa y asegura que queda dentro de MEDIA_ROOT."""
    base = os.path.abspath(settings.MEDIA_ROOT)
    abs_path = os.path.abspath(os.path.join(base, rel_path))
    # Seguridad: no permitir salir de MEDIA_ROOT
    if os.path.commonpath([base, abs_path]) != base:
        raise ValueError("Ruta fuera de MEDIA_ROOT")
    return abs_path

@receiver(post_delete, sender=File)
def delete_physical_file(sender, instance: File, **kwargs):
    if instance.path:
        try:
            abs_path = safe_join_media(instance.path)
            if os.path.isfile(abs_path):
                os.remove(abs_path)
        except Exception:
            # No interrumpimos el flujo si falla
            pass

@receiver(post_delete, sender=Folder)
def delete_physical_folder(sender, instance: Folder, **kwargs):
    if instance.dir:
        try:
            abs_dir = safe_join_media(instance.dir)
            # Borra todo el árbol de esa carpeta (los Files ya dispararon su post_delete)
            if os.path.isdir(abs_dir):
                shutil.rmtree(abs_dir, ignore_errors=True)
        except Exception:
            pass
