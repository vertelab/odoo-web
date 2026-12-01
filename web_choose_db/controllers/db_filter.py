# -*- coding: utf-8 -*-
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

The second patch: keep ``?debug=`` across the redirect
------------------------------------------------------
Patching ``db_filter`` alone is not enough. The redirect is issued by
``web.controllers.utils.ensure_db()``::

    if not db:
        werkzeug.exceptions.abort(request.redirect(redirect, 303))

``redirect`` defaults to ``'/web/database/selector'`` — with no query
string. The browser therefore lands on the selector **without** ``?debug=``,
``db_filter`` runs again, sees debug off, and returns a single database.
The selector renders one entry and the developer cannot choose.

That was the original bug: the list was correct on ``/web/login?debug=1``
but the selector it redirected to had lost the parameter. ``ensure_db`` is
patched here so the debug parameter survives the redirect. ``session.debug``
is not an option: it is set by ``web.models.ir_http._handle_debug()``, which
runs after ``_get_session_and_dbname()``.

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


def _add_debug_to_location(location, debug):
    """Return ``location`` with ``debug=<debug>`` appended when relevant.

    Only redirects into ``/web/database/`` are touched: that is where
    ``db_filter`` runs again and where losing the parameter breaks the
    selector. An existing ``debug=`` is left alone so we never override a
    target that already carries its own value.
    """
    if debug is None or not isinstance(location, str):
        return location
    if 'debug=' in location:
        return location
    if '/web/database/' not in location:
        return location
    separator = '&' if '?' in location else '?'
    return '%s%sdebug=%s' % (location, separator, debug)


def _patch_redirect():
    """Keep ``?debug=`` when anything redirects to the database selector.

    ``ensure_db`` is imported by name into several controllers
    (``web.controllers.home``, ``auth_oauth``, ``auth_signup``), so patching
    the function in one module is not enough — the other modules hold their
    own reference. Every one of them ends up in ``Request.redirect``, which
    is a single choke point and therefore the right place to patch.

    Without this, the redirect issued by ``ensure_db`` (``redirect``
    defaults to ``'/web/database/selector'``, no query string) drops
    ``?debug=``. The browser lands on the selector without debug,
    ``db_filter`` narrows to one database, and the developer sees a single
    entry instead of a choice.
    """
    original = http.Request.redirect

    if getattr(original, '_web_choose_db_patched', False):
        return True

    def redirect(self, location, code=303, local=True):
        try:
            httprequest = self.httprequest
        except AttributeError:
            httprequest = None

        if httprequest is not None:
            location = _add_debug_to_location(
                location, httprequest.args.get('debug')
            )

        return original(self, location, code=code, local=local)

    redirect._web_choose_db_patched = True
    http.Request.redirect = redirect
    _logger.info("web_choose_db: Request.redirect patched (keeps ?debug=)")
    return True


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

    try:
        _patch_redirect()
    except Exception:  # noqa: BLE001 — a failed patch must not kill the server
        _logger.exception(
            "web_choose_db: could not patch Request.redirect — the selector "
            "will lose ?debug= on redirect. The dbfilter patch is still active."
        )

    return True


_installed = _install_patch()
