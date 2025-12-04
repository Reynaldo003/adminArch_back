from rest_framework.permissions import BasePermission, SAFE_METHODS

PDF = "application/pdf"
EXCELX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
EXCEL = "application/vnd.ms-excel"
MIME_WHITELIST_CONTADORA_SECRETARIA = {PDF, EXCELX, EXCEL}

def can_read_mime(role: str, mime: str) -> bool:
    if role == "JEFE":
        return True
    if role in ("CONTADORA", "SECRETARIA"):
        return mime in MIME_WHITELIST_CONTADORA_SECRETARIA
    return False

class ReadByRolePermission(BasePermission):
    def has_object_permission(self, request, view, obj):
        if request.method in SAFE_METHODS:
            return can_read_mime(getattr(request.user, "role", ""), obj.mime_type)
        return getattr(request.user, "role", "") == "JEFE"

class IsJefe(BasePermission):
    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return True
        return getattr(request.user, "role", "") == "JEFE"
