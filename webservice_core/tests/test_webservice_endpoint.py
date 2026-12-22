# Copyright 2026 Camptocamp SA
# @author Simone Orsi <simahawk@gmail.com>
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from unittest import mock

import responses
from psycopg2 import errors as pg_errors

from odoo import Command, exceptions
from odoo.service.model import get_public_method
from odoo.tests.common import new_test_user, tagged
from odoo.tools import mute_logger

from .common import CommonWebService


@tagged("-at_install", "post_install")
class TestWebserviceEndpoint(CommonWebService):
    @classmethod
    def _setup_records(cls):
        res = super()._setup_records()
        cls.url = "https://localhost.demo.odoo/"
        cls.backend = cls.env["webservice.backend"].create(
            {
                "name": "WebService",
                "protocol": "http",
                "url": cls.url,
                "content_type": "application/xml",
                "tech_name": "demo_ws",
                "auth_type": "api_key",
                "api_key": "backend-key",
                "api_key_header": "Api-Key",
            }
        )
        cls.endpoint = cls.env["webservice.endpoint"].create(
            {
                "name": "Get Order Status",
                "tech_name": "get_order_status",
                "description": "Retrieve the status of an order",
                "backend_id": cls.backend.id,
                "http_method": "get",
                "path": "orders/{order_id}/status",
            }
        )
        return res

    def test_tech_name_unique_per_backend(self):
        with (
            mute_logger("odoo.sql_db"),
            self.assertRaises(pg_errors.UniqueViolation),
            self.cr.savepoint(),
        ):
            self.env["webservice.endpoint"].create(
                {
                    "name": "Duplicate",
                    "tech_name": "get_order_status",
                    "description": "Duplicate tech_name on the same backend",
                    "backend_id": self.backend.id,
                    "http_method": "post",
                }
            )

    def test_tech_name_unique_across_backends_ok(self):
        other_backend = self.backend.copy({"tech_name": "demo_ws_2"})
        # Same ``tech_name`` on a different backend is allowed.
        endpoint = self.env["webservice.endpoint"].create(
            {
                "name": "Get Order Status",
                "tech_name": "get_order_status",
                "description": "Same tech_name, different backend",
                "backend_id": other_backend.id,
                "http_method": "get",
            }
        )
        self.assertTrue(endpoint)

    def test_override_auth_requires_auth_type(self):
        with self.assertRaises(exceptions.UserError):
            self.endpoint.write({"override_auth": True})

    @responses.activate
    def test_call_delegates_to_backend_auth(self):
        url = f"{self.url}orders/42/status"
        responses.add(responses.GET, url, body="{}")
        result = self.endpoint.call(url_params={"order_id": 42})
        self.assertEqual(result.content, b"{}")
        self.assertEqual(len(responses.calls), 1)
        # No override: the backend's own API key is used.
        self.assertEqual(responses.calls[0].request.headers["Api-Key"], "backend-key")
        self.assertEqual(
            responses.calls[0].request.headers["Content-Type"], "application/xml"
        )

    @responses.activate
    def test_call_as_internal_user(self):
        """An internal user can call but cannot read the credentials."""
        user = new_test_user(
            self.env, login="ws_caller", groups="webservice_core.group_webservice_user"
        )
        endpoint = self.endpoint.with_user(user)
        with self.assertRaises(exceptions.AccessError):
            endpoint.backend_id.read(["api_key"])
        url = f"{self.url}orders/42/status"
        responses.add(responses.GET, url, body="{}")
        result = endpoint.call(url_params={"order_id": 42})
        self.assertEqual(result.content, b"{}")
        self.assertEqual(responses.calls[0].request.headers["Api-Key"], "backend-key")
        # The values read as superuser are not left in the cache.
        with self.assertRaises(exceptions.AccessError):
            endpoint.backend_id.read(["api_key"])
        with self.assertRaises(exceptions.AccessError):
            endpoint.backend_id.header_ids.read(["value"])

    def test_call_without_read_access(self):
        """A user not in the Webservice User group cannot call webservices."""
        user = new_test_user(self.env, login="ws_internal", groups="base.group_user")
        with self.assertRaises(exceptions.AccessError):
            self.endpoint.with_user(user).call(url_params={"order_id": 42})
        with self.assertRaises(exceptions.AccessError):
            self.backend.with_user(user).call_get()

    @responses.activate
    def test_call_multi_company(self):
        """A user only calls the webservices shared or of their own companies."""
        company = self.env["res.company"].create({"name": "WS Company"})
        user = new_test_user(
            self.env,
            login="ws_company_caller",
            groups="webservice_core.group_webservice_user",
            company_id=self.env.company.id,
            company_ids=[Command.set(self.env.company.ids)],
        )
        other_backend = self.backend.copy(
            {"name": "Other", "tech_name": "other", "company_id": company.id}
        )
        other_endpoint = self.endpoint.copy({"backend_id": other_backend.id})
        own_backend = self.backend.copy(
            {"name": "Own", "tech_name": "own", "company_id": self.env.company.id}
        )
        responses.add(responses.GET, self.url, body="{}")
        for backend in (self.backend, own_backend):
            with self.subTest(backend=backend.name):
                self.assertEqual(backend.with_user(user).call_get().content, b"{}")
        with self.assertRaises(exceptions.AccessError):
            other_backend.with_user(user).call_get()
        with self.assertRaises(exceptions.AccessError):
            other_endpoint.with_user(user).call()

    def test_call_not_available_via_rpc(self):
        """The call methods cannot be triggered via RPC."""
        for model in ("webservice.endpoint", "webservice.backend"):
            for name in ("call", "call_get", "call_post", "call_put", "call_delete"):
                with self.assertRaises(exceptions.AccessError, msg=f"{model}.{name}"):
                    get_public_method(self.env[model], name)

    @responses.activate
    def test_call_with_override_auth_uses_own_credentials(self):
        self.endpoint.write(
            {
                "override_auth": True,
                "auth_type": "api_key",
                "api_key": "endpoint-key",
                "api_key_header": "Api-Key",
                "content_type": "application/json",
            }
        )
        url = f"{self.url}orders/42/status"
        responses.add(responses.GET, url, body="{}")
        result = self.endpoint.call(url_params={"order_id": 42})
        self.assertEqual(result.content, b"{}")
        self.assertEqual(len(responses.calls), 1)
        self.assertEqual(responses.calls[0].request.headers["Api-Key"], "endpoint-key")
        self.assertEqual(
            responses.calls[0].request.headers["Content-Type"], "application/json"
        )

    @responses.activate
    def test_call_merges_static_headers(self):
        self.endpoint.write(
            {"header_ids": [(0, 0, {"name": "X-Demo", "value": "demo-value"})]}
        )
        url = f"{self.url}orders/42/status"
        responses.add(responses.GET, url, body="{}")
        self.endpoint.call(url_params={"order_id": 42})
        self.assertEqual(responses.calls[0].request.headers["X-Demo"], "demo-value")

    @responses.activate
    def test_call_headers_override_static_headers(self):
        self.endpoint.write(
            {"header_ids": [(0, 0, {"name": "X-Demo", "value": "demo-value"})]}
        )
        url = f"{self.url}orders/42/status"
        responses.add(responses.GET, url, body="{}")
        self.endpoint.call(
            url_params={"order_id": 42}, headers={"X-Demo": "call-time-value"}
        )
        self.assertEqual(
            responses.calls[0].request.headers["X-Demo"], "call-time-value"
        )

    @responses.activate
    def test_call_sends_default_querystring_params(self):
        self.endpoint.write(
            {"querystring_param_ids": [(0, 0, {"name": "verbose", "value": "1"})]}
        )
        url = f"{self.url}orders/42/status"
        responses.add(responses.GET, url, body="{}")
        self.endpoint.call(url_params={"order_id": 42})
        self.assertIn("verbose=1", responses.calls[0].request.url)

    @responses.activate
    def test_call_params_kwarg_overrides_default(self):
        self.endpoint.write(
            {"querystring_param_ids": [(0, 0, {"name": "verbose", "value": "1"})]}
        )
        url = f"{self.url}orders/42/status"
        responses.add(responses.GET, url, body="{}")
        self.endpoint.call(url_params={"order_id": 42}, params={"verbose": "0"})
        self.assertIn("verbose=0", responses.calls[0].request.url)

    @responses.activate
    def test_call_querystring_param_value_placeholder_resolved(self):
        # A configured querystring param value may itself contain a
        # `{placeholder}`, resolved against the same `url_params` used for
        # the URL path.
        self.endpoint.write(
            {
                "querystring_param_ids": [
                    (0, 0, {"name": "ref", "value": "order-{order_id}"})
                ]
            }
        )
        url = f"{self.url}orders/42/status"
        responses.add(responses.GET, url, body="{}")
        self.endpoint.call(url_params={"order_id": 42})
        self.assertIn("ref=order-42", responses.calls[0].request.url)

    @responses.activate
    def test_call_merges_backend_and_endpoint_headers_endpoint_wins(self):
        self.backend.write(
            {"header_ids": [(0, 0, {"name": "X-Demo", "value": "backend-value"})]}
        )
        self.endpoint.write(
            {"header_ids": [(0, 0, {"name": "X-Demo", "value": "endpoint-value"})]}
        )
        url = f"{self.url}orders/42/status"
        responses.add(responses.GET, url, body="{}")
        self.endpoint.call(url_params={"order_id": 42})
        self.assertEqual(responses.calls[0].request.headers["X-Demo"], "endpoint-value")

    @responses.activate
    def test_call_inherits_backend_headers_when_endpoint_has_none(self):
        self.backend.write(
            {"header_ids": [(0, 0, {"name": "X-Backend", "value": "backend-value"})]}
        )
        url = f"{self.url}orders/42/status"
        responses.add(responses.GET, url, body="{}")
        self.endpoint.call(url_params={"order_id": 42})
        self.assertEqual(
            responses.calls[0].request.headers["X-Backend"], "backend-value"
        )

    @responses.activate
    def test_backend_call_uses_own_header_and_querystring_param_defaults(self):
        self.backend.write(
            {
                "header_ids": [(0, 0, {"name": "X-Backend", "value": "1"})],
                "querystring_param_ids": [(0, 0, {"name": "verbose", "value": "1"})],
            }
        )
        responses.add(responses.GET, self.url, body="{}")
        self.backend.call("get")
        self.assertEqual(responses.calls[0].request.headers["X-Backend"], "1")
        self.assertIn("verbose=1", responses.calls[0].request.url)

    @responses.activate
    def test_call_does_not_log_secret_values(self):
        """Secret header and param values are masked in the call log."""
        # One record per side keeps the logged order stable:
        # backend values first, updated with the endpoint ones.
        self.backend.write(
            {
                "header_ids": [
                    Command.create(
                        {"name": "X-Backend-Token", "value": "b-s3cr3t", "secret": True}
                    )
                ],
                "querystring_param_ids": [
                    Command.create({"name": "verbose", "value": "1"})
                ],
            }
        )
        self.endpoint.write(
            {
                "header_ids": [
                    Command.create(
                        {"name": "X-Token", "value": "e-s3cr3t", "secret": True}
                    )
                ],
                "querystring_param_ids": [
                    Command.create(
                        {"name": "token", "value": "p-s3cr3t", "secret": True}
                    )
                ],
            }
        )
        url = f"{self.url}orders/42/status"
        responses.add(responses.GET, url, body="{}")
        with self.assertLogs(
            "odoo.addons.webservice_core.models.webservice_request_mixin", "DEBUG"
        ) as logs:
            self.endpoint.call(url_params={"order_id": 42})
        logger = "odoo.addons.webservice_core.models.webservice_request_mixin"
        self.assertEqual(
            logs.output,
            [
                (
                    f"DEBUG:{logger}:WebService: call get () "
                    "{'url': 'orders/{order_id}/status', "
                    "'url_params': {'order_id': 42}, "
                    "'content_type': 'application/xml', "
                    "'headers': {'X-Backend-Token': '***', 'X-Token': '***'}, "
                    "'params': {'verbose': '1', 'token': '***'}}"
                ),
                (
                    f"INFO:{logger}:get call to "
                    "https://localhost.demo.odoo/orders/42/status"
                ),
                f"DEBUG:{logger}:WebService: response: \n<Response [200]>",
            ],
        )
        # the actual request still gets the secret values
        request = responses.calls[0].request
        self.assertEqual(request.headers["X-Backend-Token"], "b-s3cr3t")
        self.assertEqual(request.headers["X-Token"], "e-s3cr3t")
        self.assertIn("token=p-s3cr3t", request.url)

    def test_header_line_gets_res_model_and_res_id_set(self):
        self.backend.write({"header_ids": [(0, 0, {"name": "X", "value": "1"})]})
        line = self.backend.header_ids
        self.assertEqual(line.res_model, "webservice.backend")
        self.assertEqual(line.res_id, self.backend.id)

    def test_display_name_default(self):
        self.assertEqual(self.endpoint.display_name, "Get Order Status")

    def test_display_name_with_path_via_context(self):
        endpoint = self.endpoint.with_context(webservice_endpoint_display_path=1)
        self.assertEqual(
            endpoint.display_name, "Get Order Status (orders/{order_id}/status)"
        )

    def test_display_name_with_path_via_context_no_path(self):
        endpoint = self.endpoint.copy(
            {"name": "No Path", "tech_name": "no_path", "path": False}
        )
        endpoint = endpoint.with_context(webservice_endpoint_display_path=1)
        self.assertEqual(endpoint.display_name, "No Path")

    def _get_requests_timeout(self, mocked_request):
        self.assertEqual(mocked_request.call_count, 1)
        return mocked_request.call_args.kwargs["timeout"]

    def test_timeout_endpoint_inherits_backend(self):
        self.backend.timeout = 5.0
        with mock.patch("requests.request") as mocked_request:
            self.endpoint.call(url_params={"order_id": 42})
        self.assertEqual(self._get_requests_timeout(mocked_request), 5.0)

    def test_timeout_endpoint_overrides_backend(self):
        self.backend.timeout = 5.0
        self.endpoint.timeout = 2.5
        with mock.patch("requests.request") as mocked_request:
            self.endpoint.call(url_params={"order_id": 42})
        self.assertEqual(self._get_requests_timeout(mocked_request), 2.5)

    def test_timeout_call_kwarg_overrides_endpoint(self):
        self.backend.timeout = 5.0
        self.endpoint.timeout = 2.5
        with mock.patch("requests.request") as mocked_request:
            self.endpoint.call(url_params={"order_id": 42}, timeout=1.0)
        self.assertEqual(self._get_requests_timeout(mocked_request), 1.0)

    def test_full_url_display(self):
        # `path` has an unresolved `{order_id}` placeholder: left as-is.
        self.assertEqual(
            self.endpoint.full_url_display, f"{self.url}orders/{{order_id}}/status"
        )

    def test_full_url_display_no_path(self):
        endpoint = self.endpoint.copy(
            {"name": "No Path", "tech_name": "no_path", "path": False}
        )
        self.assertEqual(endpoint.full_url_display, self.url)

    def test_full_url_display_updates_with_backend_url(self):
        self.backend.url = "https://other.demo.odoo/"
        self.assertEqual(
            self.endpoint.full_url_display,
            "https://other.demo.odoo/orders/{order_id}/status",
        )

    def test_full_url_display_absolute_path_outside_base(self):
        """Displaying an absolute path outside the base does not raise."""
        endpoint = self.endpoint.copy(
            {"tech_name": "absolute_path", "path": "https://other.example.com/x"}
        )
        self.assertEqual(endpoint.full_url_display, "https://other.example.com/x")

    def test_absolute_url_outside_base_refused(self):
        """An absolute URL outside the base is refused by default."""
        with self.assertRaisesRegex(exceptions.UserError, "absolute URL"):
            self.backend._get_url("https://evil.example.com/steal")

    def test_absolute_url_lookalike_refused(self):
        """A lookalike of the base URL is refused as any other outside URL."""
        host = self.url.split("/")[2]
        for url in (
            self.url.replace(host, host + ".evil.example.com") + "x",
            self.url.replace(host, host + "@evil.example.com") + "x",
        ):
            with self.assertRaisesRegex(exceptions.UserError, "absolute URL"):
                self.backend._get_url(url)

    def test_absolute_url_placeholder_in_host_refused(self):
        """The check applies to the formatted url, not to its template."""
        self.backend.url = "https://localhost.demo.odoo"
        with self.assertRaisesRegex(exceptions.UserError, "absolute URL"):
            self.backend._get_url(
                "https://localhost.demo.odoo{p}",
                url_params={"p": ".evil.example.com/x"},
            )
        self.assertEqual(
            self.backend._get_url(
                "https://localhost.demo.odoo{p}", url_params={"p": "/x"}
            ),
            "https://localhost.demo.odoo/x",
        )

    def test_url_params_in_base_host(self):
        """A param filling the host of the base url cannot change the host."""
        self.backend.url = "https://{tenant}.demo.odoo/"
        self.assertEqual(
            self.backend._get_url("orders", url_params={"tenant": "acme"}),
            "https://acme.demo.odoo/orders",
        )
        with self.assertRaisesRegex(exceptions.UserError, "URL delimiters"):
            self.backend._get_url("orders", url_params={"tenant": "evil.org/#"})

    def test_absolute_url_inside_base_allowed(self):
        """An absolute URL starting with the base URL is accepted."""
        url = self.url + "orders"
        self.assertEqual(self.backend._get_url(url), url)

    def test_absolute_url_outside_base_with_flag(self):
        """The hidden system parameter allows absolute URLs outside the base."""
        self.env["ir.config_parameter"].sudo().set_bool(
            "webservice.allow_absolute_url", True
        )
        url = "https://other.example.com/x"
        with self.assertLogs(
            "odoo.addons.webservice_core.models.webservice_request_mixin",
            level="WARNING",
        ) as logs:
            self.assertEqual(self.backend._get_url(url), url)
        self.assertEqual(
            logs.output,
            [
                (
                    "WARNING:odoo.addons.webservice_core.models."
                    "webservice_request_mixin:Absolute URL outside the base allowed "
                    "by the system parameter webservice.allow_absolute_url (insecure, "
                    "backend credentials may be sent to https://other.example.com/x)"
                )
            ],
        )
