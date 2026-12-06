"""M4 capacity-step and sender-response regressions using the fluid bottleneck."""
from collections import deque
from statistics import quantiles

import pytest

from halo.estimator import DirEstimator, EstParams
from halo.policy import Limits, shield_rate, voice_floor
from halo.probe_gov import ewma_alpha
from linksim import Link, run


PROFILES = [(50, 10), (100, 20), (80, 16), (30, 6)]
RATE_ACTIONS = {"slow_up", "bloat_fast_down", "drain_refine", "drain_reopen", "settle_at_margin"}


def in_band(rate, capacity):
    target = 0.95 * capacity
    return abs(rate - target) <= 0.10 * target


@pytest.mark.parametrize("high, low", PROFILES)
def test_step_rate_recovery_and_stability(high, low):
    plan = 0.95 * high
    est, link = DirEstimator(EstParams(r_max=plan), plan), Link(high)
    before = run(est, link, 20.0)
    link.cap = low
    reduced = run(est, link, 24.0, t0=20.0)
    cut = next(t for t, _, _, reason, _, _ in reduced if reason == "bloat_fast_down")
    settled = next(t for t, _, rate, _, _, _ in reduced if in_band(rate, low))
    assert 20.0 <= cut < settled <= 21.5
    assert all(in_band(row[2], low) for row in reduced if settled <= row[0] <= settled + 1.0)

    link.cap = high
    after = run(est, link, 45.0, t0=44.0)
    recovered = next(t for t, _, rate, _, _, _ in after if rate >= 0.9 * plan)
    assert recovered - 44.0 <= 30.0
    # Same 20 s before the loss and final 15 s after recovery as the rig score.
    stable = before + [row for row in after if row[0] >= 74.0]
    changes = sum(row[3] in RATE_ACTIONS for row in stable)
    assert changes * 60.0 / 35.0 <= 6.0


def delayed_step(est, link, low, phase):
    """Sample at the receiver, smooth delivery, and let the sender react after a lag.

    Each positive rate step also produces a brief burst proportional to the step.
    This models the extra queue a sudden reopening can create; it does not model TCP
    windows, CAKE or packet loss.
    """
    arrivals, probes, actions = [], deque(), deque()
    ticks = []
    ach = offered = est.rate
    overshoot, until = 0.0, 0
    dt = 0.01
    step = 400
    alpha = ewma_alpha(0.1)
    limits = Limits(r_min_dl=est.p.r_min, r_max_dl=est.p.r_max)
    delivered = 0.0
    for i in range(800):
        if i == step:
            link.cap = low
        if actions and actions[0][0] <= i:
            _, new = actions.popleft()
            overshoot, until = 0.5 * max(0.0, new - offered), i + 20
            offered = new
        delivered += link.step(offered + (overshoot if i < until else 0.0), dt)
        delay = link.owd()
        arrival = i + delay / (dt * 1000)
        arrivals.append((arrival, delay))
        if i % 5 == 0:
            probes.append((arrival, (i // 5) % 4, delay))
        while probes and probes[0][0] <= i:
            _, reflector, owd = probes.popleft()
            est.on_probe(reflector, owd, i * dt)
        if i % 10 == phase:
            ach += alpha * (delivered / (phase + 1 if i == phase else 10) - ach)
            delivered = 0.0
            old = est.rate
            rate, reason = est.tick(i * dt, ach)
            if rate is not None:
                draining = reason in ("bloat_fast_down", "drain_refine")
                reopening = reason in ("drain_reopen", "settle_at_margin")
                floor = limits.r_min_dl
                if draining:
                    floor = voice_floor(floor, 1.5, est.c_est, limits, limits.video_share)
                result = shield_rate(rate, old, floor, limits.r_max_dl, limits,
                                     emergency=draining or reopening, restore_to=rate if reopening else None)
                est.rate = result.value
                if est.rate != old:
                    actions.append((i + 15, est.rate))
            if i >= step:
                ticks.append((i - step, est.rate, reason, link.owd(), ach))
    return ticks, [(t - step, delay) for t, delay in arrivals]


def adaptation(ticks, arrivals, baseline):
    good = 0
    for t, rate_ok in ticks:
        window = [delay for arrival, delay in arrivals if t - 100 < arrival <= t]
        delay_ok = quantiles(window, n=20, method="inclusive")[-1] <= baseline + 15.0
        good = good + 1 if rate_ok and delay_ok else 0
        if good == 10:
            return (t - 90) / 100.0
    return float("inf")


@pytest.mark.parametrize("high, low", PROFILES)
@pytest.mark.parametrize("phase", [0, 4, 8])
def test_step_with_delayed_probes_and_sender_rebound(high, low, phase):
    plan = 0.95 * high
    est = DirEstimator(EstParams(r_max=plan), plan)
    link = Link(high, qmax_ms=120.0)
    ticks, arrivals = delayed_step(est, link, low, phase)
    assert [row[2] for row in ticks if row[2] in RATE_ACTIONS - {"drain_refine"}][:3] == [
        "bloat_fast_down", "drain_reopen", "settle_at_margin",
    ]
    rate_in_band = [(t, in_band(rate, low)) for t, rate, *_ in ticks]
    assert next(t for t, ok in rate_in_band if ok) <= 150
    assert adaptation(rate_in_band, arrivals, link.base) <= 2.0


class TrafficLink(Link):
    load = 1.0

    def step(self, rate, dt, demand=True):
        return super().step(rate * self.load, dt, demand)


@pytest.mark.parametrize("traffic", ["jitter", "spike", "sender_pause", "one_reflector", "cross_traffic"])
def test_no_fast_down_under_noise(traffic):
    est, link = DirEstimator(EstParams(r_max=47.5), 47.5), TrafficLink(50.0)
    run(est, link, 4.0)
    link.jitter_ms = 6.0

    def disturb(t, link):
        link.load = 1.0
        link.extra_ms = 60.0 if (traffic == "spike" and 4.0 <= t < 4.15) else 0.0
        if traffic == "sender_pause" and 4.0 <= t < 4.4:
            link.load = 0.4
            link.extra_ms = 60.0 if 4.1 <= t < 4.2 else 0.0
        if traffic == "one_reflector":
            link.load = 0.4
            link.extra_ms = 120.0 if round((t - 4.0) / 0.05) % 4 == 0 else 0.0
        if traffic == "cross_traffic":
            link.load = 0.05
            link.extra_ms = 100.0

    out = run(est, link, 7.0, t0=4.0, hook=disturb)
    assert all(row[2] == 47.5 and row[3] not in RATE_ACTIONS for row in out)
    assert est.episodes == 0
