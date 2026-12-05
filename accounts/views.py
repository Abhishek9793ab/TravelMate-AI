from django.contrib import messages
from django.contrib.auth import login
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme

from .forms import SignUpForm


def signup(request):
    if request.user.is_authenticated:
        return redirect("railway:search")

    next_url = request.POST.get("next") or request.GET.get("next") or ""
    safe_next = next_url if url_has_allowed_host_and_scheme(
        next_url, allowed_hosts={request.get_host()},
        require_https=request.is_secure()) else ""

    form = SignUpForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        messages.success(request, "Account created. Welcome to TravelMate AI!")
        return redirect(safe_next or "railway:search")

    return render(request, "registration/signup.html", {"form": form, "next": safe_next})