# Copyright (C) 2026 Vertel Sverige AB
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html).

{
    'name': 'Web: Choose Database in Debug',
    'summary': 'Show the database selector only in debug mode; '
               'default to the production database otherwise.',
    'description': '''
Choose Database in Debug
========================

Odoo exposes a database selector when more than one database matches the
dbfilter. That is useful for developers and dangerous for customers: a
visitor who reaches ``/web/database/selector`` can pick any exposed
database.

This module makes the choice conditional on debug mode:

* **Debug off** — only the production database is exposed. Odoo sees a
  single database and selects it automatically; the selector never
  appears.
* **Debug on** (``?debug=1``, ``?debug=assets`` or ``?debug=tests``) — the
  test database is exposed as well, and Odoo redirects to
  ``/web/database/selector`` so the developer can pick.

Configuration
-------------

The module must be loaded **server-wide**, because it patches
``odoo.http.db_filter`` which runs before any registry is opened::

    server_wide_modules = web,auth_admin,web_choose_db

``proxy_mode = True`` is required for the same reason as in
``dbfilter_from_header``: behind a reverse proxy the Host header is not
trustworthy on its own.

The production database is the **first** entry of ``db_name``::

    db_name = account18,account18_test

Every other entry in ``db_name`` is treated as a test database and is only
exposed in debug mode.
''',
    'category': 'Hidden',
    'version': '18.0.1.0.0',
    'depends': ['web'],
    'author': 'Vertel Sverige AB',
    'website': 'https://vertel.se/apps/odoo-web/web_choose_db',
    'license': 'LGPL-3',
    'installable': True,
    'auto_install': False,
    'application': False,
}
