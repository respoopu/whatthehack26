from coach import Coach
from settings import DEFAULTS
from vision import TrialResult


def res(i, outcome, guide=False, errors=()):
    return TrialResult(i, outcome, "x", 1, errors=list(errors), guide_deployed=guide)


def feed(c, outcomes):
    acts = []
    for i, o in enumerate(outcomes, 1):
        r = res(i, o, c.guide, ["multiple_drops"] if o == "multi" else [])
        if o == "multi":
            r.outcome = "hit"
        a, _ = c.on_result(r)
        c.record(r)
        acts.append(a)
    return acts


def test_guide_deploys_after_two_misses_and_retracts_after_two_hits():
    c = Coach(DEFAULTS)
    acts = feed(c, ["miss", "near", "hit", "hit", "hit"])
    assert acts == [[], ["guide_in"], [], ["guide_out"], []]
    s = c.summary()
    assert s["guide_events"] == [(2, "in"), (4, "out")]
    assert s["hit_rate_with_guide"] == 1.0  # trials 3 and 4 were with the guide


def test_recommends_positioning_aid_when_guide_never_retracts():
    c = Coach(DEFAULTS)
    feed(c, ["miss", "miss", "miss", "near", "miss", "hit", "miss"])
    s = c.summary()
    assert s["guide_in_at_end"]
    assert any("positioning aid" in r for r in s["recommendations"])


def test_recommends_squeeze_aid_for_repeated_multiple_drops():
    c = Coach(DEFAULTS)
    feed(c, ["multi", "hit", "multi", "hit"])
    assert any("squeeze aid" in r for r in c.summary()["recommendations"])
