from datetime import datetime, timedelta, timezone

from helpers import make

from pipeline.store import iso, load_listings, merge, write_listings

T0 = datetime(2026, 12, 13, 0, 30, tzinfo=timezone.utc)  # 06:00 IST run
T1 = T0 + timedelta(hours=6)
T2 = T1 + timedelta(hours=6)

A = "https://internshala.com/internship/detail/a-1"
B = "https://unstop.com/hackathons/b-2"


def test_first_run_everything_new():
    items, stats = merge([], [make(A), make(B)], [], T0)
    assert stats["new"] == 2
    assert all(i.is_new and i.first_seen == iso(T0) == i.last_seen for i in items)


def test_second_run_keeps_first_seen_and_clears_new():
    run1, _ = merge([], [make(A)], [], T0)
    # Same posting found again, via a tracking-param variant of the URL.
    again = make(A + "?utm_source=tg", title="VLSI Intern (updated)")
    run2, stats = merge(run1, [again], [], T1)
    assert len(run2) == 1
    item = run2[0]
    assert item.first_seen == iso(T0)
    assert item.last_seen == iso(T1)
    assert item.is_new is False
    assert item.title == "VLSI Intern (updated)"  # fields refreshed
    assert stats == {"new": 0, "updated": 1, "seen_again": 0, "expired": 0}


def test_new_flag_only_for_items_first_seen_this_run():
    run1, _ = merge([], [make(A)], [], T0)
    run2, stats = merge(run1, [make(B)], [], T1)
    flags = {i.link: i.is_new for i in run2}
    assert flags == {A: False, B: True}
    assert stats["new"] == 1


def test_cache_skipped_ids_bump_last_seen_without_reextraction():
    run1, _ = merge([], [make(A)], [], T0)
    run2, stats = merge(run1, [], [run1[0].id], T1)
    assert run2[0].last_seen == iso(T1)
    assert run2[0].first_seen == iso(T0)
    assert stats["seen_again"] == 1


def test_not_seen_this_run_is_kept_until_expiry():
    run1, _ = merge([], [make(A)], [], T0)
    run2, _ = merge(run1, [], [], T1)
    assert len(run2) == 1 and run2[0].last_seen == iso(T0)


def test_duplicate_within_same_run_collapses():
    items, stats = merge([], [make(A), make("http://www.internshala.com/internship/detail/a-1/")], [], T0)
    assert len(items) == 1
    assert stats["new"] == 1 and stats["updated"] == 1


def test_sorted_by_relevance_then_deadline():
    items, _ = merge(
        [],
        [
            make("https://x.com/1", relevance=60, deadline="2027-01-05"),
            make("https://x.com/2", relevance=90, deadline=None),
            make("https://x.com/3", relevance=90, deadline="2027-01-01"),
        ],
        [],
        T0,
    )
    assert [i.link[-1] for i in items] == ["3", "2", "1"]


def test_round_trip_through_json(tmp_path):
    items, _ = merge([], [make(A), make(B)], [], T0)
    path = tmp_path / "listings.json"
    write_listings(path, items, T0, "run-1")
    loaded = load_listings(path)
    assert [i.to_dict() for i in loaded] == [i.to_dict() for i in items]
    # Merging a loaded file again behaves the same as in-memory state.
    run2, stats = merge(loaded, [], [], T2)
    assert stats["new"] == 0 and not any(i.is_new for i in run2)


def test_ai_checked_listings_rank_above_keyword_matches():
    items, _ = merge([], [make("https://x.com/kw", relevance=55, checked_by="keyword"),
                          make("https://x.com/ai", relevance=45)], [], T0)
    assert [i.link for i in items] == ["https://x.com/ai", "https://x.com/kw"]
