# Plugins

`BOARD_PLUGINS` names a folder of your instance. Without it, nothing changes.

- Every `*.py` there is imported by the web server and fills the registries of `board/plugins.py`: extra GET routes,
  account fields and alert rules, filters and groupings, project tabs, script flags. Publishers never load them;
  `ledger.py alert` / `import-accounts` and `collect.py` run from a shell do.
- `IMPORT_CHECKS`: `fn(row)` returning a problem text refuses `ledger.py import-accounts` (all or nothing).
- Every `*.js` there is served after `BOARD_UI_SCRIPT` in `/instance.js`, before the page script. It sets
  `window.BOARD`; functions in `BOARD.setup` run once the page script has defined its views and labels, before the first
  render. `BOARD.accountRows`, `accountExtra`, `accountFilters`, `accountGroupOptions`, `projectSections`,
  `viewProject`, `viewTitles` and `filterMax` add to the pages.

```python
import plugins
plugins.ROUTES["/api/hello"] = lambda query: {"hello": "world"}
```

Plugins are your own code, run with the server's rights: only point this at a folder you control. A plugin that fails to
import is reported in the log and skipped.
