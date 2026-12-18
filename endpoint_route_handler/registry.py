# Copyright 2021 Camptocamp SA
# Copyright 2026 Open2S (<https://www.open2s.com>)
# @author: Simone Orsi <simone.orsi@camptocamp.com>
# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl).

import functools
import json
import logging

from psycopg2 import sql
from psycopg2.extensions import AsIs
from psycopg2.extras import execute_values

from odoo import tools
from odoo.tools import SQL, DotDict

from odoo.addons.base.models.ir_model import query_insert

from .exceptions import EndpointHandlerNotFound
from .utils import import_method

_logger = logging.getLogger(__name__)


def query_multi_update(cr, table_name, rows, cols):
    """Update multiple rows at once.

    :param `cr`: active db cursor
    :param `table_name`: sql table to update
    :param `rows`: list of dictionaries with write-ready values
    :param `cols`: list of keys representing columns' names
    """
    # eg: key=c.key, route=c.route
    keys = sql.SQL(",").join([sql.SQL(f"{col}=c.{col}") for col in cols])
    col_names = sql.SQL(",").join([sql.Identifier(col) for col in cols])
    template = (
        sql.SQL("(")
        + sql.SQL(",").join([sql.SQL(f"%({col})s") for col in cols])
        + sql.SQL(")")
    )
    query = sql.SQL(
        """
    UPDATE {table} AS t SET
        {keys}
    FROM (VALUES {values})
        AS c({col_names})
    WHERE c.key = t.key
    RETURNING t.key
    """
    ).format(
        table=sql.Identifier(table_name),
        keys=keys,
        col_names=col_names,
        values=sql.Placeholder(),
    )
    execute_values(
        cr,
        query.as_string(cr._cnx),
        rows,
        template=template.as_string(cr._cnx),
    )


