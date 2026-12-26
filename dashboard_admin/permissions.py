from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied


def is_talinkra_admin(user) -> bool:
    """
    Strictly determine whether a user can access the Talinkra Admin Dashboard.

    Ordinary staff users (is_staff=True without superuser or explicit
    `dashboard_admin.access_admin_dashboard` permission) are NOT granted access.
    """
    if not user or not user.is_authenticated or not user.is_active:
        return False
    if user.is_superuser:
        return True
    return bool(user.is_staff and user.has_perm('dashboard_admin.access_admin_dashboard'))


def talinkra_admin_required(view_func):
    """Require an authenticated, active, explicitly authorized Talinkra administrator."""

    @login_required
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not is_talinkra_admin(request.user):
            raise PermissionDenied('Administrator authorization is required to access this area.')
        return view_func(request, *args, **kwargs)

    return _wrapped
