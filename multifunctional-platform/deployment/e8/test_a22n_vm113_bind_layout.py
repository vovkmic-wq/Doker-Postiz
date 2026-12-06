import json

import pytest

from a22n_vm113_bind_layout import MODEL_MOUNTS, MODEL_ROOT, bind_vm113_models, freeze_bind_layout


ROOT = "/srv/max-postiz-e1/a22n-vm113-test"


@pytest.mark.parametrize(("source", "secret", "error"), [
    (ROOT + "/data", ROOT + "/key", None),
    (ROOT + "/../production", ROOT + "/key", "A22N_VM113_BIND_SOURCE_OUTSIDE_ROOT"),
    (ROOT + "-other/data", ROOT + "/key", "A22N_VM113_BIND_SOURCE_OUTSIDE_ROOT"),
    (ROOT + "/data", "/run/secrets/production", "A22N_VM113_SECRET_SOURCE_OUTSIDE_ROOT"),
])
def test_vm113_bind_layout_scopes_paths_and_disables_autocreate(source, secret, error):
    mount = {"type": "bind", "source": source, "target": "/data", "read_only": True}
    compose = {"services": {"news": {"volumes": [mount]}}, "secrets": {"key": {"file": secret}}}
    raw = json.dumps(compose).encode()
    if error:
        with pytest.raises(ValueError, match=error):
            freeze_bind_layout(raw, ROOT)
    else:
        frozen = freeze_bind_layout(raw, ROOT)
        assert freeze_bind_layout(frozen, ROOT) == frozen
        assert json.loads(frozen)["services"]["news"]["volumes"][0] == {
            **mount, "bind": {"create_host_path": False}
        }


def test_vm113_model_mounts_allow_only_pinned_read_only_router_files():
    mounts = [
        {"type": "bind", "source": f"{ROOT}/{fixture}/model.gguf", "target": target, "read_only": True}
        for target, (fixture, _) in MODEL_MOUNTS.items()
    ]
    compose = {"name": "a22n-vm113-news-audit", "services": {"llama-router": {"volumes": mounts}}}
    frozen = bind_vm113_models(json.dumps(compose).encode(), ROOT)
    assert bind_vm113_models(frozen, ROOT) == frozen
    bound = json.loads(frozen)
    for mount in bound["services"]["llama-router"]["volumes"]:
        assert mount["source"] == str(MODEL_ROOT / MODEL_MOUNTS[mount["target"]][1] / "model.gguf")
        assert mount["read_only"] is True and mount["bind"]["create_host_path"] is False
    mounts[0]["read_only"] = False
    with pytest.raises(ValueError, match="A22N_VM113_MODEL_LAYOUT_INVALID"):
        bind_vm113_models(json.dumps(compose).encode(), ROOT)
    bound["services"]["other"] = bound["services"].pop("llama-router")
    with pytest.raises(ValueError, match="A22N_VM113_BIND_SOURCE_OUTSIDE_ROOT"):
        freeze_bind_layout(json.dumps(bound).encode(), ROOT)
