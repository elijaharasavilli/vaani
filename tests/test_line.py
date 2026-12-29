import random

from vaani.line import LATE, ONTIME, Waiting, order, speed


def nums(waiting, *a, **k):
    return [w.number for w in order(waiting, *a, **k)]


def test_elijahs_example():
    # Token 5 is missing when 6 goes in. He comes: he is next, then 7. Token 3 comes later: they take turns.
    w = [Waiting(5, 5, 10, LATE), Waiting(7, 7, 1), Waiting(8, 8, 2), Waiting(3, 3, 11, LATE), Waiting(9, 9, 3)]
    assert nums(w, ONTIME) == [5, 7, 3, 8, 9]


def test_one_person_goes_in_before_the_late_one():
    # Elijah, 29 Dec 2026: 2 is inside, 1 comes. 3 goes in, then 1, then 4.
    line = [Waiting(1, 1, 10, LATE, owed=1), Waiting(3, 3, 1), Waiting(4, 4, 2), Waiting(5, 5, 3)]
    assert nums(line) == [3, 1, 4, 5]
    assert nums([Waiting(1, 1, 10, LATE, owed=2), *line[1:]]) == [3, 4, 1, 5]
    assert nums([Waiting(1, 1, 10, LATE, owed=2)]) == [1]                    # nobody else is here, so nobody waits
    assert nums([*line, Waiting(9, 9, 11, LATE, owed=1)]) == [3, 1, 4, 9, 5]


def test_after_a_late_person_somebody_on_time_goes():
    w = [Waiting(3, 3, 11, LATE), Waiting(7, 7, 1), Waiting(8, 8, 2)]
    assert nums(w, LATE) == [7, 3, 8]


def test_other_rules_and_urgent():
    w = [Waiting(5, 5, 10, LATE), Waiting(3, 3, 9, LATE), Waiting(7, 7, 1), Waiting(9, 9, 12, urgent=True)]
    assert nums(w, ONTIME, "next") == [9, 3, 5, 7]
    assert nums(w, ONTIME, "end") == [9, 7, 3, 5]
    assert nums(w, LATE) == [9, 7, 3, 5]


def test_fair_for_everyone_in_random_lines():
    rnd = random.Random(1)
    for _ in range(3000):
        n = rnd.randint(0, 14)
        w = [Waiting(i, rnd.randint(1, 60), rnd.random(), rnd.choice([LATE, ONTIME, ONTIME]), rnd.random() < .05) for i in range(n)]
        first = rnd.choice([LATE, ONTIME])
        out = order(w, first)
        assert sorted(x.id for x in out) == list(range(n))                   # nobody lost, nobody twice
        on = [x.number for x in out if x.lane == ONTIME and not x.urgent]
        assert on == sorted(on)                                              # on time people keep their order
        lane = [x.lane for x in out if not x.urgent]
        both = min(lane.count(LATE), lane.count(ONTIME))
        turns = lane[:2 * both]
        assert all(a != b for a, b in zip(turns, turns[1:], strict=False))   # they take turns while both are waiting


def test_speed_learns_slowly_and_ignores_strange_times():
    assert speed([], 6) == 6
    assert speed([10, 10], 6) == 6
    assert speed([10] * 8, 6) == 10
    assert 6 < speed([10] * 4, 6) < 10
    assert speed([10] * 8, 6, learn=False) == 6
    assert speed([500, 0.1, 6, 6, 6], 6) == 6
