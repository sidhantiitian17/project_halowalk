"""Capacity evidence and delivery feedback during a severe download drain."""

import pytest

from halo.estimator import DirEstimator, EstParams


def test_drain_tail_is_not_capacity_evidence():
    # S2X/C3/r511 EWMA and delay values, starting at its first cut.
    est = DirEstimator(EstParams(), rate=7.144, state="DRAIN", c_est=23.814,
                       collapse_drain=True, t_last_action=0.333, t_clear=0.333,
                       sample_until=0.833, samples=[(0.333, 23.814)])
    for reflector in range(4):
        est.on_probe(reflector, 10.0, 0.0)
    for t, achieved, delay in [(0.434, 21.500, 102.73), (0.534, 18.269, 15.18)]:
        for reflector in range(4):
            est.on_probe(reflector, 10.0 + delay, t)
        assert est.bloat(t)
        est.tick(t, achieved)

    assert est.c_est == pytest.approx(21.500)
    for i in range(6, 20):
        t = i / 10.0
        for reflector in range(4):
            est.on_probe(reflector, 10.0, t)
        est.tick(t, est.rate)
    assert est.state == "STEADY"
    assert 17.1 <= est.rate <= 20.9


def test_reopen_observes_delivery_and_a_fresh_probe_between_increases():
    est = DirEstimator(EstParams(), rate=3.0, state="DRAIN", c_est=10.0,
                       collapse_drain=True, t_last_action=0.8)
    for reflector in range(4):
        est.on_probe(reflector, 10.0, 0.0)
    for reflector in range(4):
        est.on_probe(reflector, 110.0, 0.85)

    est.on_probe(0, 10.0, 0.95)
    assert est.tick(0.95, 3.0) == (None, "")
    est.on_probe(1, 10.0, 1.0)
    assert est.bloat(1.0)
    assert est.tick(1.0, 3.0) == (6.325, "drain_reopen")

    for t, reflector in [(1.05, 2), (1.1, 3), (1.2, 0)]:
        est.on_probe(reflector, 10.0, t)
        assert est.tick(t, 3.0) == (None, "")
    est.on_probe(1, 40.0, 1.3)
    assert not est.bloat(1.3)
    assert est.tick(1.3, 6.0) == (None, "")
    est.on_probe(2, 10.0, 1.4)
    assert est.tick(1.4, 3.0)[0] > 6.325  # bounded fallback with fresh delay evidence
