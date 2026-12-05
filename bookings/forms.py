from django import forms
from .models import Booking, Passenger


class BookingForm(forms.ModelForm):

    class Meta:
        model = Booking
        fields = [
            "train_number",
            "train_name",
            "source_code",
            "source_name",
            "destination_code",
            "destination_name",
            "journey_date",
            "travel_class",
            "quota",
            "total_passengers",
        ]

        widgets = {
            "train_number": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": "Train number",
            }),
            "train_name": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": "Train name",
            }),
            "source_code": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": "Source code",
            }),
            "source_name": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": "Source station",
            }),
            "destination_code": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": "Destination code",
            }),
            "destination_name": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": "Destination station",
            }),
            "journey_date": forms.DateInput(attrs={
                "class": "form-control",
                "type": "date",
            }),
            "travel_class": forms.Select(attrs={
                "class": "form-control",
            }),
            "quota": forms.Select(attrs={
                "class": "form-control",
            }),
            "total_passengers": forms.NumberInput(attrs={
                "class": "form-control",
                "min": "1",
                "max": "6",
            }),
        }

    def clean(self):
        cleaned_data = super().clean()

        source_code = cleaned_data.get("source_code")
        destination_code = cleaned_data.get("destination_code")
        journey_date = cleaned_data.get("journey_date")
        passenger_count = cleaned_data.get("total_passengers")

        if source_code and destination_code:
            if source_code.strip().upper() == destination_code.strip().upper():
                self.add_error(
                    "destination_code",
                    "Source and destination cannot be the same."
                )

        if journey_date:
            from datetime import date

            if journey_date < date.today():
                self.add_error(
                    "journey_date",
                    "Journey date cannot be in the past."
                )

        if passenger_count is not None:
            if not 1 <= passenger_count <= 6:
                self.add_error(
                    "total_passengers",
                    "You can add between 1 and 6 passengers."
                )

        return cleaned_data


class PassengerForm(forms.ModelForm):

    class Meta:
        model = Passenger
        fields = [
            "full_name",
            "age",
            "gender",
            "berth_preference",
        ]

        widgets = {
            "full_name": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": "Enter passenger full name",
            }),
            "age": forms.NumberInput(attrs={
                "class": "form-control",
                "placeholder": "Age",
                "min": "1",
                "max": "120",
            }),
            "gender": forms.Select(attrs={
                "class": "form-control",
            }),
            "berth_preference": forms.Select(attrs={
                "class": "form-control",
            }),
        }

    def clean_full_name(self):
        name = self.cleaned_data.get("full_name", "").strip()

        if len(name) < 2:
            raise forms.ValidationError(
                "Please enter a valid passenger name."
            )

        return name

    def clean_age(self):
        age = self.cleaned_data.get("age")

        if age is None or not 1 <= age <= 120:
            raise forms.ValidationError(
                "Passenger age must be between 1 and 120."
            )

        return age