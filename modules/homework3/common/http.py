import http.client
import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from flask import jsonify
from werkzeug.exceptions import HTTPException


MAX_FILE_BYTES = 5 * 1024 * 1024


class ApiError(Exception):
    def __init__(self, status, code, message, **details):
        super().__init__(message)
        self.status = status
        self.payload = {"code": code, "message": message, **details}


def configure_errors(app):
    @app.errorhandler(ApiError)
    def api_error(error):
        return jsonify(error=error.payload), error.status

    @app.errorhandler(HTTPException)
    def http_error(error):
        return jsonify(error={
            "code": error.name.lower().replace(" ", "_"),
            "message": error.description,
        }), error.code


def call(service, base_url, path, *, method="GET", body=None, headers=None, raw=False):
    request = Request(base_url + path, data=body, headers=headers or {}, method=method)
    try:
        with urlopen(request, timeout=5) as response:
            if raw:
                return response.read(MAX_FILE_BYTES + 1)
            return json.load(response)
    except HTTPError as error:
        with error:
            if error.code == 404:
                raise ApiError(404, "not_found", "Сдача или отчёт не найдены.") from error
            if error.code == 503 and service == "analyze":
                try:
                    upstream_error = json.load(error)["error"]["service"]
                except (ValueError, KeyError, TypeError):
                    upstream_error = None
                if upstream_error == "store":
                    raise unavailable("store") from error
        raise unavailable(service) from error
    except (URLError, OSError, http.client.HTTPException, ValueError) as error:
        raise unavailable(service) from error


def unavailable(service):
    label = {"store": "Сервис хранения", "analyze": "Сервис анализа"}[service]
    return ApiError(503, f"{service}_unavailable", f"{label} временно недоступен.", service=service)
