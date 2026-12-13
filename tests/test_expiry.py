from datetime import datetime, timedelta, timezone

from helpers import make

from pipeline.store import iso, is_expired, merge

NOW = datetime(2026, 12, 13, 6, 30, tzinfo=timezone.utc)  # 12:00 IST


def test_past_deadline_dropped():
    item = make("https://x.com/a", deadline="2026-12-12", last_seen=iso(NOW))
    assert is_expired(item, NOW)


def test_deadline_today_kept():
    item = make("https://x.com/a", deadline="2026-12-13", last_seen=iso(NOW))
    assert not is_expired(item, NOW)


def test_future_deadline_kept():
    item = make("https://x.com/a", deadline="2027-03-01", last_seen=iso(NOW))
    assert not is_expired(item, NOW)


def test_ist_date_boundary():
    # 23:00 IST on Dec 13 is 17:30 UTC; a Dec-13 deadline is still open.
    late = datetime(2026, 12, 13, 17, 30, tzinfo=timezone.utc)
    assert not is_expired(make("https://x.com/a", deadline="2026-12-13", last_seen=iso(late)), late)
    # 00:30 IST on Dec 14 is still Dec 13 in UTC, but the deadline has passed in India.
    after_midnight_ist = datetime(2026, 12, 13, 19, 0, tzinfo=timezone.utc)
    assert is_expired(
        make("https://x.com/a", deadline="2026-12-13", last_seen=iso(after_midnight_ist)),
        after_midnight_ist,
    )


def test_no_deadline_dropped_after_21_days_unseen():
    fresh = make("https://x.com/a", last_seen=iso(NOW - timedelta(days=20)))
    stale = make("https://x.com/b", last_seen=iso(NOW - timedelta(days=22)))
    assert not is_expired(fresh, NOW)
    assert is_expired(stale, NOW)


def test_future_deadline_but_unseen_45_days_dropped():
    item = make("https://x.com/a", deadline="2027-06-01", last_seen=iso(NOW - timedelta(days=46)))
    assert is_expired(item, NOW)


def test_garbage_deadline_treated_as_none():
    item = make("https://x.com/a", deadline="soon", last_seen=iso(NOW))
    assert not is_expired(item, NOW)


def test_merge_drops_expired_and_counts_them():
    prev = [
        make("https://x.com/old", deadline="2026-11-30", first_seen=iso(NOW - timedelta(days=30)),
             last_seen=iso(NOW - timedelta(days=1))),
        make("https://x.com/keep", deadline="2027-02-01", first_seen=iso(NOW - timedelta(days=3)),
             last_seen=iso(NOW - timedelta(days=1))),
    ]
    items, stats = merge(prev, [], [], NOW)
    assert [i.link for i in items] == ["https://x.com/keep"]
    assert stats["expired"] == 1


def test_seen_again_rescues_item_from_unseen_expiry():
    prev = [make("https://x.com/a", first_seen=iso(NOW - timedelta(days=30)),
                 last_seen=iso(NOW - timedelta(days=22)))]
    items, _ = merge(prev, [], [prev[0].id], NOW)
    assert len(items) == 1 and items[0].last_seen == iso(NOW)
