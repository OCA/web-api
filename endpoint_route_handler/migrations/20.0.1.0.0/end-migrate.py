# Copyright 2026 Open2S (<https://www.open2s.com>)
# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl).

import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """Re-register synced bearer routes so routing JSON includes bearer_scope."""
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {})
    model_names = env["endpoint.route.handler"]._find_endpoint_route_consumer_models()
    updated = False
    for model_name in model_names:
        records = env[model_name].search(
            [("registry_sync", "=", True), ("auth_type", "=", "bearer")]
        )
        if not records:
            continue
        records._unregister_controllers(clear_cache=False)
        records._register_controllers(clear_cache=False)
        updated = True
        _logger.info(
            "%s: re-registered %s bearer routes with bearer_scope",
            model_name,
            len(records),
        )
    if updated:
        env.transaction.invalidate_ormcache("routing")
