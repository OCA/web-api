# Copyright 2021 Camptocamp SA
# Copyright 2026 Open2S (<https://www.open2s.com>)
# @author: Simone Orsi <simone.orsi@camptocamp.com>
# @author: Danilo Moya <danilo.moya@open2s.com.ec>
# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl).

import logging
from itertools import chain

import werkzeug

from odoo import http, models
from odoo.http.session import SessionExpiredException

from ..registry import EndpointRegistry

_logger = logging.getLogger(__name__)


class IrHttp(models.AbstractModel):
    _inherit = "ir.http"

    def _endpoint_route_registry(self, cr=None):
        if cr:
            return EndpointRegistry.registry_for(cr)
        request_env = getattr(http.request, "env", None) if http.request else None
        if request_env:
            return EndpointRegistry.registry_for(request_env.cr)
        return EndpointRegistry.registry_for(self.env.cr)

    def _generate_routing_rules(self, modules, converters):
        # Override to inject custom endpoint rules.
        return chain(
            super()._generate_routing_rules(modules, converters),
            self._endpoint_routing_rules(),
        )

    def _endpoint_routing_rules(self):
        """Yield custom endpoint rules"""
        e_registry = self._endpoint_route_registry()
        for endpoint_rule in e_registry.get_rules():
            _logger.debug("LOADING %s", endpoint_rule)
            endpoint = endpoint_rule.endpoint
            for url in endpoint_rule.routing["routes"]:
                yield (url, endpoint)

    def routing_map(self, key=None):
        last_version = self._endpoint_route_last_version()
        cached_version = getattr(
            self.env.registry, "_endpoint_route_last_version", None
        )
        if cached_version != last_version:
            if cached_version is not None:
                self.env.transaction.invalidate_ormcache("routing")
            self.env.registry._endpoint_route_last_version = last_version
        return super().routing_map(key=key)

    def _endpoint_route_last_version(self):
        return self._get_routing_map_last_version()

    def _get_routing_map_last_version(self):
        return self._endpoint_route_registry().last_version()

    @classmethod
    def _auth_method_user_endpoint(cls, routing=None):
        """Special method for user auth which raises Unauthorized when needed.

        If you get an HTTP request (instead of a JSON one),
        the standard `user` method raises `SessionExpiredException`
        when there's no user session.
        This leads to a redirect to `/web/login`
        which is not desiderable for technical endpoints.

        This method makes sure that no matter the type of request we get,
        a proper exception is raised.
        """
        try:
            if routing is not None:
                cls._auth_method_user(routing)
            else:
                cls._auth_method_user({"auth": "user"})
        except SessionExpiredException as err:
            raise werkzeug.exceptions.Unauthorized() from err
