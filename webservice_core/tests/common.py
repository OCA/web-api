# Copyright 2020 Creu Blanca
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from urllib.parse import urlparse

from requests import PreparedRequest, Session

from odoo.tests.common import tagged

from odoo.addons.base.tests.common import BaseCommon


@tagged("-at_install", "post_install")
class CommonWebService(BaseCommon):
    _test_user_groups = None

    @classmethod
    def _setup_records(cls):
        pass

    @classmethod
    def setUpClass(cls):
        cls._super_send = Session.send
        super().setUpClass()
        cls._setup_records()

    @classmethod
    def _request_handler(cls, s: Session, r: PreparedRequest, /, **kw):
        if urlparse(r.url).netloc in ("localhost.demo.odoo", "custom.url"):
            return cls._super_send(s, r)
        return super()._request_handler(s, r, **kw)
