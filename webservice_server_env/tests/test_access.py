# Copyright 2026 Camptocamp SA
# @author Simone Orsi <simahawk@gmail.com>
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from odoo.exceptions import AccessError
from odoo.tests.common import new_test_user

from odoo.addons.webservice.tests.common import CommonWebService


class TestServerEnvAccess(CommonWebService):
    @classmethod
    def _setup_records(cls):
        res = super()._setup_records()
        cls.backend = cls.env["webservice.backend"].create(
            {
                "name": "WebService access",
                "tech_name": "test_access",
                "auth_type": "user_pwd",
                "protocol": "http",
                "url": "https://localhost.demo.odoo/",
                "username": "user",
                "password": "shh_secret",
            }
        )
        cls.ws_user = new_test_user(
            cls.env, login="ws_user", groups="webservice_core.group_webservice_user"
        )
        return res

    def test_server_env_defaults_hidden(self):
        """Webservice users cannot read the sparse storage of the credentials."""
        self.env.invalidate_all()
        backend = self.backend.with_user(self.ws_user)
        self.assertEqual(backend.read(["url"])[0]["url"], self.backend.url)
        with self.assertRaises(AccessError):
            backend.read(["server_env_defaults"])
        with self.assertRaises(AccessError):
            backend.read(["password"])
        self.assertIn("x_password_env_default", self.backend.sudo().server_env_defaults)
