import os

from django.core.exceptions import ValidationError
from PIL import Image, UnidentifiedImageError

MAX_IMAGE_SIZE_BYTES = 2 * 1024 * 1024  # 2 MB
ALLOWED_IMAGE_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp'}
ALLOWED_IMAGE_FORMATS = {'JPEG', 'PNG', 'WEBP'}


def validate_image_upload(uploaded_file, label='Image', max_size_bytes=MAX_IMAGE_SIZE_BYTES):
    """Validate image extension, size, and payload via Pillow."""
    if not uploaded_file:
        return uploaded_file

    ext = os.path.splitext(uploaded_file.name or '')[1].lower()
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise ValidationError(f'{label} must be a JPG, PNG, or WebP image.')

    if uploaded_file.size <= 0:
        raise ValidationError(f'The uploaded {label.lower()} appears to be empty.')

    if uploaded_file.size > max_size_bytes:
        max_mb = max_size_bytes // (1024 * 1024)
        raise ValidationError(f'{label} size must be {max_mb} MB or smaller.')

    pos = uploaded_file.tell() if hasattr(uploaded_file, 'tell') else 0
    try:
        uploaded_file.seek(0)
        with Image.open(uploaded_file) as img:
            img_format = (img.format or '').upper()
            img.verify()
        if img_format not in ALLOWED_IMAGE_FORMATS:
            raise ValidationError(f'{label} must be a valid JPG, PNG, or WebP image.')
    except (UnidentifiedImageError, OSError, ValueError):
        raise ValidationError(
            f'Could not process this {label.lower()}. Please upload a valid JPG, PNG, or WebP file.'
        )
    finally:
        uploaded_file.seek(pos)

    return uploaded_file
