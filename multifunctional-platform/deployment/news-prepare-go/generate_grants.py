"""Export the checked 0.15.28 PostgreSQL contract at build time only."""

import ast
import inspect
import json
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parents[1] / "profiles"))
import news_prepare_hub_role as hub  # noqa: E402
import news_prepare_runner as runner  # noqa: E402
import news_prepare_schema as news  # noqa: E402


def bind(sql, count):
    assert sql.count("%s") == count
    for i in range(count):
        sql = sql.replace("%s", f"${i + 1}", 1)
    return sql.strip()


def contract(grants):
    return dict(zip(("tables", "columns", "sequences"), grants, strict=True))


(guard,) = [
    v.value
    for v in ast.walk(ast.parse(inspect.getsource(hub.require_hub_prepare_role)))
    if isinstance(v, ast.Constant)
    and isinstance(v.value, str)
    and v.value.startswith("SELECT session_user")
]
out = dict(
    identity=runner._PREPARATION_DB_IDENTITY_SQL.strip(),
    privileges=bind(runner._SHARED_ROLE_PRIVILEGES_SQL, 3),
    grants=bind(runner._OWN_SCHEMA_GRANTS_SQL, 2),
    columns=runner._COLUMN_PRIVILEGES,
    guard=guard,
    count=len(hub._GUARDED),
    news=contract(news.news_prepare_grant_contract()),
    hub=contract(hub.hub_prepare_grant_contract()),
)
raw = (json.dumps(out, default=sorted, sort_keys=True, indent=2) + "\n").encode()
target = here / "grants.json"
if sys.argv[1:] == ["--check"]:
    if target.read_bytes() != raw:
        raise SystemExit("NEWS_GRANTS_CONTRACT_DRIFT")
elif not sys.argv[1:]:
    target.write_bytes(raw)
else:
    raise SystemExit("expected --check or no arguments")
