"""Public catalog images only. Never use this directory for clinical documents."""
import mimetypes
from pathlib import Path
from django.conf import settings
from django.http import FileResponse, Http404
from django.views.decorators.http import require_safe


@require_safe
def catalog_image(request, name):
    root = Path(settings.MEDIA_ROOT).resolve()
    path = (root / name).resolve()
    if not path.is_relative_to(root) or path.suffix.lower() not in {'.jpg', '.jpeg', '.png', '.webp'}:
        raise Http404
    if not path.is_file():
        raise Http404
    response = FileResponse(path.open('rb'), content_type=mimetypes.guess_type(path.name)[0])
    response['Cache-Control'] = 'public, max-age=3600'
    return response
