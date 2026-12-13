import uuid
from pathlib import Path
from django.core.exceptions import ValidationError

def catalog_image_path(instance, filename):
    suffix = Path(filename).suffix.lower()
    if suffix not in ['.jpg','.jpeg','.png','.webp']:
        suffix = '.jpg'
    return f'catalog/{uuid.uuid4().hex}{suffix}'

def validate_catalog_image(value):
    if value and (value.size > 5 * 1024 * 1024 or not getattr(value, 'image', None) or value.image.format not in ['JPEG','PNG','WEBP']):
        raise ValidationError('Use a JPEG, PNG or WebP image no larger than 5 MB.')
