# files/utils.py
import os, hashlib, mimetypes
from django.conf import settings
from .models import Folder, File

FOLDERS_ROOT = os.path.join(settings.MEDIA_ROOT, "folders")

def slug_to_code(slug: str) -> str:
    return slug.replace(" ", "-").upper()[:20]

def _norm_rel_dir(rel_dir: str) -> str:
    """Normaliza la ruta relativa y quita el prefijo 'folders/' si viene incluido."""
    rel = rel_dir.replace("\\", "/").strip("/")
    if rel == "" or rel == "folders":
        return ""  # raíz
    if rel.startswith("folders/"):
        rel = rel[len("folders/"):]
    return rel  # p.ej. 'planos-c001/planitos'

def ensure_folder_by_rel_dir(rel_dir: str):
    """
    Asegura que existan todos los ancestros de rel_dir dentro de 'folders'.
    - Tolera registros previos con el mismo (parent, name) aunque tuvieran otro 'dir'.
    - Si encuentra (parent, name), lo reutiliza y, si su 'dir' no coincide, lo actualiza.
    """
    rel = _norm_rel_dir(rel_dir)
    if rel == "":
        return None

    parts = [p for p in rel.split("/") if p]
    parent = None
    cur_path = "folders"

    for part in parts:
        cur_path = f"{cur_path}/{part}"
        code = slug_to_code(part)

        # 1) ¿Ya existe por (parent, name)?
        by_parent_name = Folder.objects.filter(parent=parent, name=part).first()
        if by_parent_name:
            # Si existe pero su dir no coincide, lo corregimos
            if by_parent_name.dir != cur_path:
                by_parent_name.dir = cur_path
                by_parent_name.save(update_fields=["dir"])
            folder = by_parent_name
        else:
            # 2) ¿Existe por 'dir'?
            by_dir = Folder.objects.filter(dir=cur_path).first()
            if by_dir:
                folder = by_dir
                # Si por alguna razón el parent o name no coinciden, los alineamos
                changed = False
                if folder.parent_id != (parent.id if parent else None):
                    folder.parent = parent
                    changed = True
                if folder.name != part:
                    folder.name = part
                    changed = True
                if changed:
                    folder.save(update_fields=["parent", "name"])
            else:
                # 3) Crear
                folder = Folder.objects.create(
                    dir=cur_path,
                    name=part,
                    code=code,
                    parent=parent,
                )

        parent = folder

    return parent

def file_etag_and_size(abs_path: str):
    md5 = hashlib.md5()
    size = 0
    with open(abs_path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            md5.update(chunk)
            size += len(chunk)
    return md5.hexdigest(), size

def upsert_file(rel_path: str, folder: Folder):
    rel_path = rel_path.replace("\\", "/")
    abs_path = os.path.join(settings.MEDIA_ROOT, rel_path.replace("/", os.sep))
    if not os.path.exists(abs_path):
        return
    name = os.path.basename(abs_path)
    etag, size = file_etag_and_size(abs_path)
    mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
    File.objects.update_or_create(
        path=rel_path,
        defaults={
            "name": name,
            "size": size,
            "mime_type": mime,
            "etag": etag,
            "folder": folder,
        },
    )
