from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_POST

from dashboard_admin.permissions import is_talinkra_admin
from .forms import CandidateRegistrationForm, EmployerRegistrationForm, LoginForm
from .models import UserProfile


def _get_role_redirect_url(user) -> str:
    """Return the appropriate post-authentication URL for the user's role."""
    profile = getattr(user, 'profile', None)
    if profile is not None:
        if profile.role == UserProfile.Role.EMPLOYER:
            return reverse('employer:dashboard')
        if profile.role == UserProfile.Role.CANDIDATE:
            return reverse('candidate:dashboard')
    if is_talinkra_admin(user):
        return reverse('admin_dashboard:overview')
    if user.is_staff or user.is_superuser:
        return reverse('admin:index')
    return reverse('candidate:dashboard')


def _get_safe_redirect_url(request, user) -> str:
    """Honor safe same-origin `next` URLs while falling back to the role dashboard."""
    next_url = request.POST.get('next') or request.GET.get('next')
    if next_url and url_has_allowed_host_and_scheme(
        url=next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return next_url
    return _get_role_redirect_url(user)


@sensitive_post_parameters('password')
@csrf_protect
@never_cache
def login_view(request):
    """Authenticate candidates, employers, or staff with Django sessions."""
    if request.user.is_authenticated:
        return redirect(_get_role_redirect_url(request.user))

    next_url = request.POST.get('next') or request.GET.get('next', '')

    if request.method == 'POST':
        form = LoginForm(request=request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            login(request, user)

            remember_me = form.cleaned_data.get('remember_me')
            # 14 days when Remember Me is selected; expire when browser closes otherwise.
            request.session.set_expiry(1209600 if remember_me else 0)

            display_name = user.get_full_name().strip() or user.username
            messages.success(request, f'Welcome back, {display_name}!')
            return redirect(_get_safe_redirect_url(request, user))
    else:
        form = LoginForm(request=request)

    return render(
        request,
        'accounts/login.html',
        {
            'form': form,
            'next': next_url,
        },
    )


@sensitive_post_parameters('password1', 'password2')
@csrf_protect
@never_cache
def register_view(request):
    """Register a new Candidate or Employer account (never public admins)."""
    if request.user.is_authenticated:
        return redirect(_get_role_redirect_url(request.user))

    requested_role = request.GET.get('role', 'candidate')
    selected_role = requested_role if requested_role in ('candidate', 'employer') else 'candidate'

    candidate_form = CandidateRegistrationForm()
    employer_form = EmployerRegistrationForm()
    status_code = 200

    if request.method == 'POST':
        submitted_role = request.POST.get('account_type', '').strip()
        if submitted_role not in ('candidate', 'employer'):
            messages.error(
                request,
                'Invalid account type. Public registration is only available for Candidates and Employers.',
            )
            status_code = 400
        elif submitted_role == 'employer':
            selected_role = 'employer'
            employer_form = EmployerRegistrationForm(request.POST)
            if employer_form.is_valid():
                user = employer_form.save()
                login(request, user, backend='accounts.backends.EmailOrUsernameBackend')
                messages.success(
                    request,
                    f'Welcome to Talinkra! Your employer account for {user.profile.company_name} is ready.',
                )
                return redirect('employer:dashboard')
        else:
            selected_role = 'candidate'
            candidate_form = CandidateRegistrationForm(request.POST)
            if candidate_form.is_valid():
                user = candidate_form.save()
                login(request, user, backend='accounts.backends.EmailOrUsernameBackend')
                messages.success(
                    request,
                    f'Welcome to Talinkra, {user.profile.display_name}! Your candidate account has been created.',
                )
                return redirect('candidate:dashboard')

    return render(
        request,
        'accounts/register.html',
        {
            'selected_role': selected_role,
            'candidate_form': candidate_form,
            'employer_form': employer_form,
        },
        status=status_code,
    )


@require_POST
def logout_view(request):
    """End the authenticated user session securely via POST."""
    if request.user.is_authenticated:
        logout(request)
        messages.success(request, 'You have been signed out.')
    return redirect('core:home')


@login_required
def dashboard_view(request):
    """Route authenticated users to their role-specific workspace."""
    profile = getattr(request.user, 'profile', None)
    if profile is None and not (request.user.is_staff or request.user.is_superuser):
        raise PermissionDenied('Your account does not have an assigned role profile.')
    return redirect(_get_role_redirect_url(request.user))


@login_required
def candidate_dashboard_view(request):
    """Backwards-compatible alias delegating to the full Candidate Dashboard."""
    from .candidate_views import dashboard_overview_view

    return dashboard_overview_view(request)


@login_required
def employer_dashboard_view(request):
    """Backward-compatible alias delegating to the main Employer Dashboard."""
    from .employer_views import employer_dashboard_overview_view

    return employer_dashboard_overview_view(request)
