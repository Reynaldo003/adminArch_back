# files/views.py
import os
import mimetypes
import shutil

from django.conf import settings
from django.http import FileResponse
from django.db.models import Q, Count
from django.utils import timezone

from rest_framework import viewsets, permissions, decorators, response, status, views
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser

from rest_framework_simplejwt.views import TokenObtainPairView
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from .models import File, Folder, AuditLog
from .serializers import FileSerializer, FolderSerializer, RenameSerializer


def abs_media(rel: str) -> str:
  """Devuelve la ruta absoluta a partir de una ruta relativa en MEDIA_ROOT."""
  return os.path.abspath(os.path.join(settings.MEDIA_ROOT, rel))


def file_exists(rel: str) -> bool:
  try:
    return os.path.isfile(abs_media(rel))
  except Exception:
    return False


class MyTokenSerializer(TokenObtainPairSerializer):
  @classmethod
  def get_token(cls, user):
    t = super().get_token(user)
    t["role"] = user.role
    t["username"] = user.username
    return t


class LoginView(TokenObtainPairView):
  serializer_class = MyTokenSerializer


# ---------- FOLDERS ----------


class FolderViewSet(viewsets.ModelViewSet):
  queryset = Folder.objects.filter(is_deleted=False).order_by("-created_at")
  serializer_class = FolderSerializer
  parser_classes = [JSONParser, FormParser, MultiPartParser]
  permission_classes = [permissions.IsAuthenticated]

  @decorators.action(detail=True, methods=["patch"], url_path="rename")
  def rename(self, request, pk=None):
    folder = self.get_object()
    ser = RenameSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    new_name = ser.validated_data["name"].strip()
    if not new_name:
      return response.Response({"detail": "Nombre inválido"}, status=400)

    old_dir = folder.dir
    folder.name = new_name
    folder.save()  # recalcula dir
    new_dir = folder.dir

    old_abs = abs_media(old_dir)
    new_abs = abs_media(new_dir)

    try:
      if os.path.isdir(old_abs) and old_abs != new_abs:
        os.makedirs(os.path.dirname(new_abs), exist_ok=True)
        os.replace(old_abs, new_abs)
    except Exception:
      pass

    prefix_old = old_dir.rstrip("/") + "/"
    prefix_new = new_dir.rstrip("/") + "/"
    for f in File.objects.filter(path__startswith=prefix_old):
      f.path = f.path.replace(prefix_old, prefix_new, 1)
      f.save(update_fields=["path"])

    return response.Response(FolderSerializer(folder).data, status=200)

  def destroy(self, request, *args, **kwargs):
    """
    Soft delete:
    - Marca la carpeta y todas sus subcarpetas como is_deleted=True.
    - Marca todos los archivos dentro de esa jerarquía como is_deleted=True.
    """
    folder = self.get_object()
    now = timezone.now()

    def mark_folder(f: Folder):
      f.is_deleted = True
      f.deleted_at = now
      f.save(update_fields=["is_deleted", "deleted_at"])
      File.objects.filter(folder=f, is_deleted=False).update(
        is_deleted=True,
        deleted_at=now,
      )
      for child in f.children.filter(is_deleted=False):
        mark_folder(child)

    mark_folder(folder)
    return response.Response(status=status.HTTP_204_NO_CONTENT)


# ---------- FILES ----------


class FileViewSet(viewsets.ModelViewSet):
  queryset = File.objects.filter(is_deleted=False).order_by("name")
  serializer_class = FileSerializer
  permission_classes = [permissions.IsAuthenticated]

  def get_queryset(self):
    qs = super().get_queryset()
    q = self.request.query_params.get("q")
    folder_id = self.request.query_params.get("folder")
    if q:
      qs = qs.filter(Q(name__icontains=q) | Q(path__icontains=q))
    if folder_id:
      qs = qs.filter(folder_id=folder_id)
    return qs

  def destroy(self, request, *args, **kwargs):
    """
    Soft delete de archivos: solo se marca en BD, no se borra el archivo físico.
    """
    instance = self.get_object()
    instance.is_deleted = True
    instance.deleted_at = timezone.now()
    instance.save(update_fields=["is_deleted", "deleted_at"])
    return response.Response(status=status.HTTP_204_NO_CONTENT)

  @decorators.action(detail=True, methods=["get"])
  def download(self, request, pk=None):
    f = self.get_object()
    p = abs_media(f.path)
    if not os.path.isfile(p):
      return response.Response(
        {"detail": "Archivo no encontrado"}, status=404
      )
    AuditLog.objects.create(
      user=request.user, file=f, action=AuditLog.Action.DOWNLOAD
    )
    return FileResponse(
      open(p, "rb"),
      as_attachment=False,
      filename=f.name,
      content_type=f.mime_type,
    )


