import json
import threading
import time

try:
    import requests
    from requests.exceptions import RequestException
    from requests.packages.urllib3.exceptions import InsecureRequestWarning
except ImportError:  # pragma: no cover
    pass

from . import exceptions, utils

RETRY_STATUSES = frozenset({502, 503, 504})
# ``is_bad_response`` raises for 400-500; with ``raise_server_errors`` every status above
# 500 raises too (the proxy answers 502/503/504 during an outage, plus 501/505+).
SERVER_ERROR_MIN = 501


class RequestCacheException(Exception):  # noqa: N818
    pass


class RequestCacheMissingException(RequestCacheException):  # noqa: N818
    pass


class RequestCacheInvalidException(RequestCacheException):  # noqa: N818
    pass


class RequestCache:
    def __init__(self, valid_time=60):
        self._valid_time = valid_time
        self._cache = {}

    def put(self, key, value):
        self._cache[key] = {"time": time.time(), "value": value}

    def remove(self, key):
        if key in self._cache:
            del self._cache[key]

    def get(self, key):
        if key not in self._cache:
            raise RequestCacheMissingException()
        if time.time() > self._cache[key]["time"] + self._valid_time:
            self.remove(key)
            raise RequestCacheInvalidException()
        return self._cache[key]["value"]


class RequestMakerException(Exception):  # noqa: N818
    pass


