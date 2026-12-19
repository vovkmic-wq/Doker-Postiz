import pytest

import ntp_preflight as check


CHRONY_SOURCES = """MS Name/IP address         Stratum Poll Reach LastRx Last sample
===============================================================================
^* 10.20.30.143                   2   6   377    22   -23us[ -32us] +/- 10ms
^+ 192.0.2.1                      2   6   377    20   +10us[ +10us] +/- 20ms
"""
CHRONY_TRACKING = """Reference ID    : 0A141E8F (10.20.30.143)
Stratum         : 2
System time     : 0.000024000 seconds fast of NTP time
Leap status     : Normal
"""


@pytest.mark.parametrize(("limit_ms", "passes"), [(25, True), (15, False)])
def test_vm113_qga_requires_entire_offset_interval_inside_bound(monkeypatch, limit_ms, passes):
    wall = 1_800_000_000_000_000_000
    monkeypatch.setattr(check.time, "time_ns", iter([wall, wall + 20_000_000]).__next__)
    monkeypatch.setattr(check.time, "monotonic_ns", iter([0, 20_000_000]).__next__)
    monkeypatch.setattr(check, "check_local", lambda *_: {"passed": True})

    def fake_run(command, timeout):
        assert command[1:4] == ["guest", "exec", "113"]
        assert command[-2:] == ["/usr/bin/date", "+%s%N"]
        assert timeout == 10
        return f'{{"exited":1,"exitcode":0,"out-data":"{wall}"}}', None

    monkeypatch.setattr(check, "_run", fake_run)
    sample = check.check_vm113_clock(limit_ms)
    assert sample["offset_lower_ns"] == -20_000_000
    assert sample["offset_upper_ns"] == 0
    assert sample["passed"] is passes


def test_vm113_qga_skips_guest_when_pve_ntp_failed(monkeypatch):
    monkeypatch.setattr(check, "check_local", lambda *_: {"passed": False})

    def unexpected_guest_command(*_args, **_kwargs):
        pytest.fail("guest command must not run when the PVE source is untrusted")

    monkeypatch.setattr(check, "_run", unexpected_guest_command)
    assert check.check_vm113_clock(25)["reason"] == "qga_host_ntp_failed"


def test_chrony_accepts_selected_expected_source_and_normal_leap():
    result = check.check_chrony(CHRONY_SOURCES, CHRONY_TRACKING, "10.20.30.143")

    assert result["passed"] is True
    assert result["selected_source"] == "10.20.30.143"
    assert result["reason"] is None


def test_chrony_rejects_unsynchronized_or_wrong_source():
    wrong_source = CHRONY_SOURCES.replace("^* 10.20.30.143", "^+ 10.20.30.143")
    result = check.check_chrony(wrong_source, CHRONY_TRACKING, "10.20.30.143")
    assert result["reason"] == "ntp_source_not_selected"

    wrong_expected = check.check_chrony(CHRONY_SOURCES, CHRONY_TRACKING, "192.0.2.1")
    assert wrong_expected["reason"] == "ntp_expected_source_not_selected"

    leap_alarm = check.check_chrony(CHRONY_SOURCES, "Leap status     : Not synchronised\n")
    assert leap_alarm["reason"] == "ntp_clock_not_synchronized"


def test_chrony_observer_mode_accepts_any_selected_upstream():
    result = check.check_chrony(CHRONY_SOURCES, CHRONY_TRACKING, allow_any_source=True)

    assert result["passed"] is True
    assert result["expected_source"] is None
    assert result["allow_any_source"] is True


def test_chrony_without_explicit_source_policy_fails_closed():
    result = check.check_chrony(CHRONY_SOURCES, CHRONY_TRACKING)

    assert result["passed"] is False
    assert result["reason"] == "ntp_source_policy_missing"