class RenameFileView(views.APIView):
  permission_classes = [permissions.IsAuthenticated]

  def patch(self, request, pk):
    try:
      f = File.objects.get(pk=pk)
    except File.DoesNotExist:
      return response.Response(
        {"detail": "Archivo no existe"}, status=404
      )

    ser = RenameSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    new_name = ser.validated_data["name"].strip()
    if not new_name:
      return response.Response({"detail": "Nombre inválido"}, status=400)

    old_rel = f.path
    base_dir = "/".join(old_rel.split("/")[:-1])
    new_rel = f"{base_dir}/{new_name}" if base_dir else new_name

    old_abs = abs_media(old_rel)
    new_abs = abs_media(new_rel)
    try:
      if os.path.isfile(old_abs):
        os.makedirs(os.path.dirname(new_abs), exist_ok=True)
        os.replace(old_abs, new_abs)
    except Exception:
      pass

    f.name = new_name
    f.path = new_rel
    f.save()
    return response.Response(FileSerializer(f).data, status=200)


class RenameFolderView(views.APIView):
  permission_classes = [permissions.IsAuthenticated]

  def patch(self, request, pk):
    viewset = FolderViewSet.as_view({"patch": "rename"})
    return viewset(request._request, pk=pk)


class UploadFilesView(views.APIView):
  """
  Sube uno o varios archivos a la carpeta indicada (o raíz si no hay carpeta).
  Acepta campos 'files' (múltiple) o 'file' (uno solo) y el folder puede venir
  por query (?folder=) o en el body.
  """

  parser_classes = [MultiPartParser, FormParser]
  permission_classes = [permissions.IsAuthenticated]

  def post(self, request):
    folder_id = request.query_params.get("folder") or request.data.get("folder")
    if isinstance(folder_id, (list, tuple)):
      folder_id = folder_id[0]
    folder = Folder.objects.filter(pk=folder_id).first() if folder_id else None

    dest_rel = folder.dir if folder else "folders"
    dest_abs = abs_media(dest_rel)
    os.makedirs(dest_abs, exist_ok=True)

    upload_list = (
      request.FILES.getlist("files") or request.FILES.getlist("file")
    )
    if not upload_list:
      return response.Response(
        {"detail": "No se recibió ningún archivo"}, status=400
      )

    created = []
    for up in upload_list:
      safe = up.name
      abs_path = os.path.join(dest_abs, safe)

      size = 0
      with open(abs_path, "wb") as dst:
        for ch in up.chunks():
          dst.write(ch)
          size += len(ch)

      rel_path = f"{dest_rel}/{safe}"
      mime = up.content_type or (
        mimetypes.guess_type(safe)[0] or "application/octet-stream"
      )
      f, _ = File.objects.update_or_create(
        path=rel_path,
        defaults={
          "name": safe,
          "size": size,
          "mime_type": mime,
          "folder": folder,
        },
      )
      created.append(f.id)

    return response.Response({"created": created}, status=201)


