
from django import forms

from .models import RAGDocument


class RAGDocumentForm(forms.ModelForm):

    class Meta:
        model = RAGDocument

        fields = ["title", "file"]

        widgets = {
            "title": forms.TextInput(
                attrs={
                    "placeholder": "Enter document title",
                    "class": "form-control",
                }
            ),

            "file": forms.ClearableFileInput(
                attrs={
                    "class": "form-control",
                    "accept": ".pdf,.txt",
                }
            ),
        }

    def clean_title(self):
        title = self.cleaned_data["title"].strip()

        if len(title) < 2:
            raise forms.ValidationError(
                "Document title must contain at least 2 characters."
            )

        return title

    def clean_file(self):
        uploaded_file = self.cleaned_data["file"]

        allowed_extensions = (".pdf", ".txt")
        max_size = 10 * 1024 * 1024  # 10 MB

        filename = uploaded_file.name.lower()

        if not filename.endswith(allowed_extensions):
            raise forms.ValidationError(
                "Only PDF and TXT files are allowed."
            )

        if uploaded_file.size > max_size:
            raise forms.ValidationError(
                "File size cannot exceed 10 MB."
            )

        if uploaded_file.size == 0:
            raise forms.ValidationError(
                "Empty files cannot be uploaded."
            )

        return uploaded_file
