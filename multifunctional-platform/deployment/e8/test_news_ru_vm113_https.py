"""Static contract for the VM113 HTTPS overlay; no Docker daemon is needed."""

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from a22n_compose_render_replay import _load_compose_documents


OVERLAY = Path(__file__).with_name("compose.news-ru-vm113-https.yaml")
LAN_NGINX = Path(__file__).with_name("postiz-news-ru-vm113-lan-origin.nginx.conf")
FULL_NGINX = Path(__file__).with_name("nginx.news-ru-vm113-lan.conf")
LAN_NFT = Path(__file__).parent / "systemd" / "postiz-lan-access.nft"
LAN_RELAY_UNIT = Path(__file__).parent / "systemd" / "postiz-lan-access.service"
GUEST_RELAY_UNIT = Path(__file__).parent / "systemd" / "news-ru-vm113-lan-relay.service"
FIREWALL_UNIT = Path(__file__).parent / "systemd" / "postiz-lan-access-firewall.service"
FIREWALL_GUARD_UNIT = Path(__file__).parent / "systemd" / "postiz-lan-access-guard.service"
FIREWALL_GUARD_TIMER = Path(__file__).parent / "systemd" / "postiz-lan-access-guard.timer"
FIREWALL_FAIL_CLOSED_UNIT = Path(__file__).parent / "systemd" / "postiz-lan-access-fail-closed.service"
FIREWALL_GUARD_SCRIPT = Path(__file__).parent / "systemd" / "postiz_lan_access_guard.py"
LAN_LEAF_CERT = Path(__file__).with_name("postiz-vm113-lan-leaf.cer")
ORIGIN = "https://10.20.30.142"
SETTINGS_ROOT = "/srv/max-postiz-e1/news-ru-production-vm113"

_GUARD_SPEC = importlib.util.spec_from_file_location(
    "postiz_lan_access_guard", FIREWALL_GUARD_SCRIPT
)
assert _GUARD_SPEC is not None and _GUARD_SPEC.loader is not None
_GUARD = importlib.util.module_from_spec(_GUARD_SPEC)
_GUARD_SPEC.loader.exec_module(_GUARD)


def _nft_match(left, right):
    return {"match": {"op": "==", "left": left, "right": right}}


def _nft_rule(comment, expr, handle):
    return {
        "rule": {
            "family": "inet",
            "table": "postiz_lan_access",
            "chain": "input",
            "handle": handle,
            "comment": comment,
            "expr": [*expr[:-1], {"counter": {"packets": 7, "bytes": 1234}}, expr[-1]],
        }
    }


def _nft_ruleset():
    return {
        "nftables": [
            {
                "metainfo": {
                    "version": "1.1.3",
                    "release_name": "nftables",
                    "json_schema_version": 1,
                }
            },
            {"table": {"family": "inet", "name": "postiz_lan_access", "handle": 17}},
            {
                "chain": {
                    "family": "inet",
                    "table": "postiz_lan_access",
                    "name": "input",
                    "handle": 1,
                    "type": "filter",
                    "hook": "input",
                    "prio": -110,
                    "policy": "accept",
                }
            },
            _nft_rule(
                "Postiz HTTPS from LAN only",
                [
                    _nft_match({"meta": {"key": "iifname"}}, "vmbr0"),
                    _nft_match({"payload": {"protocol": "ip", "field": "daddr"}}, "10.20.30.142"),
                    _nft_match(
                        {"payload": {"protocol": "ip", "field": "saddr"}},
                        {"prefix": {"addr": "10.20.30.0", "len": 24}},
                    ),
                    _nft_match({"payload": {"protocol": "tcp", "field": "dport"}}, 443),
                    {"accept": None},
                ],
                2,
            ),
            _nft_rule(
                "Deny non-LAN Postiz HTTPS",
                [
                    _nft_match({"payload": {"protocol": "ip", "field": "daddr"}}, "10.20.30.142"),
                    _nft_match({"payload": {"protocol": "tcp", "field": "dport"}}, 443),
                    {"drop": None},
                ],
                3,
            ),
        ]
    }


@pytest.fixture
def postiz_overlay():
    (document,) = _load_compose_documents(OVERLAY.read_bytes())
    assert set(document) == {"services"}
    assert set(document["services"]) == {"postiz"}
    return document["services"]["postiz"]


def test_https_overlay_replaces_ports_with_the_systemd_loopback_bridge(postiz_overlay):
    # The replay loader strips !override. Check that Compose does not compete
    # with the socket-activated listener on 127.0.0.1:443.
    document = yaml.compose(OVERLAY.read_bytes(), Loader=yaml.SafeLoader)
    services = dict((key.value, value) for key, value in document.value)["services"]
    postiz = dict((key.value, value) for key, value in services.value)["postiz"]
    assert dict((key.value, value) for key, value in postiz.value)["ports"].tag == "!override"
    assert postiz_overlay["ports"] == []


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


