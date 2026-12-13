import json
from datetime import date

import anthropic
import httpx2

from pipeline import config
from pipeline.extract import ClaudeExtractor, KeywordExtractor, render_batch, to_listing
from pipeline.models import RawCandidate
from pipeline.normalize import stable_id
from pipeline.prefilter import passes, prioritise

TODAY = date(2026, 12, 13)


def cand(url, title="VLSI Design Intern", snippet="RTL Verilog internship, Noida", source="tavily", **hints):
    return RawCandidate(url=url, title=title, snippet=snippet, source=source, hints=hints)


def result(i, **kw):
    base = dict(candidate_index=i, relevant=True, reject_reason=None, title="VLSI Design Intern",
                org="Acme", type="internship", location="Noida", mode="onsite", deadline="2027-01-15",
                stipend="₹15,000/month", summary="RTL internship.", domain="vlsi", relevance=90)
    base.update(kw)
    return base


def message(results, stop_reason="end_turn"):
    return {
        "id": "msg_1", "type": "message", "role": "assistant", "model": config.MODEL,
        "content": [{"type": "text", "text": json.dumps({"results": results})}],
        "stop_reason": stop_reason, "stop_sequence": None,
        "usage": {"input_tokens": 1000, "output_tokens": 200,
                  "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0},
    }


def client_returning(responses, seen):
    it = iter(responses)

    def handler(req):
        seen.append(json.loads(req.content))
        status, body = next(it)
        return httpx2.Response(status, json=body)
    return anthropic.Anthropic(api_key="test", max_retries=0,
                               http_client=httpx2.Client(transport=httpx2.MockTransport(handler)))


def test_request_shape_and_parsing():
    seen = []
    cands = [cand("https://a.com/1"), cand("https://a.com/2", title="Sales Intern")]
    client = client_returning([(200, message([result(0), result(1, relevant=False, reject_reason="not hardware")]))], seen)
    out = ClaudeExtractor(client).extract(cands, TODAY)

    req = seen[0]
    assert req["model"] == "claude-haiku-5-5"
    assert req["output_config"]["effort"] == "low"
    assert req["output_config"]["format"]["type"] == "json_schema"
    assert "Today's date: 2026-12-13" in req["messages"][0]["content"]

    assert [l.link for l in out.listings] == ["https://a.com/1"]
    assert out.processed_ids == {stable_id("https://a.com/1"): True, stable_id("https://a.com/2"): False}
    assert out.usage.requests == 1 and out.usage.input_tokens == 1000
    assert out.usage.est_cost_usd == round(1000 / 1e6 * 0.10 + 200 / 1e6 * 0.50, 5)


def test_batches_split_by_batch_size():
    seen = []
    n = config.LLM_BATCH_SIZE + 3
    cands = [cand(f"https://a.com/{i}") for i in range(n)]
    responses = [(200, message([result(i) for i in range(config.LLM_BATCH_SIZE)])),
                 (200, message([result(i) for i in range(3)]))]
    out = ClaudeExtractor(client_returning(responses, seen)).extract(cands, TODAY)
    assert len(seen) == 2 and len(out.listings) == n


def test_failed_batch_is_logged_and_others_continue():
    seen = []
    cands = [cand(f"https://a.com/{i}") for i in range(config.LLM_BATCH_SIZE + 1)]
    responses = [(529, {"type": "error", "error": {"type": "overloaded_error", "message": "busy"}}),
                 (200, message([result(0)]))]
    out = ClaudeExtractor(client_returning(responses, seen)).extract(cands, TODAY)
    assert len(out.errors) == 1 and "batch 0" in out.errors[0]
    assert len(out.listings) == 1
    # Items in the failed batch are not marked processed, so they are retried next run.
    assert stable_id("https://a.com/0") not in out.processed_ids


def test_non_end_turn_defers_batch():
    seen = []
    out = ClaudeExtractor(client_returning([(200, message([], stop_reason="refusal"))], seen)).extract(
        [cand("https://a.com/1")], TODAY)
    assert out.listings == [] and out.processed_ids == {}
    assert "refusal" in out.errors[0]


def test_auth_error_stops_llm_step():
    seen = []
    cands = [cand(f"https://a.com/{i}") for i in range(config.LLM_BATCH_SIZE * 2)]
    responses = [(401, {"type": "error", "error": {"type": "authentication_error", "message": "bad key"}})]
    out = ClaudeExtractor(client_returning(responses, seen)).extract(cands, TODAY)
    assert len(seen) == 1 and "authentication" in out.errors[0]


def test_to_listing_validates_model_output():
    c = cand("https://a.com/x?utm_source=z", type="internship")
    l = to_listing(c, result(0, deadline="15 Jan", mode="sometimes", domain="quantum", relevance=140))
    assert l.deadline is None and l.mode is None and l.domain == "semiconductor_other"
    assert l.relevance == 100
    assert l.link == c.url and l.id == stable_id("https://a.com/x")
    assert to_listing(c, result(0, relevance=10)) is None  # below MIN_RELEVANCE
    assert to_listing(c, result(0, type=None)).type == "internship"  # falls back to source hint
    assert to_listing(cand("https://a.com/y"), result(0, type=None)) is None


def test_render_batch_truncates_text():
    text = render_batch([cand("https://a.com/1", snippet="x" * 5000)], TODAY)
    line = json.loads(text.splitlines()[-1])
    assert len(line["text"]) == config.LLM_TEXT_CHARS


def test_prefilter():
    assert passes(cand("https://a.com/1"))
    assert not passes(cand("https://a.com/2", title="Senior VLSI Manager"))
    assert not passes(cand("https://a.com/3", title="Marketing intern", snippet="social media"))
    assert passes(cand("https://a.com/4", title="Intern", snippet="", source="careers:Intel"))
    # "arm" must match as a word, not inside "pharmacy"
    assert not passes(cand("https://a.com/5", title="Pharmacy intern", snippet="farm"))


def test_prioritise_structured_and_vlsi_first():
    a = cand("https://a.com/a", title="Embedded intern", snippet="firmware", source="tavily")
    b = cand("https://a.com/b", title="VLSI RTL intern", snippet="verilog asic", source="tavily")
    c = cand("https://a.com/c", title="Intern", snippet="embedded", source="careers:NXP")
    assert [x.url[-1] for x in prioritise([a, b, c])] == ["c", "b", "a"]


def test_keyword_extractor_offline():
    out = KeywordExtractor().extract([cand("https://a.com/1"), cand("https://a.com/2", title="Chef", snippet="")], TODAY)
    assert len(out.listings) == 1 and len(out.processed_ids) == 2
