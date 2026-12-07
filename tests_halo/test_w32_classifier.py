"""Post-hoc deterministic transfer-shape rules and observation wiring."""
from types import SimpleNamespace

import pytest

from halo import classifier, controller, policy


def windows(rates, *, downstream=True, dt=2.0):
    result = []
    for rate in rates:
        payload = int(rate * 1e6 * dt / 8)
        ack = payload // 25
        sizes = (ack, payload, ack // 55, payload // 1400)
        result.append((dt, *(sizes if downstream else (sizes[1], sizes[0], sizes[3], sizes[2]))))
    return result


def packets(direction, gap=0.015, size=1400, request_bytes=63):
    return [(0, request_bytes, None)] + [(0.05 + i * gap, direction * size, None) for i in range(4)]


@pytest.mark.parametrize("rates,downstream,expected,tin", [
    ([3, 0, 4, 0, 0], True, "streaming", "Video"),
    ([3, 3.5, 4], True, "bulk", "Best Effort"),
    ([4, 4.5, 4], False, "bulk", "Best Effort"),
    ([3, 0, 4], False, "other", "Best Effort"),
    ([0, 0, 4], True, "other", "Best Effort"),
    ([0.4, 0.5, 0.6], True, "other", "Best Effort"),
])
def test_transfer_shapes_never_emit_voice(rates, downstream, expected, tin):
    sampled = packets(-1 if downstream else 1)
    observed = windows(rates, downstream=downstream)
    result = classifier.transfer_shape("tcp", sampled, observed)
    assert result[0] == expected
    assert result[2] == (expected == "other")
    assert policy.TIN_NAME[policy.tin_for(*result)] == tin
    assert classifier.transfer_shape("udp", sampled, observed) == ("other", 0.5, True)


def test_transfer_abstains_for_small_packets_slow_arrivals_or_balanced_bytes():
    transfer = windows([3, 0, 4])
    assert classifier.transfer_shape("tcp", packets(-1, size=150), transfer)[2]
    assert classifier.transfer_shape("tcp", packets(-1, gap=0.3), transfer)[2]
    balanced = [(dt, db, db, dp, dp) for dt, _, db, _, dp in transfer]
    assert classifier.transfer_shape("tcp", packets(-1), balanced)[2]
    assert classifier.transfer_shape("tcp", packets(-1), windows([4, 4, 4], dt=1.0))[2]
    assert classifier.transfer_shape("tcp", packets(-1), transfer + [(2, -1, 0, 0, 0)])[2]


def test_transfer_ignores_request_size_and_ages_out_of_rolling_history():
    ctl = controller.Ctl.__new__(controller.Ctl)
    ctl.a = SimpleNamespace(classifier="heur")
    f = {"proto": "tcp", "bins": []}
    for i, window in enumerate(windows([3, 0, 4])):
        ctl.record_window(f, window, i)
    for request_size in (60, 63, 83, 150):
        assert classifier.transfer_shape("tcp", packets(-1, request_bytes=request_size),
                                         f["transfer_windows"])[0] == "streaming"
    for i, window in enumerate(windows([0] * classifier.TRANSFER_WINDOWS)):
        ctl.record_window(f, window, i + 3)
    assert len(f["bins"]) == 8  # historical first-bin collection is preserved
    assert len(f["transfer_windows"]) == classifier.TRANSFER_WINDOWS
    assert classifier.transfer_shape("tcp", packets(-1), f["transfer_windows"])[2]


def test_replay_checksum_tracks_link_metadata():
    from experiments.w32.eval_classifier import replay_hash

    corpus = "a" * 64
    links = {"r01": [20, 4], "r02": [50, 10]}
    checksum = replay_hash(corpus, links)
    assert checksum == replay_hash(corpus, dict(reversed(list(links.items()))))
    assert checksum != replay_hash(corpus, {**links, "r01": [20, 5]})
    assert checksum != replay_hash("b" * 64, links)
