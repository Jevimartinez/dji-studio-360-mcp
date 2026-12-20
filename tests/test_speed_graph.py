import pytest

from dji360 import speed_graph as graph


P = [{"t": t, "rate": 1.0} for t in (0, 1.5, 3, 4.5, 6)]


def test_native_speed_coordinates_and_rounded_result():
    assert graph.point((1999, 414), 1, 6, 2.7, 4) == (2114, 396)
    assert graph.point((1999, 414), 1, 6, 1.5, .5) == (2063, 444)
    assert graph.validate("move", P, 1, None, .5, 1) == 1.5
    after = P.copy()
    after[2] = {"t": 2.695312, "rate": 4.0}
    assert graph.confirmed("move", P, after, 2, 2.7, 4, 1)
    assert not graph.confirmed("move", P, after, 2, 2.7, 3, 1)
    assert not graph.confirmed("move", P, after, 2, 2.5, 4, 1)
    after[1] = {"t": 1.5, "rate": .5}
    assert not graph.confirmed("move", P, after, 2, 2.7, 4, 1)


def test_changes_only_the_selected_speed_point():
    short = P[:2]+P[3:]
    assert graph.confirmed("remove", P, short, 2, None, None, 1)
    assert not graph.confirmed("remove", P, short, 1, None, None, 1)
    assert graph.confirmed("add", short, P, None, 3, None, 1)
    assert not graph.confirmed("add", short, P, None, 2.7, None, 1)
    assert graph.confirmed("reset", short, P, None, None, None, 1)


@pytest.mark.parametrize("cmd,index,seconds,rate", [
    ("move", 0, .7, .5), ("move", 2, 1.5, .5), ("move", 1, None, 10.1),
    ("move", -1, None, .8), ("move", 5, None, 1), ("move", 2, None, None),
    ("add", None, 3.01, None), ("add", None, 6, None), ("add", 1, 2, None),
    ("remove", 4, None, None), ("remove", 0, None, None), ("remove", 2, None, 1),
    ("reset", None, 1, None), ("status", 2, None, None)])
def test_bad_speed_point_inputs(cmd, index, seconds, rate):
    with pytest.raises(ValueError):
        graph.validate(cmd, P, index, seconds, rate, 1)
