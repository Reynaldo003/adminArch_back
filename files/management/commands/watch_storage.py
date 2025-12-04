from django.core.management.base import BaseCommand
from django.conf import settings
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler
from files.utils import ensure_folder_by_rel_dir, upsert_file, FOLDERS_ROOT
from files.models import File, Folder
import os
import time

class Handler(FileSystemEventHandler):
    def on_created(self, event):
        self.process(event)
    def on_modified(self, event):
        self.process(event)
    def on_moved(self, event):
        # tratar como creación del destino y borrado del origen
        self.process(event, moved=True)
    def on_deleted(self, event):
        self.remove(event)

    def process(self, event, moved=False):
        if event.is_directory:
            rel_dir = os.path.relpath(event.src_path, settings.MEDIA_ROOT).replace("\\", "/")
            if rel_dir.startswith("folders"):
                ensure_folder_by_rel_dir(rel_dir)
            return
        # archivo
        path = event.dest_path if moved else event.src_path
        rel_path = os.path.relpath(path, settings.MEDIA_ROOT).replace("\\", "/")
        if not rel_path.startswith("folders/"):
            return
        # asociar al folder de su directorio
        rel_dir = os.path.dirname(rel_path).replace("\\", "/")
        if rel_dir == "folders":
            return
        folder = ensure_folder_by_rel_dir(rel_dir)
        upsert_file(rel_path, folder)

    def remove(self, event):
        rel = os.path.relpath(event.src_path, settings.MEDIA_ROOT).replace("\\", "/")
        if rel.startswith("folders/"):
            if event.is_directory:
                try:
                    fol = Folder.objects.get(dir=rel)
                    # borra solamente si no hay hijos/archivos (seguridad)
                    if not Folder.objects.filter(parent=fol).exists() and not File.objects.filter(folder=fol).exists():
                        fol.delete()
                except Folder.DoesNotExist:
                    pass
            else:
                File.objects.filter(path=rel).delete()

class Command(BaseCommand):
    help = "Observa MEDIA_ROOT/folders y sincroniza BD en tiempo real."

    def handle(self, *args, **kwargs):
        os.makedirs(FOLDERS_ROOT, exist_ok=True)
        event_handler = Handler()
        observer = Observer()
        observer.schedule(event_handler, FOLDERS_ROOT, recursive=True)
        self.stdout.write(self.style.SUCCESS(f"Observando {FOLDERS_ROOT} ... Ctrl+C para salir"))
        observer.start()
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            observer.stop()
        observer.join()
