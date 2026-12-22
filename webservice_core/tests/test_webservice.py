# Copyright 2020 Creu Blanca
# Copyright 2022 Camptocamp SA
# @author Simone Orsi <simahawk@gmail.com>
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from unittest import mock

import psycopg2
import responses
from requests import auth
from requests import exceptions as http_exceptions

from odoo import exceptions
from odoo.tools.misc import mute_logger

from .common import CommonWebService


class TestWebService(CommonWebService):
    @classmethod
    def _setup_records(cls):
        res = super()._setup_records()
        cls.url = "https://localhost.demo.odoo/"
        cls.webservice = cls.env["webservice.backend"].create(
            {
                "name": "WebService",
                "protocol": "http",
                "url": cls.url,
                "content_type": "application/xml",
                "tech_name": "demo_ws",
                "auth_type": "none",
            }
        )
        return res

    def test_full_url_display(self):
        self.assertEqual(self.webservice.full_url_display, self.url)

    def test_web_service_not_found(self):
        with self.assertRaises(http_exceptions.ConnectionError):
            self.webservice.call("get")

    def test_auth_validation(self):
        msg = (
            r"Webservice 'WebService' "
            r"requires 'Username & password' authentication. "
            r"However, the following field\(s\) are not valued: Username, Password"
        )
        with self.assertRaisesRegex(exceptions.UserError, msg):
            self.webservice.write(
                {
                    "auth_type": "user_pwd",
                }
            )

        msg = (
            r"Webservice 'WebService' "
            r"requires 'Username & password' authentication. "
            r"However, the following field\(s\) are not valued: Password"
        )
        with self.assertRaisesRegex(exceptions.UserError, msg):
            self.webservice.write({"auth_type": "user_pwd", "username": "user"})

        msg = (
            r"Webservice 'WebService' "
            r"requires 'API Key' authentication. "
            r"However, the following field\(s\) are not valued: API Key, API Key header"
        )
        with self.assertRaisesRegex(exceptions.UserError, msg):
            self.webservice.write(
                {
                    "auth_type": "api_key",
                }
            )

        msg = (
            r"Webservice 'WebService' "
            r"requires 'API Key' authentication. "
            r"However, the following field\(s\) are not valued: API Key header"
        )
        with self.assertRaisesRegex(exceptions.UserError, msg):
            self.webservice.write(
                {
                    "auth_type": "api_key",
                    "api_key": "foo",
                }
            )

    @responses.activate
    def test_web_service_get(self):
        responses.add(responses.GET, self.url, body="{}")
        result = self.webservice.call("get")
        self.assertEqual(result.content, b"{}")
        self.assertEqual(result.status_code, 200)
        self.assertEqual(len(responses.calls), 1)
        self.assertEqual(
            responses.calls[0].request.headers["Content-Type"], "application/xml"
        )

    @responses.activate
    def test_web_service_get_url_combine(self):
        endpoint = "api/test"
        responses.add(responses.GET, self.url + endpoint, body="{}")
        result = self.webservice.call("get", url="api/test")
        self.assertEqual(result.content, b"{}")
        self.assertEqual(len(responses.calls), 1)
        self.assertEqual(
            responses.calls[0].request.headers["Content-Type"], "application/xml"
        )

    @responses.activate
    def test_web_service_get_url_combine_full_url(self):
        endpoint = "api/test"
        responses.add(responses.GET, self.url + endpoint, body="{}")
        result = self.webservice.call("get", url="https://localhost.demo.odoo/api/test")
        self.assertEqual(result.content, b"{}")
        self.assertEqual(len(responses.calls), 1)
        self.assertEqual(
            responses.calls[0].request.headers["Content-Type"], "application/xml"
        )

    @responses.activate
    def test_web_service_post(self):
        responses.add(responses.POST, self.url, body="{}")
        result = self.webservice.call("post", data="demo_response")
        self.assertEqual(result.content, b"{}")
        self.assertEqual(
            responses.calls[0].request.headers["Content-Type"], "application/xml"
        )
        self.assertEqual(responses.calls[0].request.body, "demo_response")

    @responses.activate
    def test_web_service_put(self):
        responses.add(responses.PUT, self.url, body="{}")
        result = self.webservice.call("put", data="demo_response")
        self.assertEqual(result.content, b"{}")
        self.assertEqual(
            responses.calls[0].request.headers["Content-Type"], "application/xml"
        )
        self.assertEqual(responses.calls[0].request.body, "demo_response")

    @responses.activate
    def test_web_service_backend_username(self):
        self.webservice.write(
            {"auth_type": "user_pwd", "username": "user", "password": "pass"}
        )
        responses.add(responses.GET, self.url, body="{}")
        result = self.webservice.call("get")
        self.assertEqual(result.content, b"{}")
        self.assertEqual(len(responses.calls), 1)
        self.assertEqual(
            responses.calls[0].request.headers["Content-Type"], "application/xml"
        )
        data = auth._basic_auth_str("user", "pass")
        self.assertEqual(responses.calls[0].request.headers["Authorization"], data)

    @responses.activate
    def test_web_service_username(self):
        self.webservice.write(
            {"auth_type": "user_pwd", "username": "user", "password": "pass"}
        )
        responses.add(responses.GET, self.url, body="{}")
        result = self.webservice.call("get", auth=("user2", "pass2"))
        self.assertEqual(result.content, b"{}")
        self.assertEqual(len(responses.calls), 1)
        self.assertEqual(
            responses.calls[0].request.headers["Content-Type"], "application/xml"
        )
        data = auth._basic_auth_str("user2", "pass2")
        self.assertEqual(responses.calls[0].request.headers["Authorization"], data)

    @responses.activate
    def test_web_service_backend_api_key(self):
        self.webservice.write(
            {"auth_type": "api_key", "api_key": "123xyz", "api_key_header": "Api-Key"}
        )
        responses.add(responses.POST, self.url, body="{}")
        result = self.webservice.call("post")
        self.assertEqual(result.content, b"{}")
        self.assertEqual(len(responses.calls), 1)
        self.assertEqual(
            responses.calls[0].request.headers["Content-Type"], "application/xml"
        )
        self.assertEqual(responses.calls[0].request.headers["Api-Key"], "123xyz")

    @responses.activate
    def test_web_service_headers(self):
        responses.add(responses.GET, self.url, body="{}")
        result = self.webservice.call("get", headers={"demo_header": "HEADER"})
        self.assertEqual(result.content, b"{}")
        self.assertEqual(len(responses.calls), 1)
        self.assertEqual(
            responses.calls[0].request.headers["Content-Type"], "application/xml"
        )
        self.assertEqual(responses.calls[0].request.headers["demo_header"], "HEADER")

    @responses.activate
    def test_web_service_call_args(self):
        self.env["ir.config_parameter"].sudo().set_bool(
            "webservice.allow_absolute_url", True
        )
        url = "https://custom.url"
        responses.add(responses.POST, url, body="{}")
        with self.assertLogs(
            "odoo.addons.webservice_core.models.webservice_request_mixin",
            level="WARNING",
        ) as logs:
            result = self.webservice.call(
                "post", url=url, headers={"demo_header": "HEADER"}
            )
        self.assertEqual(
            logs.output,
            [
                (
                    "WARNING:odoo.addons.webservice_core.models."
                    "webservice_request_mixin:Absolute URL outside the base allowed "
                    "by the system parameter webservice.allow_absolute_url (insecure, "
                    "backend credentials may be sent to https://custom.url)"
                )
            ],
        )
        self.assertEqual(result.content, b"{}")
        self.assertEqual(len(responses.calls), 1)
        self.assertEqual(
            responses.calls[0].request.headers["Content-Type"], "application/xml"
        )
        self.assertEqual(responses.calls[0].request.headers["demo_header"], "HEADER")

        url = self.url + "custom/path"
        self.webservice.url += "{endpoint}"
        responses.add(responses.POST, url, body="{}")
        result = self.webservice.call(
            "post",
            url_params={"endpoint": "custom/path"},
            headers={"demo_header": "HEADER"},
        )
        self.assertEqual(result.content, b"{}")
        self.assertEqual(len(responses.calls), 2)
        self.assertEqual(
            responses.calls[0].request.headers["Content-Type"], "application/xml"
        )
        self.assertEqual(responses.calls[0].request.headers["demo_header"], "HEADER")


