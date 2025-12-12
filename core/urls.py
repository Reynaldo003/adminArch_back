# core/urls.py
from django.contrib import admin
from django.urls import path, include
from rest_framework import routers
from django.conf import settings
from django.conf.urls.static import static
from files.views import FileViewSet, LoginView, FolderViewSet, NodesView, UploadFilesView, RenameFileView, RenameFolderView, HardDeleteFileView, HardDeleteFolderView, RestoreFileView, RestoreFolderView


router = routers.DefaultRouter()
router.register(r'files', FileViewSet, basename='files')
router.register(r'folders', FolderViewSet, basename='folders')

urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/auth/login/', LoginView.as_view(), name='login'),
    path('api/nodes/', NodesView.as_view(), name='nodes'),
    path('api/files/upload/', UploadFilesView.as_view(), name='upload'),
    path('api/files/<int:pk>/rename/', RenameFileView.as_view(), name='file-rename'),
    path('api/folders/<int:pk>/rename/', RenameFolderView.as_view(), name='folder-rename'),
    path('api/', include(router.urls)),
    path("api/files/<int:pk>/purge/", HardDeleteFileView.as_view(), name="file-purge"),
    path("api/folders/<int:pk>/purge/", HardDeleteFolderView.as_view(), name="folder-purge"),
    path("api/files/<int:pk>/restore/", RestoreFileView.as_view(), name="file-restore"),
    path("api/folders/<int:pk>/restore/", RestoreFolderView.as_view(), name="folder-restore"),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
