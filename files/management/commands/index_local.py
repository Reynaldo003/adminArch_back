import os, hashlib, mimetypes
from django.core.management.base import BaseCommand
from django.conf import settings
from files.models import File, Folder
from files.utils import ensure_folder_by_rel_dir, upsert_file, FOLDERS_ROOT
import os

def calc_etag(path, chunk=1024*1024):
    h = hashlib.md5()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b: break
            h.update(b)
    return h.hexdigest()

class Command(BaseCommand):
    help = "Sincroniza BD con el contenido de MEDIA_ROOT/folders (crea/actualiza/elimina)."

    def handle(self, *args, **kwargs):
        media = settings.MEDIA_ROOT
        folders_root = FOLDERS_ROOT
        if not os.path.isdir(folders_root):
            self.stdout.write(self.style.WARNING("No existe storage/folders; creando..."))
            os.makedirs(folders_root, exist_ok=True)

        # 1) Escanear físico → asegurar Folders y Files
        seen_files = set()
        seen_folders = set(["folders"])  # raíz lógica

        for root, dirs, files in os.walk(folders_root):
            rel_dir = os.path.relpath(root, media).replace("\\", "/")  # p.ej. folders/planos-c001/planitos
            if rel_dir == ".":
                rel_dir = "folders"
            if rel_dir.startswith("."):
                # por seguridad, ignora rutas raras
                continue

            # asegurar cadena de folders para rel_dir (excepto la raíz "folders")
            if rel_dir != "folders":
                folder = ensure_folder_by_rel_dir(rel_dir)
                seen_folders.add(rel_dir)
            else:
                folder = None  # raíz no es un Folder en BD

            # files
            for fname in files:
                if fname.startswith("~$"):   # ignora temporales de Office
                    continue
                rel_path = f"{rel_dir}/{fname}" if rel_dir != "folders" else f"folders/{fname}"
                if folder is None:
                    # archivo directamente bajo folders/ → no registramos Folder, pero puedes
                    # crear uno "genérico" si lo prefieres
                    continue
                upsert_file(rel_path, folder)
                seen_files.add(rel_path)

        # 2) Eliminar Files huérfanos (existen en BD pero no en disco)
        deleted_files = 0
        for f in File.objects.all():
            abs_path = os.path.join(media, f.path.replace("/", os.sep))
            if not os.path.exists(abs_path):
                f.delete()
                deleted_files += 1

        # 3) Eliminar Folders huérfanos (no existen en disco)
        deleted_folders = 0
        for fol in Folder.objects.all():
            if fol.dir not in seen_folders and not os.path.isdir(os.path.join(media, fol.dir.replace("/", os.sep))):
                # Borra solo si no tiene hijos ni files
                if not Folder.objects.filter(parent=fol).exists() and not File.objects.filter(folder=fol).exists():
                    fol.delete()
                    deleted_folders += 1

        self.stdout.write(self.style.SUCCESS(
            f"Indexación terminada. Archivos eliminados: {deleted_files}, Folders eliminados: {deleted_folders}"
        ))