class TestWebServiceTechName(CommonWebService):
    def test_tech_name_auto_generated_on_create(self):
        backend = self.env["webservice.backend"].create(
            {
                "name": "Á weird nämë plenty of CR@P!",
                "protocol": "http",
                "url": "https://localhost.demo.odoo/",
                "auth_type": "none",
            }
        )
        self.assertEqual(backend.tech_name, "a_weird_name_plenty_of_cr_p")

    def test_tech_name_on_copy(self):
        backend = self.env["webservice.backend"].create(
            {
                "name": "Copy Me",
                "protocol": "http",
                "url": "https://localhost.demo.odoo/",
                "auth_type": "none",
            }
        )
        duplicate = backend.copy()
        self.assertEqual(duplicate.name, "Copy Me (copy)")
        self.assertEqual(duplicate.tech_name, "copy_me_copy")
        renamed = backend.copy({"name": "Renamed"})
        self.assertEqual(renamed.tech_name, "renamed")

    def test_tech_name_kept_if_already_set_on_create(self):
        backend = self.env["webservice.backend"].create(
            {
                "name": "WebService",
                "tech_name": "custom_tech_name",
                "protocol": "http",
                "url": "https://localhost.demo.odoo/",
                "auth_type": "none",
            }
        )
        self.assertEqual(backend.tech_name, "custom_tech_name")

    def test_tech_name_kept_if_write_does_not_touch_name(self):
        backend = self.env["webservice.backend"].create(
            {
                "name": "WebService",
                "tech_name": "custom_tech_name",
                "protocol": "http",
                "url": "https://localhost.demo.odoo/",
                "auth_type": "none",
            }
        )
        backend.write({"url": "https://other.demo.odoo/"})
        self.assertEqual(backend.tech_name, "custom_tech_name")

    def test_tech_name_regenerated_on_write_when_name_changes_without_tech_name(self):
        backend = self.env["webservice.backend"].create(
            {
                "name": "WebService",
                "tech_name": "custom_tech_name",
                "protocol": "http",
                "url": "https://localhost.demo.odoo/",
                "auth_type": "none",
            }
        )
        # Mirrors server_env_tech_name_mixin: `_handle_tech_name` only looks
        # at the vals of the current write, not at the record's current
        # value, so omitting `tech_name` while changing `name` regenerates it.
        backend.write({"name": "WebService renamed"})
        self.assertEqual(backend.tech_name, "webservice_renamed")

    @mute_logger("odoo.sql_db")
    def test_tech_name_uniq(self):
        self.env["webservice.backend"].create(
            {
                "name": "WebService",
                "tech_name": "dup_tech_name",
                "protocol": "http",
                "url": "https://localhost.demo.odoo/",
                "auth_type": "none",
            }
        )
        with self.assertRaises(psycopg2.IntegrityError):
            self.env["webservice.backend"].create(
                {
                    "name": "WebService 2",
                    "tech_name": "dup_tech_name",
                    "protocol": "http",
                    "url": "https://localhost.demo.odoo/",
                    "auth_type": "none",
                }
            )

    def test_tech_name_onchange(self):
        backend = self.env["webservice.backend"].new(
            {"name": "Á weird nämë plenty of CR@P!"}
        )
        backend._onchange_name_for_tech_name()
        backend._onchange_tech_name()
        # tech name auto generated and normalized
        self.assertEqual(backend.tech_name, "a_weird_name_plenty_of_cr_p")
        backend.tech_name = "better name"
        backend._onchange_tech_name()
        # tech name normalized on change too
        self.assertEqual(backend.tech_name, "better_name")
        backend.name = "WebService renamed"
        backend._onchange_name_for_tech_name()
        # name changes no longer affect tech_name once it's set
        self.assertEqual(backend.tech_name, "better_name")


