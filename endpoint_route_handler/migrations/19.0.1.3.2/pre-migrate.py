# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl).

import logging

from odoo.tools import sql

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """Drop the length limit of `endpoint_route.route_group`.

    The table is created only on install, so databases installed before
    the limit was dropped still have a `VARCHAR(32)` column, which rejects
    longer groups such as `shopfloor.app:<technical name>`.
    """
    if not version or not sql.column_exists(cr, "endpoint_route", "route_group"):
        return
    sql.convert_column(cr, "endpoint_route", "route_group", "VARCHAR")
    _logger.info("endpoint_route.route_group: length limit dropped")
