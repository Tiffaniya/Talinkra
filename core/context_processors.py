from dashboard_admin.models import PlatformSettings
from dashboard_admin.permissions import is_talinkra_admin


def talinkra_globals(request):
    """Expose safe admin authorization flag and optional platform notice to templates."""
    user = getattr(request, 'user', None)
    try:
        platform_settings = PlatformSettings.get_solo()
        notice = platform_settings.maintenance_notice
    except Exception:
        # During initial migrations or test DB setup before tables exist
        notice = ''
    return {
        'is_talinkra_admin': is_talinkra_admin(user),
        'platform_maintenance_notice': notice,
    }