class EndpointRegistry:
    """Registry for endpoints.

    Used to:

    * track registered endpoints
    * retrieve routing rules to load in ir.http routing map
    """

    __slots__ = ("cr",)
    _table = "endpoint_route"
    _columns = (
        # name, type, comment
        ("key", SQL("VARCHAR"), ""),
        ("route", SQL("VARCHAR"), ""),
        ("opts", SQL("text"), ""),
        ("routing", SQL("text"), ""),
        ("endpoint_hash", SQL("VARCHAR(32)"), ""),
        ("route_group", SQL("VARCHAR"), ""),
        ("updated_at", SQL("TIMESTAMP NOT NULL DEFAULT NOW()"), ""),
    )

    @classmethod
    def registry_for(cls, cr):
        return cls(cr)

    @classmethod
    def wipe_registry_for(cls, cr):
        cr.execute("TRUNCATE endpoint_route")
        _logger.info("endpoint_route wiped")

    @classmethod
    def _setup_db(cls, cr):
        if not tools.sql.table_exists(cr, cls._table):
            cls._setup_db_table(cr)
            cls._setup_db_timestamp(cr)
            cls._setup_db_version(cr)
            _logger.info("endpoint_route table set up")

    @classmethod
    def _setup_db_table(cls, cr):
        """Create routing table and indexes"""
        tools.sql.create_model_table(cr, cls._table, columns=cls._columns)
        tools.sql.create_index(
            cr,
            "endpoint_route__key_uniq",
            cls._table,
            [
                "key",
            ],
            unique=True,
        )
        tools.sql.add_constraint(
            cr,
            cls._table,
            "endpoint_route__endpoint_hash_uniq",
            "unique(endpoint_hash)",
        )

    @classmethod
    def _setup_db_timestamp(cls, cr):
        """Create trigger to update rows timestamp on updates"""
        cr.execute(
            """
            CREATE OR REPLACE FUNCTION endpoint_route_set_timestamp()
                RETURNS TRIGGER AS $$
            BEGIN
                NEW.updated_at = NOW();
                RETURN NEW;
            END;
            $$ LANGUAGE plpgsql;
        """
        )
        cr.execute(
            """
            CREATE TRIGGER trigger_endpoint_route_set_timestamp
            BEFORE UPDATE ON %(table)s
            FOR EACH ROW
            EXECUTE PROCEDURE endpoint_route_set_timestamp();
        """,
            {"table": AsIs(cls._table)},
        )

    @classmethod
    def _setup_db_version(cls, cr):
        """Create sequence and triggers to keep track of routes' version"""
        cr.execute(
            """
            SELECT 1  FROM pg_class WHERE RELNAME = 'endpoint_route_version'
        """
        )
        if not cr.fetchone():
            sql = """
                CREATE SEQUENCE endpoint_route_version INCREMENT BY 1 START WITH 1;
                CREATE OR REPLACE FUNCTION increment_endpoint_route_version()
                    RETURNS TRIGGER AS $$
                BEGIN
                  PERFORM nextval('endpoint_route_version');
                  RETURN NEW;
                END;
                $$ language plpgsql;
                CREATE TRIGGER  update_endpoint_route_version_trigger
                    BEFORE INSERT ON %(table)s
                   for each row execute procedure increment_endpoint_route_version();
                CREATE TRIGGER  insert_endpoint_route_version_trigger
                    BEFORE UPDATE ON %(table)s
                   for each row execute procedure increment_endpoint_route_version();
            """
            cr.execute(sql, {"table": AsIs(cls._table)})

    def __init__(self, cr):
        self.cr = cr

    def get_rules(self, keys=None, where=None, where_params=()):
        for row in self._get_rules(keys=keys, where=where, where_params=where_params):
            yield EndpointRule.from_row(self.cr.dbname, row)

    def _get_rules(self, keys=None, where=None, one=False, where_params=()):
        """Read rules from the registry table.

        :param keys: keys of the rules to read, ignored when `where` is given
        :param where: SQL `WHERE` clause; put its values as `%s` placeholders
            and pass them in `where_params`, never inside the clause
        :param one: return only the first row
        :param where_params: values for the placeholders of `where`
        """
        query = "SELECT * FROM endpoint_route"
        pargs = ()
        if keys and not where:
            query += " WHERE key IN %s"
            pargs = (tuple(keys),)
        elif where:
            query += " " + where
            pargs = tuple(where_params)
        self.cr.execute(query, pargs)
        return self.cr.fetchone() if one else self.cr.fetchall()

    def _get_rule(self, key):
        row = self._get_rules(keys=(key,), one=True)
        if row:
            return EndpointRule.from_row(self.cr.dbname, row)

    def _lock_rows(self, keys):
        sql = "SELECT id FROM endpoint_route WHERE key IN %s FOR UPDATE"
        self.cr.execute(sql, (tuple(keys),), log_exceptions=False)

    def _update(self, rows_mapping):
        self._lock_rows(tuple(rows_mapping.keys()))
        return query_multi_update(
            self.cr,
            self._table,
            tuple(rows_mapping.values()),
            EndpointRule._ordered_columns(),
        )

    def _create(self, rows_mapping):
        return query_insert(self.cr, self._table, list(rows_mapping.values()))

    def get_rules_by_group(self, group):
        rules = self.get_rules(where="WHERE route_group = %s", where_params=(group,))
        return rules

    def update_rules(self, rules, init=False):
        """Add or update rules.

        :param rule: list of instances of EndpointRule
        :param force: replace rules forcedly
        :param init: given when adding rules for the first time
        """
        keys = [x.key for x in rules]
        existing = {x.key: x for x in self.get_rules(keys=keys)}
        to_create = {}
        to_update = {}
        for rule in rules:
            if rule.key in existing:
                to_update[rule.key] = rule.to_row()
            else:
                to_create[rule.key] = rule.to_row()
        res = False
        if to_create:
            self._create(to_create)
            res = True
        if to_update:
            self._update(to_update)
            res = True
        return res

    def drop_rules(self, keys):
        """Delete rules by key. Nothing to do w/o keys (`IN ()` is invalid SQL)."""
        if not keys:
            return True
        self.cr.execute("DELETE FROM endpoint_route WHERE key IN %s", (tuple(keys),))
        return True

    def make_rule(self, *a, **kw):
        return EndpointRule(self.cr.dbname, *a, **kw)

    def last_update(self):
        self.cr.execute(
            """
            SELECT updated_at
            FROM endpoint_route
            ORDER BY updated_at DESC
            LIMIT 1
        """
        )
        res = self.cr.fetchone()
        if res:
            return res[0].timestamp()
        return 0.0

    def last_version(self):
        self.cr.execute(
            """
            SELECT last_value FROM endpoint_route_version
        """
        )
        res = self.cr.fetchone()
        if res:
            return res[0]
        return -1


