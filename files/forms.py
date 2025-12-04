from django import forms

class MultiFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True

class UploadToFolderForm(forms.Form):
    files = forms.FileField(
        label="Selecciona uno o más archivos",
        widget=MultiFileInput(attrs={"multiple": True}),
        required=True,
    )