def test_lan_nginx_rewrites_the_embedded_backend_url_to_the_published_origin():
    snippet = LAN_NGINX.read_text(encoding="utf-8")

    assert 'proxy_set_header Accept-Encoding "";' in snippet
    assert "sub_filter_once off;" in snippet
    assert (
        'sub_filter "https://postiz-news.vm113.home.arpa/api" '
        '"https://10.20.30.142/api";'
    ) in snippet

    complete_config = FULL_NGINX.read_bytes()
    import hashlib

    assert hashlib.sha256(complete_config).hexdigest() == (
        "92ba8f3bde64eb641524f21ee6b631c31d3eaef13abb4d7444d56841e569eb6c"
    )
    assert b"listen 5443 ssl default_server;" in complete_config
    assert b"listen 127.0.0.1:5000 default_server;" in complete_config
    assert b'sub_filter_once off;' in complete_config
    assert b'"https://10.20.30.142/api";' in complete_config


def test_full_lan_nginx_allows_only_documented_hosts_and_overwrites_forwarded_ip():
    text = FULL_NGINX.read_text(encoding="utf-8")

    assert 'map "$server_port:$http_host" $news_origin_allowed {' in text
    assert '"5443:10.20.30.142"            1;' in text
    assert '"5443:postiz-news.vm113.home.arpa" 1;' in text
    assert '"5000:127.0.0.1:5000"          1;' in text
    assert "default                         0;" in text
    assert "if ($news_origin_allowed = 0) { return 444; }" in text
    assert text.count("listen 5443 ssl default_server;") == 1
    assert text.count("listen 127.0.0.1:5000 default_server;") == 1
    assert "$proxy_add_x_forwarded_for" not in text
    assert text.count("proxy_set_header X-Forwarded-For $remote_addr;") == 3


def test_full_lan_nginx_limits_upload_body_only_on_the_documented_postiz_route():
    text = FULL_NGINX.read_text(encoding="utf-8")

    assert "client_max_body_size        2m;" in text
    assert "location = /api/media/upload-server {\n            client_max_body_size 12m;" in text
    assert text.count("client_max_body_size") == 2
    assert "client_max_body_size 2g;" not in text.lower()
    assert "proxy_pass http://localhost:3000/media/upload-server;" in text


def test_lan_firewall_is_bound_to_the_proxmox_lan_interface_and_subnet():
    rules = LAN_NFT.read_text(encoding="utf-8")

    assert 'iifname "vmbr0" ip daddr 10.20.30.142' in rules
    assert "ip saddr 10.20.30.0/24 tcp dport 443 counter accept" in rules
    assert 'ip daddr 10.20.30.142 tcp dport 443 counter drop' in rules


def test_lan_relay_is_unprivileged_and_guest_socket_handoff_is_intentional():
    relay = LAN_RELAY_UNIT.read_text(encoding="utf-8")
    guest = GUEST_RELAY_UNIT.read_text(encoding="utf-8")

    assert "User=postiz-relay" in relay
    assert "Group=postiz-relay" in relay
    assert "AmbientCapabilities=CAP_NET_BIND_SERVICE" in relay
    assert "CapabilityBoundingSet=CAP_NET_BIND_SERVICE" in relay
    assert "max-children=32" in relay
    assert "-T 300" in relay
    assert "User=postiz-relay" in guest
    assert "Group=postiz-relay" in guest
    assert "AmbientCapabilities=CAP_NET_BIND_SERVICE" in guest
    assert "CapabilityBoundingSet=CAP_NET_BIND_SERVICE" in guest
    assert "max-children=32" in guest
    assert "-T 300" in guest
    assert "news-ru-vm113-https-loopback.socket" in guest


def test_firewall_guard_stops_listener_if_the_expected_acl_disappears():
    firewall = FIREWALL_UNIT.read_text(encoding="utf-8")
    guard = FIREWALL_GUARD_UNIT.read_text(encoding="utf-8")
    timer = FIREWALL_GUARD_TIMER.read_text(encoding="utf-8")
    fail_closed = FIREWALL_FAIL_CLOSED_UNIT.read_text(encoding="utf-8")
    relay = LAN_RELAY_UNIT.read_text(encoding="utf-8")

    assert "ExecStop=-/usr/sbin/nft delete table inet postiz_lan_access" in firewall
    assert "Requires=postiz-lan-access-firewall.service" in relay
    assert "Requires=postiz-lan-access-guard.timer" in relay
    assert "BindsTo=postiz-lan-access-guard.timer" in relay
    assert "After=postiz-lan-access-firewall.service" in relay
    assert "PartOf=postiz-lan-access-firewall.service" in relay
    assert "ExecStartPre=/usr/bin/python3 /usr/local/libexec/postiz-lan-access-guard.py" in relay
    assert "OnFailure=postiz-lan-access-fail-closed.service" in guard
    assert "ExecStart=/usr/bin/python3 /usr/local/libexec/postiz-lan-access-guard.py" in guard
    assert "systemctl" not in guard
    assert "Conflicts=postiz-lan-access.service" in fail_closed
    assert "Before=postiz-lan-access.service" in fail_closed
    assert "Type=oneshot" in fail_closed
    assert "RemainAfterExit" not in fail_closed
    assert "/usr/bin/python3 /usr/local/libexec/postiz-lan-access-guard.py" in guard
    assert "OnUnitActiveSec=5s" in timer


