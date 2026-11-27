"""Run the focused E7 trend-selection integration test without pytest installed."""

from __future__ import annotations

from contextlib import contextmanager
import importlib.util
import sys
import tempfile
from pathlib import Path
from types import ModuleType


class _Skip(Exception):
    pass


class _Mark:
    @staticmethod
    def parametrize(*_args, **_kwargs):
        return lambda function: function


def _pytest_compat() -> ModuleType:
    module = ModuleType("pytest")
    module.mark = _Mark()
    module.skip = lambda message: (_ for _ in ()).throw(_Skip(message))
    module.fail = lambda message: (_ for _ in ()).throw(AssertionError(message))

    @contextmanager
    def raises(exception, match=None):
        try:
            yield
        except exception as error:
            if match is not None and match not in str(error):
                raise AssertionError(f"exception did not match {match!r}") from error
        else:
            raise AssertionError(f"expected {exception.__name__}")

    module.raises = raises
    return module


def main() -> int:
    acceptance = Path(__file__).resolve().parents[2] / "profiles"
    if str(acceptance) not in sys.path:
        sys.path.insert(0, str(acceptance))
    sys.modules.setdefault("pytest", _pytest_compat())
    path = acceptance / "test_trend_score_runner.py"
    spec = importlib.util.spec_from_file_location("test_trend_score_runner", path)
    if spec is None or spec.loader is None:
        raise SystemExit("acceptance test module unavailable")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    with tempfile.TemporaryDirectory(prefix="trend-selection-acceptance-") as temporary:
        try:
            module.test_registered_score_command_and_replay(Path(temporary))
        except _Skip as error:
            print(f"skipped: {error}")
            return 2
    print("1 passed; 0 skipped; publishable=false; external sends=0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
