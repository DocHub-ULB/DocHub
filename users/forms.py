from django import forms

from users.email_login import is_ulb_email, normalize_email
from users.models import User


class EmailLoginForm(forms.Form):
    email = forms.EmailField(
        label="Ton adresse ULB",
        max_length=512,
        # Django's French messages use "vous": DocHub uses "tu".
        error_messages={
            "required": "Écris ton adresse ULB pour te connecter.",
            "invalid": "Saisis une adresse email valide, comme prenom.nom@ulb.be.",
            "max_length": "Cette adresse est trop longue. Vérifie-la.",
        },
        widget=forms.EmailInput(
            attrs={
                "class": "form-control",
                "autocomplete": "email",
                "placeholder": "prenom.nom@ulb.be",
                "autofocus": True,
            }
        ),
    )

    def clean_email(self):
        email = normalize_email(self.cleaned_data["email"])
        if not is_ulb_email(email):
            raise forms.ValidationError(
                "Utilise ton adresse ULB (elle finit par @ulb.be)."
            )
        return email


class CodeInput(forms.TextInput):
    def format_value(self, value):
        # After a wrong code, the field starts empty: the student types the
        # new code without having to delete the old one first.
        return None


class LoginCodeForm(forms.Form):
    # No max_length: a code pasted as "123 456" must fit before we remove the space.
    code = forms.CharField(
        label="Code à 6 chiffres",
        widget=CodeInput(
            attrs={
                "class": "form-control login-code-input",
                # The browser offers the code from the email (Safari with
                # Apple Mail, and the keyboard on phones).
                "autocomplete": "one-time-code",
                # Password managers read "one-time-code" as a 2FA field and
                # offer their own codes. DocHub has none, so they keep away.
                "data-1p-ignore": True,
                "data-lpignore": "true",
                "data-bwignore": True,
                "inputmode": "numeric",
                "placeholder": "······",
                "spellcheck": "false",
                "autofocus": True,
                # static/main.js: sends the form when the 6th digit is in.
                "data-login-code-target": "input",
                "data-action": "input->login-code#check",
            }
        ),
    )

    def clean_code(self):
        code = "".join(self.cleaned_data["code"].split())
        if not (len(code) == 6 and code.isdigit()):
            raise forms.ValidationError(
                "Le code a 6 chiffres. Vérifie-le dans l'email."
            )
        return code


class NameForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ["first_name", "last_name"]
        labels = {"first_name": "Prénom", "last_name": "Nom"}
        widgets = {
            "first_name": forms.TextInput(
                attrs={"class": "form-control", "autocomplete": "given-name"}
            ),
            "last_name": forms.TextInput(
                attrs={"class": "form-control", "autocomplete": "family-name"}
            ),
        }
