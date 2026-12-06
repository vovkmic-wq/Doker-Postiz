"""Run the focused E7 trend-selection integration test without pytest installed."""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import tempfile
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    script_dir = Path(__file__).resolve().parent
    acceptance = script_dir
    if not (acceptance / "trend_score_integration.py").is_file():
        acceptance = script_dir.parents[1] / "profiles"
    if str(acceptance) not in sys.path:
        sys.path.insert(0, str(acceptance))
    path = acceptance / "trend_score_integration.py"
    spec = importlib.util.spec_from_file_location("trend_score_integration", path)
    if spec is None or spec.loader is None:
        raise SystemExit("acceptance test module unavailable")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", choices=module.SELECTION_FIXTURES,
                        default=module.GLASS_GARDENS_FIXTURE)
    parser.add_argument("--retain-selection-for", metavar="SYNTHETIC_INSTANCE_ID",
                        help="retain one fresh G2 selection in new disposable clones")
    args = parser.parse_args(argv)
    with tempfile.TemporaryDirectory(prefix="trend-selection-acceptance-") as temporary:
        try:
            result = module.run_registered_score_command_and_replay(
                Path(temporary), fixture=args.fixture, standby_instance=args.retain_selection_for)
        except module.AcceptanceSkip as error:
            print(f"skipped: {error}")
            return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
