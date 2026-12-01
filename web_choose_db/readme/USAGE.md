1. Open the site normally. You land in the production database; there is no
   database selector.
2. Append `?debug=1` to the URL. Odoo shows `/web/database/selector` with
   both databases.
3. Pick the test database. The choice is stored in the session, so it
   survives navigation — but the dbfilter still applies on every request.
4. Log out, or remove the debug parameter and start a new session, to
   return to production.
