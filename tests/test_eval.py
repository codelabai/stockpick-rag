"""Day039~041: 골든셋 전체 통과, 정보 유출 0건"""
from eval.run_eval import run


def test_golden_and_leakage():
    s = run(write=False)["summary"]
    assert s["passed"] == s["golden_size"] == 30
    assert s["leak_count"] == 0 and s["pii_in_index"] == 0
    assert s["refusal_accuracy"] == 1.0 and s["quality_gate"]["all_pass"]
