from django.db import models
from django.contrib.auth.models import AbstractUser
from django.utils.text import slugify
from django.conf import settings
import os

class User(AbstractUser):
    class Role(models.TextChoices):
        JEFE = "JEFE", "Jefe"
        CONTADORA = "CONTADORA", "Contadora"
        SECRETARIA = "SECRETARIA", "Secretaria"
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.SECRETARIA)

class Folder(models.Model):
    code = models.CharField(max_length=50, unique=True, null=True, blank=True)
    name = models.CharField(max_length=255)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.CASCADE, related_name="children")
    dir = models.CharField(max_length=1024, unique=True, blank=True)  # ruta relativa en storage/
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        # Evita duplicados de nombre dentro del mismo padre
        constraints = [
            models.UniqueConstraint(fields=["parent", "name"], name="uniq_folder_sibling_name")
        ]

    def __str__(self):
        return f"{self.code} - {self.name}" if self.code else self.name

    @staticmethod
    def build_dir(name: str, parent: "Folder" = None, code: str | None = None) -> str:
        base = slugify(name)
        if parent:
            return f"{parent.dir}/{base}"
        prefix = f"{code}-" if code else ""
        return f"folders/{prefix}{base}"

    def save(self, *args, **kwargs):
        # Si ya existía, guarda su dir anterior para intentar mover
        old_dir = None
        if self.pk:
            try:
                old_dir = Folder.objects.get(pk=self.pk).dir
            except Folder.DoesNotExist:
                pass

        # Recalcula SIEMPRE la ruta en función de parent/code/name
        self.dir = Folder.build_dir(self.name, self.parent, self.code)
        super().save(*args, **kwargs)

        # Asegurar carpeta física
        abs_dir = os.path.join(settings.MEDIA_ROOT, self.dir)
        os.makedirs(abs_dir, exist_ok=True)

        # Si cambió la ruta, intenta mover físicamente la carpeta anterior
        if old_dir and old_dir != self.dir:
            old_abs = os.path.join(settings.MEDIA_ROOT, old_dir)
            if os.path.exists(old_abs) and not os.path.samefile(old_abs, abs_dir):
                os.makedirs(os.path.dirname(abs_dir), exist_ok=True)
                try:
                    os.replace(old_abs, abs_dir)  # mueve/renombra
                except Exception:
                    # si falla, lo dejamos; el indexador resolverá el contenido
                    pass

class File(models.Model):
    # ruta relativa dentro de storage/ (MEDIA_ROOT)
    path = models.CharField(max_length=1024, unique=True)
    name = models.CharField(max_length=255)
    size = models.BigIntegerField(default=0)
    mime_type = models.CharField(max_length=255, db_index=True)
    etag = models.CharField(max_length=64, blank=True)
    version = models.PositiveIntegerField(default=1)
    folder = models.ForeignKey(Folder, null=True, blank=True, on_delete=models.SET_NULL, related_name="files")
    updated_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)

class AuditLog(models.Model):
    class Action(models.TextChoices):
        LIST="LIST","List"; VIEW="VIEW","View"; DOWNLOAD="DOWNLOAD","Download"
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    file = models.ForeignKey(File, on_delete=models.SET_NULL, null=True)
    action = models.CharField(max_length=20, choices=Action.choices)
    ip = models.GenericIPAddressField(null=True, blank=True)
    ua = models.CharField(max_length=512, blank=True)
    ts = models.DateTimeField(auto_now_add=True)
