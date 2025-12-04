# files/views.py
import os, hashlib, mimetypes
from django.conf import settings
from django.http import FileResponse
from django.db.models import Q, Count
from rest_framework import viewsets, permissions, decorators, response, status, views
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework_simplejwt.views import TokenObtainPairView
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from .models import File, Folder, AuditLog
from .serializers import FileSerializer, FolderSerializer, RenameSerializer

def abs_media(rel):  # rel -> ruta relativa dentro de MEDIA_ROOT
    return os.path.abspath(os.path.join(settings.MEDIA_ROOT, rel))

def file_exists(rel):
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

# --------- Folders ----------
class FolderViewSet(viewsets.ModelViewSet):
    queryset = Folder.objects.all().order_by("-created_at")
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

        for f in File.objects.filter(folder=folder):
            if f.path.startswith(old_dir + "/"):
                f.path = f.path.replace(old_dir + "/", new_dir + "/", 1)
                f.save()

        return response.Response(FolderSerializer(folder).data, status=200)

# --------- Files ----------
class FileViewSet(viewsets.ModelViewSet):
    queryset = File.objects.all().order_by("name")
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
        instance = self.get_object()
        try:
            p = abs_media(instance.path)
            if os.path.isfile(p):
                os.remove(p)
        except Exception:
            pass
        return super().destroy(request, *args, **kwargs)

    @decorators.action(detail=True, methods=["get"])
    def download(self, request, pk=None):
        f = self.get_object()
        p = abs_media(f.path)
        if not os.path.isfile(p):
            return response.Response({"detail": "Archivo no encontrado"}, status=404)
        AuditLog.objects.create(user=request.user, file=f, action=AuditLog.Action.DOWNLOAD)
        return FileResponse(open(p, "rb"), as_attachment=False, filename=f.name, content_type=f.mime_type)

class RenameFileView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]
    def patch(self, request, pk):
        try:
            f = File.objects.get(pk=pk)
        except File.DoesNotExist:
            return response.Response({"detail": "Archivo no existe"}, status=404)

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
            # si falla el move, dejamos el fichero como esté, pero renombramos en BD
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
    parser_classes = [MultiPartParser, FormParser]
    permission_classes = [permissions.IsAuthenticated]
    def post(self, request):
        folder_id = request.query_params.get("folder")
        folder = Folder.objects.filter(pk=folder_id).first() if folder_id else None
        dest_rel = folder.dir if folder else "folders"
        dest_abs = abs_media(dest_rel)
        os.makedirs(dest_abs, exist_ok=True)

        created = []
        for up in request.FILES.getlist("files"):
            safe = up.name
            abs_path = os.path.join(dest_abs, safe)

            size = 0
            with open(abs_path, "wb") as dst:
                for ch in up.chunks():
                    dst.write(ch)
                    size += len(ch)

            rel_path = f"{dest_rel}/{safe}"
            mime = up.content_type or (mimetypes.guess_type(safe)[0] or "application/octet-stream")
            f, _ = File.objects.update_or_create(
                path=rel_path,
                defaults={"name": safe, "size": size, "mime_type": mime, "folder": folder},
            )
            created.append(f.id)

        return response.Response({"created": created}, status=201)

class NodesView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]
    def get(self, request):
        folder_id = request.query_params.get("folder")
        if folder_id in (None, "", "null"):
            folder = None
            child_folders = Folder.objects.filter(parent__isnull=True).annotate(
                children_count=Count("children"), files_count=Count("files")
            ).order_by("name")
            files_qs = File.objects.filter(folder__isnull=True).order_by("name")
        else:
            folder = Folder.objects.filter(pk=folder_id).first()
            if not folder:
                return response.Response({"detail": "Carpeta no existe"}, status=404)
            child_folders = folder.children.annotate(
                children_count=Count("children"), files_count=Count("files")
            ).order_by("name")
            files_qs = File.objects.filter(folder=folder).order_by("name")

        # FILTRO: solo archivos que EXISTEN físicamente
        files = [f for f in files_qs if file_exists(f.path)]

        data = {
            "folder": FolderSerializer(folder).data if folder else None,
            "folders": FolderSerializer(child_folders, many=True).data,
            "files": FileSerializer(files, many=True).data,
        }
        return response.Response(data, status=200)
