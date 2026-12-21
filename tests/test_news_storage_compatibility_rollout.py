import json
from hashlib import sha256
from pathlib import Path
from runpy import run_path
from unittest.mock import Mock

import pytest

MODULE = (
    Path(__file__).resolve().parents[1]
    / "multifunctional-platform/deployment/e8/news_storage_compatibility_rollout.py"
)
rollout = run_path(str(MODULE))
render = rollout["render"]


def test_staging_image_replacement_keeps_both_guards(monkeypatch):
    source = (
        b"img='sha256:" + b"a" * 64 + b"'\nassert current()==img\nlock()\nassert current()==img\n"
    )
    update = rollout["render_staging"]
    monkeypatch.setitem(update.__globals__, "STAGING_ORIGINAL", sha256(source).hexdigest())
    monkeypatch.setitem(update.__globals__, "STAGING_IMAGE", "sha256:" + "a" * 64)
    result = update(source)
    assert result == source.replace(b"a" * 64, rollout["RSS_IMAGE"][7:].encode())
    for changed in (source + b"# changed", result, source.replace(b"lock()", b"pass")):
        with pytest.raises(ValueError, match="NEWS_STAGING_BASE_CHANGED"):
            update(changed)


def test_refuse_unpinned_checker():
    with pytest.raises(ValueError, match="NEWS_COMPATIBILITY_BASE_CHANGED"):
        render(b"untrusted")


@pytest.mark.parametrize("change", ["none", "policy", "image", "container"])
def test_only_rss_receives_the_extra_pin(monkeypatch, change, tmp_path):
    base = b"""for name in readers:
 argv=['docker','exec',name]
 a=subprocess.run(argv+['-B','-c',probe,json.dumps(mods),op,pin])
assert digest()==pin
"""
    monkeypatch.setitem(render.__globals__, "ORIGINAL", sha256(base).hexdigest())
    script = tmp_path / "synthetic.py"
    script.write_bytes(render(base))
    rss = "news-ru-vm113-live-rss-news-poll-worker-1"
    pin = "45dff11a10e30f85ab1dcf9665557b18d527972b4d2c30d63e8f2538fa51d8c5"
    run = Mock()
    reader = {
        "Id": "fixed",
        "Name": rss,
        "Image": "other" if change == "image" else rollout["RSS_IMAGE"],
    }
    run.check_output.side_effect = [
        json.dumps([reader]),
        json.dumps([{"Id": "other" if change == "container" else "fixed"}]),
    ]
    env = dict(
        readers=[rss, "issuer"],
        subprocess=run,
        json=json,
        pin="other" if change == "policy" else pin,
        digest=lambda: pin,
        mods={"storage_governance_runtime.py": "prior"},
        probe="probe",
        op="new_collection",
    )
    if change != "none":
        with pytest.raises(AssertionError if change == "container" else RuntimeError):
            run_path(str(script), init_globals=env)
        if change != "container":
            run.run.assert_not_called()
        return
    run_path(str(script), init_globals=env)
    first, second = [call.args[0] for call in run.run.call_args_list]
    assert first[2] == "fixed"
    assert json.loads(first[-3]) == {"storage_governance_runtime.py": rollout["RSS_RUNTIME"]}
    assert second[2] == "issuer"
    assert json.loads(second[-3]) == {"storage_governance_runtime.py": "prior"}
