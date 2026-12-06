import importlib.util, pathlib
spec = importlib.util.spec_from_file_location("sample_modem", pathlib.Path(__file__).parents[1] / "rig" / "sample_modem.py")
sm = importlib.util.module_from_spec(spec); spec.loader.exec_module(sm)

TEXT = """class htb 1:1 root leaf 10: prio 0 rate 20Mbit ceil 20Mbit burst 15000b cburst 15000b
 Sent 123456 bytes 789 pkt (dropped 3, overlimits 12 requeues 0)
 backlog 3000b 2p requeues 0
 lended: 789 borrowed: 0 giants: 0
"""


def test_text_fallback_parses_htb_class_counters():
    rows = sm.parse_text(TEXT)
    assert rows == [{"kind": "htb", "handle": "1:1", "bytes": 123456, "packets": 789, "drops": 3,
                     "overlimits": 12, "requeues": 0, "backlog": 3000, "qlen": 2}]


def test_qdisc_text_carries_dev():
    rows = sm.parse_text("qdisc bfifo 10: dev m-gw parent 1:1 limit 1500000b\n Sent 10 bytes 1 pkt (dropped 0, overlimits 0 requeues 0)\n backlog 0b 0p requeues 0\n")
    assert rows[0]["dev"] == "m-gw" and rows[0]["handle"] == "10:" and rows[0]["bytes"] == 10