class NodesView(views.APIView):
  """
  Lista nodos (carpetas + archivos) de una carpeta o de la papelera:
  - normal: ?folder=<id> o sin folder -> raíz
  - papelera: ?trash=1
  """

  permission_classes = [permissions.IsAuthenticated]

  def get(self, request):
    trash = request.query_params.get("trash")
    if trash in ("1", "true", "True"):
      folder = None
      child_folders = (
        Folder.objects.filter(is_deleted=True)
        .annotate(
          children_count=Count("children"),
          files_count=Count("files"),
        )
        .order_by("name")
      )
      files_qs = File.objects.filter(is_deleted=True).order_by("name")
    else:
      folder_id = request.query_params.get("folder")
      if folder_id in (None, "", "null"):
        folder = None
        child_folders = (
          Folder.objects.filter(
            parent__isnull=True,
            is_deleted=False,
          )
          .annotate(
            children_count=Count("children"),
            files_count=Count("files"),
          )
          .order_by("name")
        )
        files_qs = File.objects.filter(
          folder__isnull=True,
          is_deleted=False,
        ).order_by("name")
      else:
        folder = Folder.objects.filter(
          pk=folder_id, is_deleted=False
        ).first()
        if not folder:
          return response.Response(
            {"detail": "Carpeta no existe"}, status=404
          )
        child_folders = (
          folder.children.filter(is_deleted=False)
          .annotate(
            children_count=Count("children"),
            files_count=Count("files"),
          )
          .order_by("name")
        )
        files_qs = File.objects.filter(
          folder=folder, is_deleted=False
        ).order_by("name")

    files = [f for f in files_qs if file_exists(f.path)]

    data = {
      "folder": FolderSerializer(folder).data if folder else None,
      "folders": FolderSerializer(child_folders, many=True).data,
      "files": FileSerializer(files, many=True).data,
    }
    return response.Response(data, status=200)

from rest_framework.permissions import IsAuthenticated


class HardDeleteFileView(views.APIView):
    """
    Borra definitivamente un archivo:
    - Elimina el archivo físico de MEDIA_ROOT.
    - Elimina el registro de la BD.
    """
    permission_classes = [IsAuthenticated]

    def delete(self, request, pk):
        from .models import File  # por si arriba hay imports circulares

        try:
            f = File.objects.get(pk=pk)
        except File.DoesNotExist:
            return response.Response({"detail": "Archivo no existe"}, status=404)

        abs_path = abs_media(f.path)
        if os.path.isfile(abs_path):
            try:
                os.remove(abs_path)
            except Exception:
                # si falla, seguimos eliminando de BD
                pass

        f.delete()
        return response.Response(status=status.HTTP_204_NO_CONTENT)


class HardDeleteFolderView(views.APIView):
    """
    Borra definitivamente una carpeta y todo su contenido (subcarpetas y archivos).
    """
    permission_classes = [IsAuthenticated]

    def delete(self, request, pk):
        from .models import Folder, File

        try:
            folder = Folder.objects.get(pk=pk)
        except Folder.DoesNotExist:
            return response.Response({"detail": "Carpeta no existe"}, status=404)

        def purge_folder(f: Folder):
            # Archivos directos de esta carpeta
            for file_obj in f.files.all():
                abs_path = abs_media(file_obj.path)
                if os.path.isfile(abs_path):
                    try:
                        os.remove(abs_path)
                    except Exception:
                        pass
                file_obj.delete()

            # Subcarpetas
            for child in f.children.all():
                purge_folder(child)

            # Carpetas físicas
            dir_abs = abs_media(f.dir)
            shutil.rmtree(dir_abs, ignore_errors=True)

            # Carpeta en BD
            f.delete()

        purge_folder(folder)
        return response.Response(status=status.HTTP_204_NO_CONTENT)
# al final de files/views.py, después de NodesView
class RestoreFileView(views.APIView):
    """
    Restaura un archivo desde la papelera:
    - is_deleted = False
    - deleted_at = None
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        try:
            f = File.objects.get(pk=pk)
        except File.DoesNotExist:
            return response.Response({"detail": "Archivo no existe"}, status=404)

        if not f.is_deleted:
            # ya está activo
            return response.Response(FileSerializer(f).data, status=200)

        f.is_deleted = False
        f.deleted_at = None
        f.save(update_fields=["is_deleted", "deleted_at"])
        return response.Response(FileSerializer(f).data, status=200)


class RestoreFolderView(views.APIView):
    """
    Restaura una carpeta (y todo su contenido) desde la papelera.
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        try:
            folder = Folder.objects.get(pk=pk)
        except Folder.DoesNotExist:
            return response.Response({"detail": "Carpeta no existe"}, status=404)

        def restore_folder(f: Folder):
            if f.is_deleted:
                f.is_deleted = False
                f.deleted_at = None
                f.save(update_fields=["is_deleted", "deleted_at"])

            # restaurar archivos directos de la carpeta
            f.files.filter(is_deleted=True).update(
                is_deleted=False,
                deleted_at=None,
            )

            # recursivo en subcarpetas
            for child in f.children.all():
                restore_folder(child)

        restore_folder(folder)
        return response.Response(FolderSerializer(folder).data, status=200)
