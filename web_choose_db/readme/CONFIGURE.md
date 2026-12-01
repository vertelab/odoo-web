The module must be loaded **server-wide**, because it patches
`odoo.http.db_filter`, which runs before any registry is opened:

    server_wide_modules = web,auth_admin,web_choose_db

`proxy_mode = True` is required for the same reason as in
`dbfilter_from_header`: behind a reverse proxy the Host header is not
trustworthy on its own.

The production database is the **first** entry of `db_name`:

    db_name = account18,account18_test

Every other entry is treated as a test database and is only exposed in
debug mode. If a database in `db_name` does not exist, it is silently
ignored — the module never offers a database that is not there.
