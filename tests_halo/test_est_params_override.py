import pytest
from halo.controller import est_params
from halo.estimator import EstParams


def test_empty_spec_gives_defaults_with_fixed_bounds():
    p = est_params("", r_min=2.0, r_max=47.5)
    assert p.r_max == 47.5 and p.drain_factor == EstParams.drain_factor


def test_overrides_are_applied_and_typed():
    p = est_params("drain_factor=0.85, min_drain=0.5,vote_n=8", r_min=2.0, r_max=47.5)
    assert (p.drain_factor, p.min_drain, p.vote_n) == (0.85, 0.5, 8) and isinstance(p.vote_n, int)


@pytest.mark.parametrize("spec", ["nosuch=1", "r_max=10", "margin=abc"])
def test_bad_overrides_are_rejected(spec):
    with pytest.raises(ValueError):
        est_params(spec, r_min=2.0, r_max=47.5)
