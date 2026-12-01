Odoo exposes a database selector when more than one database matches the
dbfilter. That is useful for developers and dangerous for customers: anyone
who reaches `/web/database/selector` can pick any exposed database.

This module makes the choice conditional on debug mode:

* **Debug off** — only the production database is exposed. Odoo sees a
  single database and selects it automatically; the selector never appears.
* **Debug on** (`?debug=1`, `?debug=assets`, `?debug=tests`) — the test
  database is exposed as well, and Odoo redirects to
  `/web/database/selector` so the developer can pick.
