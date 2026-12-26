from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend

UserModel = get_user_model()


class EmailOrUsernameBackend(ModelBackend):
    """Authenticate users by either their username or case-insensitive email address."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None:
            username = kwargs.get(UserModel.USERNAME_FIELD)
        if not username or password is None:
            return None

        identifier = username.strip()
        candidates = []

        exact_user = UserModel._default_manager.filter(username=identifier).first()
        if exact_user is not None:
            candidates.append(exact_user)
        else:
            candidates.extend(
                UserModel._default_manager.filter(email__iexact=identifier).order_by('id')
            )

        if not candidates:
            # Mitigate timing side-channels when no matching user exists.
            UserModel().set_password(password)
            return None

        for user in candidates:
            if user.check_password(password) and self.user_can_authenticate(user):
                return user
        return None
