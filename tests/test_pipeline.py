"""End-to-end orchestrator tests with fake sources and the offline extractor."""
import json
from datetime import datetime, timedelta, timezone

import httpx

from pipeline.extract import ExtractResult, KeywordExtractor
from pipeline.http import PoliteFetcher
from pipeline.main import BrokenSource, FixtureSource, dry_run_sources, run
from pipeline.models import RawCandidate
from pipeline.normalize import stable_id

T0 = datetime(2026, 12, 13, 0, 30, tzinfo=timezone.utc)


def fetcher():
    return PoliteFetcher(client=httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(404))),
                         min_interval=0, sleep=lambda s: None)


class CountingExtractor(KeywordExtractor):
    def __init__(self):
        self.sent = []

    def extract(self, cands, today):
        self.sent.append([c.url for c in cands])
        return super().extract(cands, today)


def c(url, title="VLSI RTL intern", snippet="verilog"):
    return RawCandidate(url=url, title=title, snippet=snippet, source="tavily")


def test_dry_run_sources_end_to_end(tmp_path):
    log = run(tmp_path, dry_run_sources(), KeywordExtractor(), None, fetcher(), now=T0, dry_run=True)
    assert log.outcome == "degraded"  # the broken demo source failed, the run still finished
    broken = next(s for s in log.sources if s.name == "broken-demo")
    assert broken.status == "error" and "simulated" in broken.note

    data = json.loads((tmp_path / "listings.json").read_text())
    titles = {i["title"] for i in data["items"]}
    assert "[FIXTURE] Senior ASIC Manager" not in titles  # prefiltered
    assert "[FIXTURE] Marketing Intern" not in titles
    assert "[FIXTURE] RTL Design Intern (VLSI) - Noida" in titles
    assert data["new_count"] == data["count"] > 0

    latest = json.loads((tmp_path / "runs" / "latest.json").read_text())
    assert latest["run_number"] == 1 and latest["counts"]["published"] == data["count"]


def test_second_run_uses_cache_and_flags_only_new(tmp_path):
    ex = CountingExtractor()
    run(tmp_path, [FixtureSource("tavily", [c("https://a.com/1")])], ex, None, fetcher(), now=T0)
    log2 = run(tmp_path, [FixtureSource("tavily", [c("https://a.com/1?utm_source=t"), c("https://a.com/2")])],
               ex, None, fetcher(), now=T0 + timedelta(hours=6))

    assert ex.sent == [["https://a.com/1"], ["https://a.com/2"]]  # unchanged item not re-sent
    assert log2.counts["cache_skipped"] == 1
    items = {i["link"]: i for i in json.loads((tmp_path / "listings.json").read_text())["items"]}
    assert items["https://a.com/1"]["is_new"] is False
    assert items["https://a.com/1"]["last_seen"] == "2026-12-13T06:30:00Z"
    assert items["https://a.com/1"]["first_seen"] == "2026-12-13T00:30:00Z"
    assert items["https://a.com/2"]["is_new"] is True

    history = (tmp_path / "runs" / "history.jsonl").read_text().splitlines()
    assert [json.loads(h)["run_number"] for h in history] == [1, 2]


def test_changed_content_is_reextracted(tmp_path):
    ex = CountingExtractor()
    run(tmp_path, [FixtureSource("tavily", [c("https://a.com/1")])], ex, None, fetcher(), now=T0)
    run(tmp_path, [FixtureSource("tavily", [c("https://a.com/1", snippet="verilog, deadline extended")])],
        ex, None, fetcher(), now=T0 + timedelta(hours=6))
    assert len(ex.sent) == 2


def test_all_sources_failing_fails_run_and_keeps_old_listings(tmp_path):
    run(tmp_path, [FixtureSource("tavily", [c("https://a.com/1")])], KeywordExtractor(), None, fetcher(), now=T0)
    before = (tmp_path / "listings.json").read_text()
    log = run(tmp_path, [BrokenSource()], KeywordExtractor(), None, fetcher(), now=T0 + timedelta(hours=6))
    assert log.outcome == "failed"
    assert (tmp_path / "listings.json").read_text() == before
    assert json.loads((tmp_path / "runs" / "latest.json").read_text())["outcome"] == "failed"


