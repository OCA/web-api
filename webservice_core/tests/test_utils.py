# Copyright 2023 Camptocamp SA
# @author Simone Orsi <simahawk@gmail.com>
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).


from odoo.tests.common import BaseCase

from odoo.addons.webservice_core.utils import (
    has_unsafe_host_params,
    is_base_url,
    sanitize_url_for_log,
    sanitize_values_for_log,
)


class TestUtils(BaseCase):
    def test_url_cleanup(self):
        url = "https://custom.url/?a=1&apikey=secret&password=moresecret"
        self.assertEqual(sanitize_url_for_log(url), "https://custom.url/?a=1")

    def test_values_cleanup(self):
        """Secret and sensitive looking values are masked, the others kept."""
        values = {"X-Token": "secret", "Password": "moresecret", "lang": "en"}
        self.assertEqual(
            sanitize_values_for_log(values, secret_keys={"x-token"}),
            {"X-Token": "***", "Password": "***", "lang": "en"},
        )
        # the original values are left untouched
        self.assertEqual(values["X-Token"], "secret")

    def test_is_base_url(self):
        """Only urls on the base host and below its path are base urls."""
        base = "https://api.example.com/v1/"
        for url in (
            "https://api.example.com/v1",
            "https://api.example.com/v1/orders?a=1",
        ):
            self.assertTrue(is_base_url(url, base), url)
        for url in (
            "https://api.example.com.evil.org/v1/x",
            "https://api.example.com@evil.org/v1/x",
            "http://api.example.com/v1/x",
            "https://api.example.com:8443/v1/x",
            "https://api.example.com/v10/x",
            "https://api.example.com/other",
        ):
            self.assertFalse(is_base_url(url, base), url)

    def test_is_base_url_normalized(self):
        """Case and an explicit default port do not make a url foreign."""
        base = "https://api.example.com/v1/"
        for url in (
            "HTTPS://API.example.com/v1/x",
            "https://api.example.com:443/v1/x",
        ):
            self.assertTrue(is_base_url(url, base), url)
        self.assertTrue(
            is_base_url("http://api.example.com:80/x", "http://api.example.com")
        )
        # path stays case sensitive, invalid ports and relative urls are refused
        self.assertFalse(is_base_url("https://api.example.com/V1/x", base))
        self.assertFalse(is_base_url("https://api.example.com:bad/v1/x", base))
        self.assertFalse(is_base_url("/v1/x", base))

    def test_has_unsafe_host_params(self):
        """Only params in the host that change its target are unsafe."""
        base = "https://{tenant}.example.com/api/{version}"
        self.assertFalse(has_unsafe_host_params(base, {"tenant": "acme"}))
        # path params are not checked here
        self.assertFalse(
            has_unsafe_host_params(base, {"tenant": "acme", "version": "a/b"})
        )
        for tenant in ("evil.org/#", "evil.org?", "x@evil.org", "evil.org:80", "a b"):
            self.assertTrue(has_unsafe_host_params(base, {"tenant": tenant}), tenant)
        self.assertFalse(has_unsafe_host_params("https://a.example.com", {"x": "/"}))
