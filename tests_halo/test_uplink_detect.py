"""Unit tests for uplink Wi-Fi interface detection and venue SSID parsing."""

from types import SimpleNamespace

import pytest

from hw import common, wifi_ap


def _make_sysfs(root, names, *, wireless=()):
    wireless_set = set(wireless)
    for name in names:
        iface = root / name
        iface.mkdir(parents=True)
        if name in wireless_set:
            (iface / "wireless").mkdir()
    return root


def test_detect_wifi_if_env_override(tmp_path):
    sysfs = _make_sysfs(tmp_path, ["eth0", "wlan0"], wireless=["wlan0"])
    called = []

    def routes():
        called.append(True)
        return ["wlan0"]

    assert common.detect_wifi_if({"HALO_WIFI_IF": "wlp3s0"}, sysfs, routes) == "wlp3s0"
    assert not called
    assert common.detect_wifi_if({"HALO_WIFI_IF": "   "}, sysfs, routes) == "wlan0"
    assert called == [True]


def test_detect_wifi_if_prefers_wireless_carrying_default_route(tmp_path):
    sysfs = _make_sysfs(tmp_path, ["lo", "eth0", "wlan0", "wlp2s0"], wireless=["wlan0", "wlp2s0"])
    assert common.detect_wifi_if({}, sysfs, lambda: ["eth0", "wlp2s0"]) == "wlp2s0"
    assert common.detect_wifi_if({}, sysfs, lambda: "wlp2s0") == "wlp2s0"


def test_detect_wifi_if_falls_back_to_first_wireless(tmp_path):
    sysfs = _make_sysfs(tmp_path, ["eth0", "wlp2s0", "wlan0"], wireless=["wlp2s0", "wlan0"])
    assert common.detect_wifi_if({}, sysfs, lambda: ["eth0"]) == "wlan0"
    assert common.detect_wifi_if({}, sysfs, lambda: []) == "wlan0"
    assert common.detect_wifi_if({}, sysfs, lambda: None) == "wlan0"

    def broken():
        raise RuntimeError("route lookup failed")

    assert common.detect_wifi_if({}, sysfs, broken) == "wlan0"


def test_detect_wifi_if_falls_back_to_wlo1_without_wireless_or_sysfs(tmp_path):
    sysfs = _make_sysfs(tmp_path, ["lo", "eth0"])
    assert common.detect_wifi_if({}, sysfs, lambda: ["eth0"]) == "wlo1"
    assert common.detect_wifi_if({}, tmp_path / "missing-sysfs", lambda: ["wlan0"]) == "wlo1"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "Connected to aa:bb:cc:dd:ee:ff (on wlo1)\n\tSSID: HomeWiFi\n\tfreq: 5805\n",
            "HomeWiFi",
        ),
        (
            "Connected to aa:bb:cc:dd:ee:ff (on wlp2s0)\n\tSSID: Cafe: Guest 5G\n\tfreq: 5180.0\n",
            "Cafe: Guest 5G",
        ),
        (
            "Connected to aa:bb:cc:dd:ee:ff (on wlo1)\n\tSSID:  Spaced SSID \n\tfreq: 2412\n",
            " Spaced SSID ",
        ),
        ("Not connected.\n", ""),
        ("Connected to aa:bb:cc:dd:ee:ff (on wlo1)\n\tfreq: 5805\n", ""),
        ("Connected to aa:bb:cc:dd:ee:ff (on wlo1)\n\tSSID: \n\tfreq: 5805\n", ""),
        ("", ""),
    ],
)
def test_parse_iw_link_ssid(text, expected):
    assert wifi_ap.parse_iw_link_ssid(text) == expected


def test_detect_venue_ssid_override_and_iw_link_fallback():
    seen = []

    def lookup(iface):
        seen.append(iface)
        return "Connected to aa:bb:cc:dd:ee:ff (on wlp2s0)\n\tSSID: My Home WiFi\n\tfreq: 5805\n"

    assert wifi_ap.detect_venue_ssid({"HALO_VENUE_SSID": "Override: Net"}, "wlp2s0", lookup) == "Override: Net"
    assert not seen

    assert wifi_ap.detect_venue_ssid({}, "wlp2s0", lookup) == "My Home WiFi"
    assert seen == ["wlp2s0"]

    assert wifi_ap.detect_venue_ssid({"HALO_VENUE_SSID": ""}, "wlp2s0", lambda _: "Not connected.\n") == ""
    assert wifi_ap.detect_venue_ssid({}, "", lookup) == ""

    def broken(_iface):
        raise OSError("iw unavailable")

    assert wifi_ap.detect_venue_ssid({}, "wlp2s0", broken) == ""


def test_probe_fails_closed_when_venue_empty(monkeypatch):
    monkeypatch.setattr(wifi_ap, "VENUE", "")
    run = SimpleNamespace(
        dry=False,
        call=lambda *args, **kwargs: "Connected to aa:bb:cc:dd:ee:ff\n\tSSID: RealVenue\n\tfreq: 5805.0\n",
    )
    with pytest.raises(RuntimeError, match="lost association"):
        wifi_ap.probe(run, wifi_ap.Uplink("192.0.2.1", 161, 5805))


def test_detect_uplink_kind_auto_and_overrides(tmp_path):
    sysfs = _make_sysfs(tmp_path, ["lo", "eth0", "virbr0", "wlo1"], wireless=["wlo1"])
    (sysfs / "eth0" / "device").mkdir()

    assert wifi_ap.detect_uplink_kind({}, sysfs, lambda: "eth0") == "ethernet"
    assert wifi_ap.detect_uplink_kind({}, sysfs, lambda: "wlo1") == "wifi"
    # Virtual non-wireless bridge (no /device) is not treated as physical Ethernet.
    assert wifi_ap.detect_uplink_kind({}, sysfs, lambda: "virbr0") == "wifi"
    assert wifi_ap.detect_uplink_kind({}, sysfs, lambda: "") == "wifi"

    assert wifi_ap.detect_uplink_kind({"HALO_UPLINK": "ethernet"}, sysfs, lambda: "wlo1") == "ethernet"
    assert wifi_ap.detect_uplink_kind({"HALO_UPLINK": "wifi"}, sysfs, lambda: "eth0") == "wifi"
    assert wifi_ap.detect_uplink_kind({"HALO_UPLINK": "auto"}, sysfs, lambda: "eth0", dry=True) == "wifi"

    with pytest.raises(ValueError, match="HALO_UPLINK"):
        wifi_ap.detect_uplink_kind({"HALO_UPLINK": "usb"}, sysfs, lambda: "eth0")


def test_ap_channel_from_env_defaults_and_validation():
    assert wifi_ap.ap_channel_from_env({}) == (6, 2437, "20", None, None)
    assert wifi_ap.ap_channel_from_env({"HALO_AP_CHANNEL": "1"}) == (1, 2412, "20", None, None)
    assert wifi_ap.ap_channel_from_env({"HALO_AP_CHANNEL": "13"}) == (13, 2472, "20", None, None)
    assert wifi_ap.ap_channel_from_env({"HALO_AP_CHANNEL": "36"}) == (36, 5180, "20", None, None)
    assert wifi_ap.ap_channel_from_env({"HALO_AP_CHANNEL": "48"}) == (48, 5240, "20", None, None)

    for bad in ("0", "14", "35", "52", "149", "abc", "-1"):
        with pytest.raises(ValueError, match="HALO_AP_CHANNEL"):
            wifi_ap.ap_channel_from_env({"HALO_AP_CHANNEL": bad})
