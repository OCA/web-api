# Copyright 2026 ForgeFlow S.L.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import Command
from odoo.exceptions import AccessError
from odoo.tests import new_test_user

from .common import CommonWebService


class TestWebServiceAccess(CommonWebService):
    @classmethod
    def _setup_records(cls):
        res = super()._setup_records()
        cls.company_2 = cls.env["res.company"].create({"name": "WS Company 2"})
        vals = {
            "protocol": "http",
            "url": "https://localhost.demo.odoo/",
            "auth_type": "none",
        }
        Backend = cls.env["webservice.backend"]
        cls.shared = Backend.create({**vals, "name": "Shared", "tech_name": "shared"})
        cls.own = Backend.create(
            {
                **vals,
                "name": "Own",
                "tech_name": "own",
                "company_id": cls.env.company.id,
            }
        )
        cls.other = Backend.create(
            {
                **vals,
                "name": "Other",
                "tech_name": "other",
                "company_id": cls.company_2.id,
            }
        )
        cls.manager = new_test_user(
            cls.env, login="ws_manager", groups="base.group_system"
        )
        cls.manager.company_ids = [Command.set(cls.env.company.ids)]
        cls.employee = new_test_user(cls.env, login="ws_employee")
        return res

    def test_multi_company_restriction(self):
        backends = self.shared | self.own | self.other
        visible = backends.with_user(self.manager).search([("id", "in", backends.ids)])
        self.assertEqual(visible, self.shared | self.own)
        with self.assertRaises(AccessError):
            self.other.with_user(self.manager).read(["name"])

    def test_only_administrators_manage_backends(self):
        with self.assertRaises(AccessError):
            self.shared.with_user(self.employee).read(["name"])
        self.shared.with_user(self.manager).write({"name": "Renamed"})
        self.assertEqual(self.shared.name, "Renamed")
