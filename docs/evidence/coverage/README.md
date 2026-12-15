# G2: per-module unit-test coverage (POST-HOC, 2026-12-07)

Requirement CS3-CH-03 (independently testable modules). Internal criterion (Team-defined; the brief sets no coverage threshold): every product module in `halo/` except the test traffic generator `gen.py` ≥ 85 % line coverage, and each dedicated test file passes on its own; no product code changed. Evidence class: unit (host).

New tests `tests_halo/test_cov_{nflog,autointent,watchdog,controller}.py` were written by a Claude Sonnet agent (tests only; the diff touches only those 4 files). The supervisor re-ran the coverage and the standalone runs and spot-checked assertions (316 asserts in 113 tests, no trivial asserts). Not covered: the controller's live UDP prober thread and the real nft/tc kernel paths, which need root and are exercised by the KVM scenarios.

Command: `coverage run --source=halo -m pytest tests_halo -q` (coverage 7.6.10). Result: `1028 passed, 1 skipped, 1 xfailed`.

```
Name                        Stmts   Miss  Cover
-----------------------------------------------
halo/gen.py                   465    293    37%
halo/enforcer.py              692     87    87%
halo/owner.py                  83     10    88%
halo/api.py                   729     71    90%
halo/capture.py                37      3    92%
halo/controller.py           1338     81    94%
halo/intent_log.py            135      7    95%
halo/dashboard_metrics.py     257     12    95%
halo/estimator.py             310     10    97%
halo/sentinel.py               98      2    98%
halo/verifier.py               73      1    99%
halo/probe_metrics.py          74      1    99%
halo/autointent.py            223      2    99%
halo/policy.py                158      1    99%
halo/__init__.py                0      0   100%
halo/classifier.py            166      0   100%
halo/nflog.py                  60      0   100%
halo/probe_gov.py              49      0   100%
halo/watchdog.py               67      0   100%
-----------------------------------------------
TOTAL                        5014    581    88%
```

Standalone runs: test_cov_nflog 8 passed; test_cov_autointent 46 passed; test_cov_watchdog 16 passed; test_cov_controller 73 passed. **Result: PASS.**
