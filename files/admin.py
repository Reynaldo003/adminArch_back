from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from .models import User, File, AuditLog, Folder
from django.contrib import admin, messages
from django.shortcuts import redirect
from django.urls import path, reverse
from django.utils.html import format_html
from django.conf import settings
import os, hashlib, mimetypes

from .models import User, File, AuditLog, Folder
from .forms import UploadToFolderForm

@admin.register(User)
class UserAdmin(BaseUserAdmin):
    fieldsets = BaseUserAdmin.fieldsets + (("Rol MSVO", {"fields": ("role",)}),)
    list_display = ("username","email","first_name","last_name","role","is_staff")
    list_filter = BaseUserAdmin.list_filter + ("role",)

@admin.register(File)
class FileAdmin(admin.ModelAdmin):
    list_display = ("name","mime_type","size","path","folder","updated_at")
    search_fields = ("name","path","mime_type","folder__code","folder__name")
    list_filter = ("mime_type",)
    ordering = ("name",)
    # ← SIN overrides: vuelve a aparecer “Agregar File +”

@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("user","file","action","ts","ip")
    search_fields = ("user__username","file__name","ip","ua")
    list_filter = ("action","ts")
    ordering = ("-ts",)

def ensure_unique_name(dir_abs: str, filename: str) -> str:
    name, ext = os.path.splitext(filename)
    candidate = filename
    i = 1
    while os.path.exists(os.path.join(dir_abs, candidate)):
        candidate = f"{name}_{i}{ext}"
        i += 1
    return candidate


@admin.register(Folder)
class FolderAdmin(admin.ModelAdmin):
    list_display = ("code","name","parent","dir","created_at","upload_link")
    search_fields = ("code","name","dir")
    ordering = ("-created_at",)
    readonly_fields = ("dir",)
    change_form_template = "admin/files/folder/change_form.html"  # añade botón

    def upload_link(self, obj):
        url = reverse("admin:files_folder_upload", args=[obj.pk])
        return format_html('<a class="button" href="{}">Subir archivos</a>', url)
    upload_link.short_description = "Acción"

    # --- URL extra del admin para subir ---
    def get_urls(self):
        urls = super().get_urls()
        extra = [
            path(
                "<path:object_id>/upload/",
                self.admin_site.admin_view(self.upload_view),
                name="files_folder_upload",
            )
        ]
        return extra + urls

    def upload_view(self, request, object_id):
        obj = self.get_object(request, object_id)
        if obj is None:
            messages.error(request, "Folder no encontrado.")
            return redirect("admin:files_folder_changelist")

        if not request.user.is_staff:
            messages.error(request, "No autorizado.")
            return redirect("admin:files_folder_change", object_id)

        from django.template.response import TemplateResponse

        if request.method == "POST":
            # Tomamos los archivos directamente del request
            files = request.FILES.getlist("files")  # <- clave
            if not files:
                # Dejamos un error *en la misma página* para ver el problema
                context = dict(
                    self.admin_site.each_context(request),
                    title=f"Subir archivos a: {obj}",
                    original=obj,
                    opts=self.model._meta,
                    error="No se recibió ningún archivo. Verifica que el formulario tenga enctype='multipart/form-data' y que el input se llame 'files'.",
                )
                return TemplateResponse(request, "admin/files/folder/upload.html", context)

            dest_dir = os.path.join(settings.MEDIA_ROOT, obj.dir)
            os.makedirs(dest_dir, exist_ok=True)

            created = 0
            for up in files:
                safe_name = ensure_unique_name(dest_dir, up.name)
                abs_path = os.path.join(dest_dir, safe_name)

                md5 = hashlib.md5()
                size = 0
                with open(abs_path, "wb") as dst:
                    for chunk in up.chunks():
                        dst.write(chunk)
                        md5.update(chunk)
                        size += len(chunk)
                etag = md5.hexdigest()
                rel_path = f"{obj.dir}/{safe_name}"
                mime = up.content_type or (mimetypes.guess_type(safe_name)[0] or "application/octet-stream")

                File.objects.update_or_create(
                    path=rel_path,
                    defaults={
                        "name": safe_name,
                        "size": size,
                        "mime_type": mime,
                        "etag": etag,
                        "folder": obj,
                    },
                )
                created += 1

            messages.success(request, f"{created} archivo(s) subido(s) al folder «{obj}».")
            return redirect("admin:files_folder_change", object_id)

        # GET: render
        context = dict(
            self.admin_site.each_context(request),
            title=f"Subir archivos a: {obj}",
            original=obj,
            opts=self.model._meta,
        )
        return TemplateResponse(request, "admin/files/folder/upload.html", context)
