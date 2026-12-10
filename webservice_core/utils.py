# Copyright 2023 Camptocamp SA
# @author Simone Orsi <simahawk@gmail.com>
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

import re
from string import Formatter
from urllib.parse import parse_qs, urlencode, urlparse, urlsplit, urlunparse

from requests.auth import AuthBase


class StaticHeaderAuth(AuthBase):
    """Requests auth handler injecting a static header into the request.

    Useful to authenticate against endpoints expecting the credentials in a
    non-standard Authorization header (e.g. ``Authorization: SSWS <token>``).
    Passing it as ``auth`` (rather than via ``headers``) also prevents
    requests-oauthlib from auto-generating an HTTP Basic ``Authorization``
    header out of the client id, which would otherwise override ours.
    """

    def __init__(self, header, value):
        self._header = header
        self._value = value

    def __call__(self, request):
        request.headers[self._header] = self._value
        return request


DEFAULT_BLACKLISTED_KEYS = ("apikey", "password", "pwd")


def is_blacklisted_key(key, blacklisted_keys=None):
    """Tell if a key looks sensitive, comparing case insensitively."""
    blacklisted_keys = blacklisted_keys or DEFAULT_BLACKLISTED_KEYS
    return any(bl_key.lower() in key.lower() for bl_key in blacklisted_keys)


def sanitize_url_for_log(url, blacklisted_keys=None):
    """Sanitize url to avoid loggin sensitive data"""
    parsed = urlparse(url)
    query = parse_qs(parsed.query, keep_blank_values=False)
    clean_query = {
        k: v for k, v in query.items() if not is_blacklisted_key(k, blacklisted_keys)
    }
    parsed = parsed._replace(query=urlencode(clean_query, True))
    return urlunparse(parsed)


def sanitize_values_for_log(values, secret_keys=(), blacklisted_keys=None):
    """Return a copy of `values` (e.g. headers) safe to log.

    The values of the `secret_keys` and of the keys looking sensitive
    (see `is_blacklisted_key`) are masked. Keys are compared case
    insensitively.
    """
    secret_keys = {k.lower() for k in secret_keys}
    return {
        k: "***"
        if k.lower() in secret_keys or is_blacklisted_key(k, blacklisted_keys)
        else v
        for k, v in values.items()
    }


DEFAULT_PORTS = {"http": 80, "https": 443}


def _url_origin(url):
    """Return a normalized (scheme, user, password, host, port) of ``url``."""
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    try:
        port = parts.port or DEFAULT_PORTS.get(scheme)
    except ValueError:
        port = None
    return scheme, parts.username, parts.password, parts.hostname, port


def is_base_url(url, base_url):
    """Tell whether ``url`` targets ``base_url``.

    Scheme, host and port must be equal (case insensitively, and an explicit
    default port such as ``:443`` is the same as none) and the path must be
    the base path or below it. A plain ``startswith`` would accept lookalike
    urls such as ``https://base.example.com.evil.org`` or
    ``https://base.example.com@evil.org``.
    """
    origin = _url_origin(url)
    if origin != _url_origin(base_url) or not origin[3]:
        return False
    base_path = urlsplit(base_url).path.rstrip("/")
    path = urlsplit(url).path
    return path == base_path or path.startswith(base_path + "/")


HOST_UNSAFE_CHARS = re.compile(r"[/?#@:\\\s]")


def host_placeholder_names(base_url):
    """Return the names of the ``{placeholders}`` in the host of ``base_url``."""
    host = urlsplit(base_url).netloc
    return [name for _lit, name, _spec, _conv in Formatter().parse(host) if name]


def has_unsafe_host_params(base_url, url_params):
    """Tell whether a param filling the host of ``base_url`` changes its target.

    A value such as ``evil.org/#`` in ``https://{tenant}.example.com/`` would
    make the formatted url point to another host, and still look like the
    base url once the base is formatted with the same params.

    TODO: values without delimiters (``evil.org``) are not detected when the
    placeholder is the whole host or the domain (``https://{server}/``), nor
    when it is outside the host (e.g. the scheme). Closing this needs an
    allow-list of the hosts a backend can target.
    """
    formatter = Formatter()
    for name in host_placeholder_names(base_url):
        value = formatter.get_field(name, (), url_params)[0]
        if HOST_UNSAFE_CHARS.search(str(value)):
            return True
    return False
