from django.core.management.base import BaseCommand
from django.conf import settings
from files.models import File
import os

MEDIA_ROOT = os.path.abspath(settings.MEDIA_ROOT)

def is_safe_relpath(rel: str) -> bool:
    if not rel:
        return False
    # no absolutas ni con backslash inicial
    if os.path.isabs(rel) or rel.startswith(("/", "\\")):
        return False
    # evitar path traversal
    if ".." in rel.split("/") or ".." in rel.split("\\"):
        return False
    # normaliza y confirma que cae dentro de MEDIA_ROOT
    abs_path = os.path.abspath(os.path.normpath(os.path.join(MEDIA_ROOT, rel)))
    try:
        common = os.path.commonpath([MEDIA_ROOT, abs_path])
    except ValueError:
        return False
    return common == MEDIA_ROOT

class Command(BaseCommand):
    help = (
        "Repara registros de File sin fichero físico. "
        "Por defecto crea placeholders SOLO para paths válidos. "
        "Use --delete para borrar los que faltan. "
        "Use --delete-invalid para borrar registros con path inválido."
    )

    def add_arguments(self, parser):
        parser.add_argument("--delete", action="store_true",
                            help="Borra los registros cuyo fichero falte (en lugar de crear placeholder).")
        parser.add_argument("--delete-invalid", action="store_true",
                            help="Borra registros con path inválido (vacío, absoluto o fuera de MEDIA_ROOT).")

    def handle(self, *args, **opts):
        created = 0
        deleted_missing = 0
        deleted_invalid = 0
        skipped_invalid = 0

        os.makedirs(MEDIA_ROOT, exist_ok=True)

        for f in File.objects.all():
            rel = (f.path or "").replace("\\", "/").strip()

            if not is_safe_relpath(rel):
                if opts["delete_invalid"]:
                    f.delete()
                    deleted_invalid += 1
                else:
                    skipped_invalid += 1
                continue

            abs_path = os.path.abspath(os.path.join(MEDIA_ROOT, rel))
            if os.path.isfile(abs_path):
                continue  # ok, existe

            if opts["delete"]:
                f.delete()
                deleted_missing += 1
                continue

            # crear placeholder seguro
            try:
                os.makedirs(os.path.dirname(abs_path), exist_ok=True)
                with open(abs_path, "w", encoding="utf-8") as fh:
                    fh.write(f"Placeholder para '{f.name}'. Reemplaza este archivo si lo necesitas.\n")
                created += 1
            except PermissionError:
                # si por alguna razón no podemos escribir, no fallamos todo
                skipped_invalid += 1

        self.stdout.write(self.style.SUCCESS(
            f"Placeholders creados: {created} | "
            f"Registros borrados (missing): {deleted_missing} | "
            f"Registros borrados (inválidos): {deleted_invalid} | "
            f"Inválidos ignorados: {skipped_invalid}"
        ))
