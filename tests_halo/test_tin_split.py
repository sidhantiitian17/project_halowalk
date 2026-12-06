from halo import policy, enforcer


def test_upload_heavy_call_goes_video():
    lim = policy.Limits()
    assert policy.split_voice([("call", 3.0, False)], 10.0, lim) == {"call"}


def test_small_audio_flow_stays_voice():
    lim = policy.Limits()
    assert policy.split_voice([("audio", 0.1, False)], 10.0, lim) == set()


def test_two_flows_exceeding_share_larger_goes_video():
    lim = policy.Limits()
    flows = [("big", 1.5, False), ("small", 1.0, False)]
    assert policy.split_voice(flows, 10.0, lim) == {"big"}


def test_hysteresis_between_065_and_085():
    lim = policy.Limits()
    # UL voice share = 2.5 Mbit/s: 0.65 * 2.5 = 1.625, 0.85 * 2.5 = 2.125
    assert policy.split_voice([("call", 1.8, False)], 10.0, lim) == set()
    assert policy.split_voice([("call", 1.8, True)], 10.0, lim) == {"call"}
    assert policy.split_voice([("call", 1.5, True)], 10.0, lim) == set()


def test_zero_or_none_shaped_rate():
    lim = policy.Limits()
    assert policy.split_voice([("f", 100.0, False)], 0.0, lim) == set()
    assert policy.split_voice([("f", 100.0, False)], None, lim) == set()
    assert policy.split_voice([("f", 100.0, False)], -1.0, lim) == set()


def test_downlink_not_in_signature_small_uplink_stays_voice():
    lim = policy.Limits()
    assert policy.split_voice([("audio", 0.1, False)], 1.0, lim) == set()


def test_lease_rules_contain_video_mark_guard():
    lease_lines = [line for line in enforcer.NFT_TABLE.splitlines() if "meter lease_" in line]
    assert len(lease_lines) == 3
    for line in lease_lines:
        assert "meta mark != 0x3" in line
        assert "meta l4proto udp" in line
        assert "ct original avgpkt >= %(avg)d ct reply avgpkt >= %(avg)d meter" in line


def test_decision_explicit_voice_counts_first_for_fit_and_cap():
    lim = policy.Limits()
    explicit = {"rate": (1.5, 4.0), "t_voice": 2.0}
    auto = {"rate": (1.0, 1.0), "t_voice": 1.0}
    flows = {"auto": (auto, 4, False, False), "explicit": (explicit, 4, True, True)}

    decisions = policy.decide_tins(flows, 10.0, 100.0, False, 3.0, lim)
    assert decisions["explicit"][0] == 4
    assert decisions["auto"][0] == 3

    # The newer explicit flow takes priority under the tighter downlink cap.
    auto["over_since"] = 3.0
    decisions = policy.decide_tins(flows, 10.0, 16.0, False, 6.0, lim)
    assert decisions["explicit"][0] == 4
    assert decisions["auto"][0] == 2

    explicit["over_since"] = 3.0
    decisions = policy.decide_tins(flows, 10.0, 12.0, False, 6.0, lim)
    assert decisions["explicit"][0] == 3
    assert decisions["auto"][0] == 2


def test_decision_preserves_uplink_hysteresis_through_drain():
    lim = policy.Limits()
    auto = {"rate": (1.8, 1.0), "t_voice": 1.0, "over_since": 2.0, "rt_video": True}
    flows = {"auto": (auto, 4, False, False), "stream": ({}, 3, False, False)}

    during = policy.decide_tins(flows, 10.0, 2.0, True, 7.0, lim)
    assert during["auto"] == (3, False, None, True)
    assert during["stream"][0] == 3
    assert auto["over_since"] == 2.0             # policy leaves input state alone

    after = policy.decide_tins(flows, 10.0, 10.0, False, 8.0, lim)
    assert after["auto"] == (3, False, None, True)


def test_decision_keeps_uplink_between_voice_and_video_shares_promoted():
    lim = policy.Limits()
    call = {"rate": (1.04, 1.5), "t_voice": 1.0, "over_since": 1.0}
    flows = {"call": (call, 4, False, False)}

    # Missing downlink telemetry leaves the uplink cap and Voice fit in force.
    assert policy.decide_tins(flows, 3.8, None, False, 5.0, lim)["call"] == (3, False, None, True)