class EndpointRule:
    """Hold information for a custom endpoint rule."""

    __slots__ = (
        "_dbname",
        "endpoint_hash",
        "key",
        "opts",
        "route",
        "route_group",
        "routing",
    )

    def __init__(
        self, dbname, key, route, options, routing, endpoint_hash, route_group=None
    ):
        self._dbname = dbname
        self.key = key
        self.route = route
        self.options = options
        self.routing = routing
        self.endpoint_hash = endpoint_hash
        self.route_group = route_group

    def __repr__(self):
        # FIXME: use class name, remove key
        return (
            f"<{self.__class__.__name__}: {self.key}"
            + (f" #{self.route_group}" if self.route_group else "nogroup")
            + ">"
        )

    @classmethod
    def _ordered_columns(cls):
        return [k for k in cls.__slots__ if not k.startswith("_")]

    @property
    def options(self):
        return DotDict(self.opts)

    @options.setter
    def options(self, value):
        """Validate options.

        Options must contain either a `handler` or a `generator` key.

        See `_get_handler` and `_get_generator` for more info.
        """
        handler = value.get("handler")
        generator = value.get("generator")
        assert bool(handler) != bool(generator), "Provide `handler` or `generator`"
        if handler:
            assert "klass_dotted_path" in handler
            assert "method_name" in handler
        else:
            assert "method_name" in generator
            assert "klass_dotted_path" in generator or "model" in generator
        self.opts = value

    @classmethod
    def from_row(cls, dbname, row):
        key, route, options, routing, endpoint_hash, route_group = row[1:-1]
        # TODO: #jsonb-ref
        options = json.loads(options)
        routing = json.loads(routing)
        init_args = (
            dbname,
            key,
            route,
            options,
            routing,
            endpoint_hash,
            route_group,
        )
        return cls(*init_args)

    def to_dict(self):
        return {k: getattr(self, k) for k in self._ordered_columns()}

    def to_row(self):
        row = self.to_dict()
        for k, v in row.items():
            if isinstance(v, (dict | list)):
                row[k] = json.dumps(v)
        return row

    @property
    def is_generator(self):
        """True if the rule yields its routes via a generator."""
        return bool(self.opts.get("generator"))

    @property
    def endpoint(self):
        """Lookup http.Endpoint to be used for the routing map."""
        if self.is_generator:
            raise ValueError(
                f"{self} is a generator rule: use `iter_routing_rules` instead"
            )
        handler = self._get_handler()
        pargs = self.handler_options.get("default_pargs", ())
        kwargs = self.handler_options.get("default_kwargs", {})
        endpoint = functools.partial(handler, *pargs, **kwargs)
        functools.update_wrapper(endpoint, handler)
        endpoint.routing = self.routing
        return endpoint

    @property
    def handler_options(self):
        return self.options.handler

    @property
    def generator_options(self):
        """Options of the generator (see `_get_generator`)."""
        return self.options.generator

    def iter_routing_rules(self, env):
        """Yield `(url, endpoint)` pairs to load in the routing map.

        A handler rule yields its own endpoint for each route.
        A generator rule delegates to its generator,
        which can yield any number of routes.
        """
        if not self.is_generator:
            endpoint = self.endpoint
            for url in self.routing["routes"]:
                yield (url, endpoint)
            return
        generator = self._get_generator(env)
        pargs = self.generator_options.get("default_pargs", ())
        kwargs = self.generator_options.get("default_kwargs", {})
        yield from generator(self, *pargs, **kwargs)

    def _get_handler(self):
        """Resolve endpoint handler lookup.

        `options` must contain `handler` key to provide:

            * the controller's klass via `klass_dotted_path`
            * the controller's method to use via `method_name`

        Lookup happens by:

            1. importing the controller klass module
            2. loading the klass
            3. accessing the method via its name

        If any of them is not found, a specific exception is raised.
        """
        return import_method(
            self.handler_options.klass_dotted_path, self.handler_options.method_name
        )

    def _get_generator(self, env):
        """Resolve routes generator lookup.

        `options` must contain `generator` key to provide either:

            * `model`, optional `res_id` and `method_name`:
              the method of the model (or of the record) is used.
              This is the preferred way as the generator
              can be extended via standard Odoo inheritance.
            * `klass_dotted_path` and `method_name`:
              same lookup as for handlers.

        The generator is called with the rule as first argument
        followed by `default_pargs` and `default_kwargs`.
        It must return an iterable of `(url, endpoint)`.
        Use `utils.make_endpoint` to build valid endpoints.
        """
        opts = self.generator_options
        if not opts.get("model"):
            return import_method(opts.klass_dotted_path, opts.method_name)
        if opts.model not in env:
            raise EndpointHandlerNotFound(f"Model `{opts.model}` not found")
        target = env[opts.model].sudo()
        if opts.get("res_id"):
            target = target.browse(opts.res_id).exists()
            if not target:
                raise EndpointHandlerNotFound(
                    f"Record `{opts.model}({opts.res_id})` not found"
                )
        try:
            return getattr(target, opts.method_name)
        except AttributeError as exc:
            raise EndpointHandlerNotFound(
                f"Method name `{opts.method_name}` not found"
            ) from exc