class RequestMaker:
    """
    Send authenticated requests to the Taiga REST API.

    :param api_path: the API path appended to ``host`` (e.g. ``/api/v1``)
    :param host: the host of the Taiga instance
    :param token: the auth token sent with every request
    :param token_type: the auth token type (default: ``Bearer``)
    :param tls_verify: verify TLS certificates (default: ``True``)
    :param enable_pagination: ask Taiga for lazy pagination (default: ``True``)
    :param proxies: a dictionary of proxies to use for requests
    :param timeout: ``requests`` timeout in seconds for every request (default: no timeout)
    :param retries: retries of a GET on a network error or a 502/503/504 answer (default: 0)
    :param on_unauthorized: callable returning a fresh token, called once on a 401 before
        the request is replayed once. It runs while a non-reentrant lock is held, so it must
        not send requests through this ``RequestMaker`` (default: no re-authentication)
    :param raise_server_errors: raise ``TaigaRestException`` for any answer above 500 on
        every verb, instead of returning it (default: ``False``)
    """

    def __init__(
        self,
        api_path,
        host,
        token,
        token_type="Bearer",
        tls_verify=True,
        enable_pagination=True,
        proxies=None,
        timeout=None,
        retries=0,
        on_unauthorized=None,
        raise_server_errors=False,
    ):
        self.api_path = api_path
        self.host = host
        self.token = token
        self.token_type = token_type
        self.tls_verify = tls_verify
        self.enable_pagination = enable_pagination
        self.proxies = proxies
        self.timeout = timeout
        self.retries = retries
        self.on_unauthorized = on_unauthorized
        self.raise_server_errors = raise_server_errors
        self._reauth_lock = threading.Lock()
        self._cache = RequestCache()
        if not self.tls_verify:
            requests.packages.urllib3.disable_warnings(InsecureRequestWarning)

    @property
    def cache(self):
        return self._cache

    def is_bad_response(self, response):
        return 400 <= response.status_code <= 500

    def headers(self, paginate=True):
        headers = {
            "Content-type": "application/json",
            "Authorization": f"{self.token_type} {self.token}",
        }
        if self.enable_pagination and paginate:
            headers["x-lazy-pagination"] = "True"
        else:
            headers["x-disable-pagination"] = "True"
        return headers

    def urljoin(self, *parts):
        return utils.urljoin(*parts)

    def get_full_url(self, uri, query=None, **parameters):
        full_url = self.urljoin(self.host, self.api_path, uri.format(**parameters))
        return full_url

    def _is_server_error(self, status_code, retry):
        """Return True if a final ``status_code`` must raise rather than be returned.

        With ``raise_server_errors`` any status above 500 raises, on every verb. Without
        it, only a GET that was retried (``retries`` > 0) raises once its retries on
        502/503/504 are exhausted; otherwise the response is returned unchanged.
        """
        if self.raise_server_errors:
            return status_code >= SERVER_ERROR_MIN
        return bool(retry and self.retries) and status_code in RETRY_STATUSES

    def _sleep(self, seconds):
        time.sleep(seconds)

    def _reauthenticate(self, failed_token):
        """Obtain a fresh token after a 401; return False if the callback gave no token.

        Serialised by a lock so concurrent 401s log in once: a thread that finds the
        token already changed since its failed request just replays with it.
        ``on_unauthorized`` runs with that (non-reentrant) lock held, so it must not send
        requests through this RequestMaker: log in with a separate request instead.
        An exception raised by the callback propagates (the lock is released).
        """
        with self._reauth_lock:
            if self.token != failed_token:
                return True
            new_token = self.on_unauthorized()
            if not new_token:
                return False
            self.token = new_token
            return True

    @staticmethod
    def _relogin_failed(unauthorized, error):
        """Return the original 401 ``unauthorized``, its message naming why re-login failed.

        Only Taiga REST/network errors contribute their message (server or fixed text);
        any other exception is named by its class alone, as its text could hold credentials.
        """
        detail = type(error).__name__
        if isinstance(error, exceptions.TaigaRestException):
            detail = f"{detail}: {error}"
        return exceptions.TaigaRestException(
            unauthorized.uri, 401, f"{unauthorized} (re-login failed: {detail})", unauthorized.method
        )

    @staticmethod
    def _file_positions(files):
        """Return ``[(file object, position)]`` to rewind ``files`` before a replay.

        ``files`` values are either the content or a ``(filename, content, ...)`` tuple;
        bytes/str content needs no rewinding. Returns None if some content is a stream
        that cannot be rewound, so the upload cannot be replayed safely.
        """
        items = files.items() if isinstance(files, dict) else files
        positions = []
        for _name, value in items:
            content = value[1] if isinstance(value, (tuple, list)) else value
            if isinstance(content, (bytes, bytearray, str)):
                continue
            try:
                if not content.seekable():
                    return None
                positions.append((content, content.tell()))
            except (AttributeError, OSError, ValueError):
                return None
        return positions

    def _send(self, method, full_url, build_headers, retry=False, prepare_replay=None, **kwargs):
        """Send one logical request, rebuilding headers on every attempt.

        ``retry`` enables the network-error/502/503/504 retry loop (GET only); once it
        is over, a server error raises as decided by :meth:`_is_server_error`. A 401 with an
        ``on_unauthorized`` callback triggers one re-authentication and one replay;
        if either fails, the original 401 is raised (when the callback raised, the 401
        message names that error, see :meth:`_relogin_failed`). ``prepare_replay``
        (optional) is called before re-authenticating and must return False if the
        request body cannot be sent again, in which case the original 401 is raised.
        """
        send = getattr(requests, method.lower())
        attempt = 0
        unauthorized = None
        while True:
            headers = build_headers()
            # Captured after building the headers: if another thread swaps the token in
            # between, the worst case is one redundant login, never a wrongly skipped one.
            token = self.token
            try:
                result = send(
                    full_url,
                    headers=headers,
                    verify=self.tls_verify,
                    proxies=self.proxies,
                    timeout=self.timeout,
                    **kwargs,
                )
            except RequestException as exc:
                if not retry or attempt >= self.retries:
                    raise exceptions.TaigaNetworkError(
                        full_url, 400, f"Network error ({type(exc).__name__})", method
                    ) from exc
            else:
                if result.status_code == 401 and self.on_unauthorized is not None:
                    if unauthorized is not None:
                        raise unauthorized
                    unauthorized = exceptions.TaigaRestException(full_url, 401, result.text, method)
                    if prepare_replay is not None and not prepare_replay():
                        raise unauthorized
                    try:
                        renewed = self._reauthenticate(token)
                    except Exception as exc:
                        raise self._relogin_failed(unauthorized, exc) from exc
                    if not renewed:
                        raise unauthorized
                    continue
                if not retry or result.status_code not in RETRY_STATUSES or attempt >= self.retries:
                    break
            self._sleep(min(0.5 * 2**attempt, 2))
            attempt += 1
        if self._is_server_error(result.status_code, retry):
            raise exceptions.TaigaRestException(full_url, result.status_code, result.text, method)
        return result

    def get(self, uri, query=None, cache=False, paginate=True, **parameters):
        full_url = self.urljoin(self.host, self.api_path, uri.format(**parameters))
        result = None

        if cache:
            try:
                result = self._cache.get(full_url)
            except RequestCacheException:
                pass

        if not result:
            result = self._send("GET", full_url, lambda: self.headers(paginate), retry=True, params=query or {})
            if cache and not self.is_bad_response(result):
                self._cache.put(full_url, result)
        if not self.is_bad_response(result):
            return result
        else:
            raise exceptions.TaigaRestException(full_url, result.status_code, result.text, "GET")

    def post(self, uri, payload=None, query=None, files=None, **parameters):
        if files:

            def build_headers():
                return {
                    "Authorization": f"{self.token_type} {self.token}",
                    "x-disable-pagination": "True",
                }

            data = payload
            # Recorded before the first send: ``requests`` reads file objects to EOF, so a
            # 401 replay must rewind them or it would upload empty files.
            positions = self._file_positions(files)

            def prepare_replay():
                if positions is None:
                    return False
                try:
                    for file_obj, position in positions:
                        file_obj.seek(position)
                except (OSError, ValueError):
                    return False
                return True

        else:
            build_headers = self.headers
            data = json.dumps(payload)
            files = {}
            prepare_replay = None
        full_url = self.urljoin(self.host, self.api_path, uri.format(**parameters))
        result = self._send(
            "POST", full_url, build_headers, prepare_replay=prepare_replay, data=data, params=query or {}, files=files
        )
        if not self.is_bad_response(result):
            return result
        else:
            raise exceptions.TaigaRestException(full_url, result.status_code, result.text, "POST")

    def delete(self, uri, query=None, **parameters):
        full_url = self.urljoin(self.host, self.api_path, uri.format(**parameters))
        result = self._send("DELETE", full_url, self.headers, params=query or {})
        if not self.is_bad_response(result):
            return result
        else:
            raise exceptions.TaigaRestException(full_url, result.status_code, result.text, "DELETE")

    def put(self, uri, payload=None, query=None, **parameters):
        full_url = self.urljoin(self.host, self.api_path, uri.format(**parameters))
        result = self._send("PUT", full_url, self.headers, data=json.dumps(payload), params=query or {})
        if not self.is_bad_response(result):
            return result
        else:
            raise exceptions.TaigaRestException(full_url, result.status_code, result.text, "PUT")

    def patch(self, uri, payload=None, query=None, **parameters):
        full_url = self.urljoin(self.host, self.api_path, uri.format(**parameters))
        result = self._send("PATCH", full_url, self.headers, data=json.dumps(payload), params=query or {})
        if not self.is_bad_response(result):
            return result
        else:
            raise exceptions.TaigaRestException(full_url, result.status_code, result.text, "PATCH")
