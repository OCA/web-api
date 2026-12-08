# Copyright 2021 Camptocamp SA
# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl).

{
    "name": "Endpoint",
    "summary": """Provide custom endpoint machinery.""",
    "version": "20.0.1.0.0",
    "license": "LGPL-3",
    "development_status": "Beta",
    "author": "Camptocamp,Odoo Community Association (OCA)",
    "maintainers": ["simahawk"],
    "website": "https://github.com/OCA/web-api",
    "depends": ["endpoint_route_handler", "rpc_helper"],
    "external_dependencies": {
        "python": ["jsonschema", "PyYAML"],
    },
    "data": [
        "security/ir.access.csv",
        "data/server_action.xml",
        "views/endpoint_view.xml",
    ],
}