class TestWebServiceTimeout(CommonWebService):
    @classmethod
    def _setup_records(cls):
        res = super()._setup_records()
        cls.webservice = cls.env["webservice.backend"].create(
            {
                "name": "WebService",
                "protocol": "http",
                "url": "https://localhost.demo.odoo/",
                "tech_name": "demo_ws_timeout",
                "auth_type": "none",
            }
        )
        return res

    def _get_requests_timeout(self, mocked_request):
        self.assertEqual(mocked_request.call_count, 1)
        return mocked_request.call_args.kwargs["timeout"]

    def test_timeout_unset_by_default(self):
        with mock.patch("requests.request") as mocked_request:
            self.webservice.call("get")
        self.assertIsNone(self._get_requests_timeout(mocked_request))

    def test_timeout_from_backend(self):
        self.webservice.timeout = 5.0
        with mock.patch("requests.request") as mocked_request:
            self.webservice.call("get")
        self.assertEqual(self._get_requests_timeout(mocked_request), 5.0)

    def test_timeout_call_kwarg_overrides_backend(self):
        self.webservice.timeout = 5.0
        with mock.patch("requests.request") as mocked_request:
            self.webservice.call("get", timeout=1.5)
        self.assertEqual(self._get_requests_timeout(mocked_request), 1.5)