def test_llm_cap_defers_extra_candidates(tmp_path, monkeypatch):
    from pipeline import config
    monkeypatch.setattr(config, "LLM_MAX_CANDIDATES_PER_RUN", 2)
    ex = CountingExtractor()
    log = run(tmp_path, [FixtureSource("tavily", [c(f"https://a.com/{i}") for i in range(5)])],
              ex, None, fetcher(), now=T0)
    assert len(ex.sent[0]) == 2 and log.counts["deferred_by_cap"] == 3


def test_llm_auth_failure_fails_run(tmp_path):
    class AuthFail:
        def extract(self, cands, today):
            return ExtractResult(errors=["authentication failed, stopping LLM step: bad key"])
    log = run(tmp_path, [FixtureSource("tavily", [c("https://a.com/1")])], AuthFail(), None, fetcher(), now=T0)
    assert log.outcome == "failed"
    assert not (tmp_path / "listings.json").exists()


def test_extractor_crash_still_saves_run_log(tmp_path):
    class Crashing:
        def extract(self, cands, today):
            raise ValueError("boom")
    log = run(tmp_path, [FixtureSource("tavily", [c("https://a.com/1")])], Crashing(), None, fetcher(), now=T0)
    assert log.outcome == "degraded"
    latest = json.loads((tmp_path / "runs" / "latest.json").read_text())
    assert "extractor crashed: ValueError: boom" in latest["llm"]["errors"][0]


def test_keyword_items_are_rechecked_once_an_ai_key_is_added(tmp_path):
    good, junk = c("https://a.com/good"), c("https://a.com/junk", title="VLSI course discount", snippet="asic")
    src = [FixtureSource("tavily", [good, junk])]
    run(tmp_path, src, KeywordExtractor(), None, fetcher(), now=T0)  # keyword mode publishes both
    assert json.loads((tmp_path / "listings.json").read_text())["count"] == 2

    class FakeAI:
        name = "groq"

        def __init__(self):
            self.sent = []

        def extract(self, cands, today):
            self.sent.append([x.url for x in cands])
            out = KeywordExtractor().extract(cands, today)
            jid = stable_id("https://a.com/junk")
            out.processed_ids[jid] = False
            out.listings = [l for l in out.listings if l.id != jid]
            return out

    ai = FakeAI()
    log = run(tmp_path, src, ai, None, fetcher(), now=T0 + timedelta(hours=6))
    assert sorted(ai.sent[0]) == ["https://a.com/good", "https://a.com/junk"]  # not skipped by cache
    items = json.loads((tmp_path / "listings.json").read_text())["items"]
    assert [i["link"] for i in items] == ["https://a.com/good"]
    assert log.merge["dropped_on_recheck"] == 1
    cache = json.loads((tmp_path / "extract_cache.json").read_text())
    assert {v["via"] for v in cache.values()} == {"groq"}

    run(tmp_path, src, ai, None, fetcher(), now=T0 + timedelta(hours=12))
    assert len(ai.sent) == 1  # third run: AI results cached, nothing re-sent


def test_keyword_listings_are_labelled_and_capped(tmp_path):
    run(tmp_path, [FixtureSource("tavily", [c("https://a.com/1", snippet="verilog asic vlsi rtl fpga soc")])],
        KeywordExtractor(), None, fetcher(), now=T0)
    item = json.loads((tmp_path / "listings.json").read_text())["items"][0]
    assert item["checked_by"] == "keyword" and item["relevance"] <= 55


def test_old_keyword_listings_are_backfilled_from_cache(tmp_path):
    run(tmp_path, [FixtureSource("tavily", [c("https://a.com/1")])], KeywordExtractor(), None, fetcher(), now=T0)
    path = tmp_path / "listings.json"
    data = json.loads(path.read_text())
    for i in data["items"]:  # simulate a file written before checked_by existed
        del i["checked_by"]
        i["relevance"] = 100
    path.write_text(json.dumps(data))
    run(tmp_path, [], KeywordExtractor(), None, fetcher(), now=T0 + timedelta(hours=6))
    item = json.loads(path.read_text())["items"][0]
    assert item["checked_by"] == "keyword" and item["relevance"] == 55
