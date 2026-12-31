import json
import logging
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import BadRequest
from django.http import Http404, JsonResponse
from django.views.decorators.http import require_POST

logger = logging.getLogger(__name__)


def json_view(view):
    """
    Call the view with the parsed JSON body as third argument and answer with
    the returned dictionary. Errors are answered as JSON, too.
    """

    @login_required
    @require_POST
    @wraps(view)
    def wrapper(request, pk):
        try:
            data = json.loads(request.body or "{}")
            return JsonResponse({"success": True, **view(request, pk, data)})
        except Http404 as e:
            return JsonResponse({"error": str(e)}, status=404)
        except (BadRequest, json.JSONDecodeError) as e:
            return JsonResponse({"error": str(e)}, status=400)
        except Exception as e:
            logger.exception("%s failed", view.__name__)
            return JsonResponse({"error": str(e)}, status=500)

    return wrapper
