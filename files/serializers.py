from rest_framework import serializers
from .models import File, Folder


def make_breadcrumb(folder):
    trail = []
    cur = folder
    while cur:
        trail.append({"id": cur.id, "name": cur.name})
        cur = cur.parent
    return list(reversed(trail))


class FolderSerializer(serializers.ModelSerializer):
    children_count = serializers.IntegerField(read_only=True)
    files_count = serializers.IntegerField(read_only=True)
    breadcrumb = serializers.SerializerMethodField()

    class Meta:
        model = Folder
        fields = [
            "id",
            "code",
            "name",
            "description",
            "dir",
            "parent",
            "created_at",
            "deleted_at",            
            "children_count",
            "files_count",
            "breadcrumb",
        ]

    def get_breadcrumb(self, obj):
        return make_breadcrumb(obj)


class FileSerializer(serializers.ModelSerializer):
    class Meta:
        model = File
        fields = [
            "id",
            "name",
            "path",
            "size",
            "mime_type",
            "version",
            "updated_at",
            "created_at",
            "deleted_at",
            "folder",
        ]


class RenameSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255)
