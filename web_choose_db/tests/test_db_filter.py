# Copyright (C) 2026 Vertel Sverige AB
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html).
"""Unit tests for the dbfilter patch.

The tests exercise the decision logic directly rather than going through
HTTP: ``db_filter`` is a plain function over (dbs, request), so the four
combinations that matter are cheap to prove here.

    debug off, one db   -> one entry   -> Odoo selects it, no selector
    debug off, two dbs  -> one entry   -> production only
    debug on,  two dbs  -> two entries -> Odoo shows the selector
    debug on,  one db   -> one entry   -> nothing to choose

The last case is the one that is easy to get wrong: asking for debug must
not invent a database that does not exist.
"""

from unittest.mock import patch

from odoo.addons.web_choose_db.controllers.db_filter import (
    _add_debug_to_location,
    _debug_requested,
    _exposed_databases,
    db_filter,
)
from odoo.tests import BaseCase, tagged

# Pretend db_name = account18,account18_test
DB_NAME = 'account18,account18_test'
ALL_DBS = ['account18', 'account18_test']


class FakeRequest:
    """Just enough of a werkzeug Request for the args lookup."""

    def __init__(self, debug=None):
        self.args = {} if debug is None else {'debug': debug}


class FakeHttp:
    def __init__(self, debug=None):
        self.httprequest = FakeRequest(debug)


def _call(dbs, debug=None, db_name=DB_NAME):
    """Run db_filter with a stubbed request and stubbed config."""
    with patch(
        'odoo.addons.web_choose_db.controllers.db_filter.config.get',
        side_effect=lambda key, default=None: {
            'db_name': db_name,
        }.get(key, default),
    ), patch(
        'odoo.addons.web_choose_db.controllers.db_filter.http.request',
        FakeHttp(debug),
    ):
        return db_filter(dbs)


@tagged('post_install', '-at_install')
class TestDbFilter(BaseCase):

    def test_debug_off_exposes_production_only(self):
        """Debug off, both databases exist -> production only."""
        self.assertEqual(_call(ALL_DBS, debug=None), ['account18'])

    def test_debug_off_with_explicit_zero(self):
        """?debug=0 must behave like no debug at all."""
        self.assertEqual(_call(ALL_DBS, debug='0'), ['account18'])

    def test_debug_off_with_false(self):
        """?debug=false must behave like no debug at all."""
        self.assertEqual(_call(ALL_DBS, debug='false'), ['account18'])

    def test_debug_on_exposes_both(self):
        """Debug on, both databases exist -> the selector can appear."""
        self.assertEqual(_call(ALL_DBS, debug='1'), ['account18', 'account18_test'])

    def test_debug_assets_exposes_both(self):
        """Odoo also accepts ?debug=assets; it counts as debug."""
        self.assertEqual(_call(ALL_DBS, debug='assets'), ['account18', 'account18_test'])

    def test_debug_on_does_not_invent_missing_database(self):
        """Debug on, test db missing -> still only production.

        Otherwise Odoo would offer a database that does not exist and the
        selector would lead to a 404.
        """
        self.assertEqual(_call(['account18'], debug='1'), ['account18'])

    def test_debug_on_debugging_only_database(self):
        """A single existing database never produces a selector."""
        self.assertEqual(len(_call(['account18_test'], debug='1')), 1)

    def test_missing_production_falls_back_to_what_exists(self):
        """If the production db is gone, expose whatever db_name matches.

        Narrowing to nothing would leave Odoo with no database at all on a
        host where only the test database exists (a renamed or freshly
        cloned environment).
        """
        self.assertEqual(_call(['account18_test'], debug=None), ['account18_test'])

    def test_no_db_name_leaves_filter_untouched(self):
        """Without db_name the module must not narrow anything."""
        with patch(
            'odoo.addons.web_choose_db.controllers.db_filter._db_filter_original',
            side_effect=lambda dbs, host=None: sorted(dbs),
        ):
            self.assertEqual(_call(ALL_DBS, debug=None, db_name=''), sorted(ALL_DBS))

    def test_unknown_databases_are_ignored(self):
        """Databases outside db_name are never exposed, even in debug."""
        self.assertEqual(
            _call(['account18', 'account18_test', 'some_other'], debug='1'),
            ['account18', 'account18_test'],
        )


@tagged('post_install', '-at_install')
class TestRedirectKeepsDebug(BaseCase):
    """The selector must be reachable *with* debug after the redirect.

    Without this, ``/web/login?debug=1`` redirects to the bare selector, the
    dbfilter runs again with debug off, and the developer sees one database
    instead of two. That was the original bug.
    """

    def test_debug_survives_redirect_to_selector(self):
        self.assertEqual(
            _add_debug_to_location('/web/database/selector', '1'),
            '/web/database/selector?debug=1',
        )

    def test_debug_assets_survives(self):
        self.assertEqual(
            _add_debug_to_location('/web/database/selector', 'assets'),
            '/web/database/selector?debug=assets',
        )

    def test_no_debug_no_parameter_added(self):
        self.assertEqual(
            _add_debug_to_location('/web/database/selector', None),
            '/web/database/selector',
        )

    def test_existing_debug_not_duplicated(self):
        self.assertEqual(
            _add_debug_to_location('/web/database/selector?debug=1', '1'),
            '/web/database/selector?debug=1',
        )

    def test_existing_query_uses_ampersand(self):
        self.assertEqual(
            _add_debug_to_location('/web/database/selector?foo=bar', '1'),
            '/web/database/selector?foo=bar&debug=1',
        )

    def test_other_redirects_untouched(self):
        self.assertEqual(
            _add_debug_to_location('/odoo/settings', '1'), '/odoo/settings'
        )

    def test_non_string_location_untouched(self):
        sentinel = object()
        self.assertIs(_add_debug_to_location(sentinel, '1'), sentinel)


@tagged('post_install', '-at_install')
class TestHelpers(BaseCase):

    def test_debug_requested_parsing(self):
        """Only 0/false/absent mean off; everything else means on."""
        self.assertFalse(_debug_requested(FakeRequest(None)))
        self.assertFalse(_debug_requested(FakeRequest('')))
        self.assertFalse(_debug_requested(FakeRequest('0')))
        self.assertFalse(_debug_requested(FakeRequest('FALSE')))
        self.assertTrue(_debug_requested(FakeRequest('1')))
        self.assertTrue(_debug_requested(FakeRequest('assets')))
        self.assertTrue(_debug_requested(FakeRequest('tests')))

    def test_exposed_databases_parsing(self):
        with patch(
            'odoo.addons.web_choose_db.controllers.db_filter.config.get',
            side_effect=lambda key, default=None: {
                'db_name': ' account18 , account18_test ',
            }.get(key, default),
        ):
            self.assertEqual(_exposed_databases(), ['account18', 'account18_test'])

    def test_exposed_databases_empty(self):
        with patch(
            'odoo.addons.web_choose_db.controllers.db_filter.config.get',
            side_effect=lambda key, default=None: default,
        ):
            self.assertEqual(_exposed_databases(), [])
