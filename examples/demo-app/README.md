# Demo app: split bills

A small bill-splitting API used to show onbelay at work. Python 3.8+ standard library and SQLite, nothing to install.

```sh
python3 app.py            # http://127.0.0.1:8000
python3 -m unittest       # the app's own tests
```

What it contains, on purpose:

| Piece | File | Why it is here |
|---|---|---|
| One money path, integer cents | `split.py`, `docs/money.md` | a DEEP area with a doc that must change with the code |
| One tenancy rule | `app.py` (`X-Group-Key`) | every query is scoped to the caller's group |
| One migration | `migrations/001_init.sql` | `migrations/**` has a DEEP tier floor |
| One HTML page | `static/index.html` | a UI change for the design gate |
| A seeded ledger | `.onbelay/ledger.md` | five ready items; L-003 waits on L-002 |

`onbelay.config.json` maps `split.py` to `docs/money.md` and sets the tier floor. `make prove` in the kit root copies this folder to a temp directory and runs the gates against it.

## API

| Method and path | Body | Returns |
|---|---|---|
| `POST /api/groups` | `{"name", "members": [names]}` | the group, its members and its `key` |
| `GET /api/groups/ID` | | the group and members |
| `POST /api/groups/ID/bills` | `{"payer_id", "description", "total_cents"}` | the bill and its shares |
| `GET /api/groups/ID/balances` | | `{"balances": {member_id: cents}}` |

Every `/api/groups/ID...` call needs the header `X-Group-Key: <key>`. A key for another group gets 404.
