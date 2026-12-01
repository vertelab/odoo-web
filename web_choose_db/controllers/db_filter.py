# Copyright (C) 2026 Vertel Sverige AB
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html).
"""Expose the test database only while debugging.

Why this is a server-wide module
--------------------------------
``odoo.http.db_filter`` is called from ``Request._get_session_and_dbname()``
*before* a database is selected and before any registry is opened. A regular
module is loaded per database, after the registry exists, so it can never
run early enough. The patch below is therefore only applied when this module
is in ``server_wide_modules`` — exactly the guard ``dbfilter_from_header``
uses, and for the same reason.

What the patch does
-------------------
Odoo's own ``db_filter`` narrows the list of databases in two steps:

1. ``dbfilter`` (regex), if set;
2. otherwise ``db_name``, treated as a comma-separated list of *exposed*
   databases.

The result reaches ``Request._get_session_and_dbname()``, which does::

    all_dbs = db_list(force=True, host=host)
    if len(all_dbs) == 1:
        dbname = all_dbs[0]          # monodb — no selector

So the selector appears **only** when the filtered list has more than one
entry. This module does not build a selector: it decides whether the list
has one entry or several.

* Debug off -> only the production database (first entry of ``db_name``).
  One entry, Odoo selects it, no selector.
* Debug on  -> every entry of ``db_name``. Several entries, Odoo redirects
  to ``/web/database/selector``.

Why the query string and not ``session.debug``
----------------------------------------------
``session.debug`` is set by ``web.models.ir_http`` *after*
``_get_session_and_dbname()`` has already run, so it is empty at this point.
The ``?debug=`` parameter has to be read from the request itself.
"""

import logging

from odoo import http
from odoo.tools import config

_logger = logging.getLogger(__name__)

# Values Odoo accepts for ?debug= (see web.models.ir_http).
# '0' and 'false' explicitly disable debug.
DEBUG_OFF_VALUES = frozenset({'', '0', 'false'})

_db_filter_original = http.db_filter


def _debug_requested(httprequest):
    """Return True when the request asks for debug mode.

    ``?debug`` with no value counts as on, matching Odoo's own behaviour
    where any value other than 0/false enables debug.
    """
    raw = httprequest.args.get('debug')
    if raw is None:
        return False
    return raw.strip().lower() not in DEBUG_OFF_VALUES


def _exposed_databases():
    """The databases this module is willing to expose, production first.

    ``db_name`` is a comma-separated list; the first entry is production and
    the rest are test databases. Returns an empty list when ``db_name`` is
    not set, in which case the patch stays out of the way.
    """
    db_name = config.get('db_name') or ''
    return [db.strip() for db in db_name.split(',') if db.strip()]


def db_filter(dbs, host=None):
    """Narrow ``dbs`` to production, or to production + test in debug mode."""
    exposed = _exposed_databases()
    if not exposed:
        # Nothing configured: keep Odoo's behaviour untouched.
        return _db_filter_original(dbs, host)

    production = exposed[0]

    try:
        httprequest = http.request.httprequest
    except (AttributeError, RuntimeError):
        # Outside a request (cron, tests, CLI): never widen the list.
        httprequest = None

    if httprequest is not None and _debug_requested(httprequest):
        wanted = set(exposed)
    else:
        wanted = {production}

    # Intersect with what actually exists so a stale db_name entry cannot
    # make Odoo offer a database that is not there.
    result = sorted(wanted.intersection(dbs))

    if not result:
        # The production database is missing (renamed, not yet created, or
        # this is a test-only host). Narrowing to nothing would leave Odoo
        # with no database at all, so fall back to whatever matches db_name.
        result = sorted(set(exposed).intersection(dbs))

    return result


def _install_patch():
    """Apply the patch only when this module is loaded server-wide."""
    if not config.get('proxy_mode'):
        _logger.warning(
            "web_choose_db: proxy_mode is off — the database selector is "
            "left unchanged. Set proxy_mode = True in odoo.conf."
        )
        return False

    if 'web_choose_db' not in config.get('server_wide_modules', ''):
        _logger.warning(
            "web_choose_db: not in server_wide_modules — the database "
            "selector is left unchanged. Add it to server_wide_modules."
        )
        return False

    http.db_filter = db_filter
    _logger.info(
        "web_choose_db: http.db_filter patched (production=%r, "
        "test databases=%r)",
        _exposed_databases()[:1],
        _exposed_databases()[1:],
    )
    return True


_installed = _install_patch()