def test_firewall_guard_accepts_only_the_exact_ordered_ruleset():
    document = _nft_ruleset()
    assert _GUARD.validate_ruleset(document)


def test_firewall_guard_ignores_only_dynamic_handles_and_counters():
    document = _nft_ruleset()
    document["nftables"][1]["table"]["handle"] = 901
    document["nftables"][2]["chain"]["handle"] = 902
    for index, handle in ((3, 903), (4, 904)):
        rule = document["nftables"][index]["rule"]
        rule["handle"] = handle
        counter = next(expr["counter"] for expr in rule["expr"] if "counter" in expr)
        counter.update(packets=100 + index, bytes=20_000 + index)
    assert _GUARD.validate_ruleset(document)


@pytest.mark.parametrize(
    ("rule_index", "action"),
    ((3, {"drop": None}), (4, {"accept": None})),
)
def test_firewall_guard_rejects_changed_verdicts(rule_index, action):
    document = _nft_ruleset()
    document["nftables"][rule_index]["rule"]["expr"][-1] = action
    assert not _GUARD.validate_ruleset(document)


@pytest.mark.parametrize("insert_at", (3, 5))
def test_firewall_guard_rejects_extra_permissive_rule_before_or_after_acl(insert_at):
    document = _nft_ruleset()
    extra = _nft_rule("unexpected", [{"accept": None}], 99)
    document["nftables"].insert(insert_at, extra)
    assert not _GUARD.validate_ruleset(document)


@pytest.mark.parametrize(
    ("expression_index", "right"),
    (
        (0, "vmbr1"),
        (1, "10.20.30.143"),
        (2, {"prefix": {"addr": "10.20.30.0", "len": 25}}),
        (3, 8443),
    ),
)
def test_firewall_guard_rejects_changed_allow_predicates(expression_index, right):
    document = _nft_ruleset()
    expression = document["nftables"][3]["rule"]["expr"][expression_index]["match"]
    expression["right"] = right
    assert not _GUARD.validate_ruleset(document)


@pytest.mark.parametrize(
    ("expression_index", "right"),
    ((0, "10.20.30.143"), (1, 8443)),
)
def test_firewall_guard_rejects_changed_deny_predicates(expression_index, right):
    document = _nft_ruleset()
    expression = document["nftables"][4]["rule"]["expr"][expression_index]["match"]
    expression["right"] = right
    assert not _GUARD.validate_ruleset(document)


def test_firewall_guard_rejects_changed_chain_policy_hook_order_and_extra_chain():
    mutations = (
        lambda value: value["nftables"][2]["chain"].update(policy="drop"),
        lambda value: value["nftables"][2]["chain"].update(hook="forward"),
        lambda value: value["nftables"].__setitem__(slice(3, 5), reversed(value["nftables"][3:5])),
        lambda value: value["nftables"].insert(3, {"chain": value["nftables"][2]["chain"].copy()}),
    )
    for mutation in mutations:
        document = _nft_ruleset()
        mutation(document)
        assert not _GUARD.validate_ruleset(document)


@pytest.mark.parametrize(
    ("returncode", "stdout"),
    ((1, ""), (0, ""), (0, "not-json"), (0, "{}")),
)
def test_firewall_guard_fails_closed_on_nft_failure_or_malformed_json(
    monkeypatch, returncode, stdout
):
    monkeypatch.setattr(
        _GUARD.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(returncode=returncode, stdout=stdout),
    )
    assert not _GUARD.live_acl_is_valid()


def test_firewall_guard_fails_closed_on_nft_timeout(monkeypatch):
    def timeout(*args, **kwargs):
        raise _GUARD.subprocess.TimeoutExpired(args[0], kwargs["timeout"])

    monkeypatch.setattr(_GUARD.subprocess, "run", timeout)
    assert not _GUARD.live_acl_is_valid()


def test_distributable_lan_certificate_is_the_exact_leaf_pin():
    # This file is a public end-entity certificate, not the broad local CA.
    import hashlib

    assert hashlib.sha256(LAN_LEAF_CERT.read_bytes()).hexdigest().upper() == (
        "F96988E994C6648A338C42DED2A2D036AF710B44624E2EB1FAA8BCCDAB106B50"
    )
