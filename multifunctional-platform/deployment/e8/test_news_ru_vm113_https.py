"""Static contract for the VM113 HTTPS overlay; no Docker daemon is needed."""

from pathlib import Path

import pytest
import yaml

from a22n_compose_render_replay import _load_compose_documents


OVERLAY = Path(__file__).with_name("compose.news-ru-vm113-https.yaml")
ORIGIN = "https://postiz-news.vm113.home.arpa"
SETTINGS_ROOT = "/srv/max-postiz-e1/news-ru-production-vm113"


@pytest.fixture
def postiz_overlay():
    (document,) = _load_compose_documents(OVERLAY.read_bytes())
    assert set(document) == {"services"}
    assert set(document["services"]) == {"postiz"}
    return document["services"]["postiz"]


def test_https_overlay_replaces_ports_to_publish_only_loopback(postiz_overlay):
    # The replay loader strips !override. Check that the actual source still
    # replaces inherited ports instead of appending to them during Compose merge.
    document = yaml.compose(OVERLAY.read_bytes(), Loader=yaml.SafeLoader)
    services = dict((key.value, value) for key, value in document.value)["services"]
    postiz = dict((key.value, value) for key, value in services.value)["postiz"]
    assert dict((key.value, value) for key, value in postiz.value)["ports"].tag == "!override"
    assert postiz_overlay["ports"] == [
        {"target": 5443, "published": "443", "host_ip": "127.0.0.1", "protocol": "tcp"}
    ]


def test_https_overlay_requires_direct_image_id_and_keeps_secure_cookies(postiz_overlay):
    assert postiz_overlay["image"].startswith(
        "sha256:${NEWS_RU_VM113_POSTIZ_IMAGE_SHA256:?"
    )
    assert postiz_overlay["image"].endswith("}")
    assert postiz_overlay["pull_policy"] == "never"
    assert postiz_overlay["environment"] == {
        "MAIN_URL": ORIGIN,
        "FRONTEND_URL": ORIGIN,
        "NEXT_PUBLIC_BACKEND_URL": f"{ORIGIN}/api",
        "EDITORIAL_INSTANCE_ID": "news-ru-production-vm113",
        "EDITORIAL_INSTANCE_PROFILE": "news",
        "NOT_SECURED": "",
    }


def test_https_overlay_binds_preexisting_files_read_only_and_checks_internal_api(postiz_overlay):
    names = {
        "/etc/nginx/nginx.conf": "https-nginx/nginx.conf",
        "/run/news-tls/tls.crt": "tls-staging/tls.crt",
        "/run/news-tls/tls.key": "tls-staging/tls.key",
    }
    mounts = postiz_overlay["volumes"]
    assert len(mounts) == len(names)
    assert {mount["target"] for mount in mounts} == names.keys()
    for mount in mounts:
        assert mount == {
            "type": "bind",
            "source": f"{SETTINGS_ROOT}/{names[mount['target']]}",
            "target": mount["target"],
            "read_only": True,
            "bind": {"create_host_path": False},
        }
    command = postiz_overlay["healthcheck"]["test"]
    assert command[:3] == ["CMD", "node", "-e"]
    (script,) = command[3:]
    assert "fetch('http://127.0.0.1:5000/api/auth/can-register'" in script
    assert "redirect: 'error'" in script
    assert "if (!response.ok) process.exitCode = 1" in script
