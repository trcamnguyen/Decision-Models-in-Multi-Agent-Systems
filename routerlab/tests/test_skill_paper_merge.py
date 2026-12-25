import pytest
from skill_paper_merge import replace_pair,restore
from skill_paper_etp import OLD,OUT

@pytest.mark.parametrize("key",["left","right","new"])
def test_reuse_id(key):
    values=dict(left=2,right=4,third=10)
    replace_pair(values,"left","right",key,3)
    assert values=={key:3,"third":10}

def test_no_overwrite():
    values=dict(left=2,right=4,third=10)
    with pytest.raises(ValueError):
        replace_pair(values,"left","right","third",3)
    assert values==dict(left=2,right=4,third=10)

@pytest.mark.parametrize("root,size",[(OLD,30),(OUT,31)])
def test_recorded_learning(root,size):
    if not (root/"learn/locked.json").exists():
        pytest.skip("Local learning ledger absent")
    book,audit=restore(root/"learn")
    assert len(book.skills)==size and audit["verified_cells"]==2*(size-1)
    assert len(audit["collisions"])==1
    key=audit["collisions"][0]["key"]
    assert key in book.mode_skill_index["act"]
    assert all(key in p.skill_competence for p in book.get_agents_for_mode("act"))
