# Copyright 2023 Camptocamp SA
# @author Simone Orsi <simahawk@gmail.com>
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).


from odoo.tests.common import BaseCase

from odoo.addons.webservice_core.utils import (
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
