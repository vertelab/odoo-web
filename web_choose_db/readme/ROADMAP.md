* Allow the debug parameter to be inherited from a cookie so a developer
  does not have to keep `?debug=1` in the URL.
* Report a warning in the log when `db_name` lists a database that does
  not exist, instead of ignoring it silently.