def test_chrony_rejects_tracking_from_different_or_missing_peer():
    other_peer = CHRONY_TRACKING.replace("(10.20.30.143)", "(192.0.2.3)")
    mismatch = check.check_chrony(CHRONY_SOURCES, other_peer, "10.20.30.143")
    assert mismatch["reason"] == "ntp_tracking_source_mismatch"

    missing_peer = "Leap status: Normal\n"
    missing = check.check_chrony(CHRONY_SOURCES, missing_peer, "10.20.30.143")
    assert missing["reason"] == "ntp_tracking_source_mismatch"


def test_chrony_reference_parser_requires_numeric_address():
    assert (
        check._chrony_reference_source("Reference ID : 212.59.0.2 (212.59.0.2)\n") == "212.59.0.2"
    )
    assert check._chrony_reference_source("Reference ID : 212.59.0.2\n") == "212.59.0.2"
    assert check._chrony_reference_source("Reference ID : 212.59.0.2 (ns2.telecom.lt)\n") is None


def test_timesyncd_requires_sync_and_exact_server():
    details = "ServerName=10.20.30.143\nServerAddress=10.20.30.143\n"
    passed = check.check_timesyncd("yes\n", details)
    assert passed["passed"] is True

    unsynced = check.check_timesyncd("no\n", details)
    assert unsynced["reason"] == "ntp_clock_not_synchronized"

    wrong_host = check.check_timesyncd("yes\n", details.replace("10.20.30.143", "192.0.2.3"))
    assert wrong_host["reason"] == "ntp_expected_source_not_selected"

    wrong_resolved_address = check.check_timesyncd(
        "yes\n", "ServerName=10.20.30.143\nServerAddress=192.0.2.3\n"
    )
    assert wrong_resolved_address["reason"] == "ntp_expected_source_not_selected"

    unresolved = check.check_timesyncd("yes\n", "ServerName=10.20.30.143\n")
    assert unresolved["reason"] == "ntp_expected_source_not_selected"


def test_source_argument_rejects_non_ipv4():
    try:
        check.check_local("chrony", "unrecognized-target")
    except ValueError as exc:
        assert str(exc) == "NTP_TARGET_INVALID"
    else:
        raise AssertionError("invalid target must fail closed")


def test_target_policy_pins_pve_and_networked_hosts_to_lan_ntp():
    assert check.TARGET_POLICIES["pve-host"] == {
        "mode": "chrony",
        "expected_source": "10.20.30.143",
    }
    assert check.TARGET_POLICIES["networked-host"] == {
        "mode": None,
        "expected_source": "10.20.30.143",
    }
    assert check.TARGET_POLICIES["omv-observer"] == {
        "mode": "chrony",
        "expected_source": None,
    }
    try:
        check.check_local("timesyncd", "pve-host")
    except ValueError as exc:
        assert str(exc) == "NTP_MODE_NOT_ALLOWED_FOR_TARGET"
    else:
        raise AssertionError("PVE target must require chrony")


def test_local_probe_uses_fixed_system_binary_paths(monkeypatch):
    commands = []

    def fake_run(command, timeout=5):
        commands.append(command)
        if command[0] == check.CHRONYC_PATH:
            return (CHRONY_SOURCES if command[-1] == "sources" else CHRONY_TRACKING), None
        return (
            "yes\n"
            if "--value" in command
            else "ServerName=10.20.30.143\nServerAddress=10.20.30.143\n"
        ), None

    monkeypatch.setattr(check, "_run", fake_run)
    assert check.check_local("chrony", "pve-host")["passed"] is True
    assert check.check_local("chrony", "omv-observer")["passed"] is True
    assert check.check_local("timesyncd", "networked-host")["passed"] is True
    assert [command[0] for command in commands] == [
        check.CHRONYC_PATH,
        check.CHRONYC_PATH,
        check.CHRONYC_PATH,
        check.CHRONYC_PATH,
        check.TIMEDATECTL_PATH,
        check.TIMEDATECTL_PATH,
    ]
    assert [command[1:3] for command in commands[:4]] == [
        ["-n", "sources"],
        ["-n", "tracking"],
        ["-n", "sources"],
        ["-n", "tracking"],
    ]
    assert all(command[0].startswith("/") for command in commands)
