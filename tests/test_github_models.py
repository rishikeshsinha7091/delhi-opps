import json
from datetime import date

import httpx
import pytest

from pipeline import config
from pipeline.extract import GitHubModelsExtractor
from pipeline.main import choose_extractor
from pipeline.models import RawCandidate
from pipeline.normalize import stable_id

TODAY = date(2026, 12, 13)


def cand(url, title="VLSI Design Intern", snippet="RTL Verilog internship, Noida"):
    return RawCandidate(url=url, title=title, snippet=snippet, source="tavily")


def result(i, **kw):
    base = dict(candidate_index=i, relevant=True, reject_reason=None, title="VLSI Design Intern",
                org="Acme", type="internship", location="Noida", mode="onsite", deadline="2027-01-15",
                stipend=None, summary="RTL internship.", domain="vlsi", relevance=90)
    base.update(kw)
    return base


def completion(results, finish_reason="stop", refusal=None):
    return {
        "choices": [{"finish_reason": finish_reason,
                     "message": {"role": "assistant", "refusal": refusal,
                                 "content": json.dumps({"results": results})}}],
        "usage": {"prompt_tokens": 900, "completion_tokens": 150},
    }


def extractor(responses, seen, sleeps=None):
    it = iter(responses)

    def handler(req):
        seen.append({"headers": dict(req.headers), "body": json.loads(req.content), "url": str(req.url)})
        status, body = next(it)
        return httpx.Response(status, json=body) if isinstance(body, dict) else httpx.Response(status, text=body)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    sleeps = sleeps if sleeps is not None else []
    return GitHubModelsExtractor("ghs_test", client=client, min_interval=5, sleep=sleeps.append)


def test_request_shape_and_parsing():
    seen = []
    cands = [cand("https://a.com/1"), cand("https://a.com/2", title="Sales Intern")]
    out = extractor([(200, completion([result(0), result(1, relevant=False)]))], seen).extract(cands, TODAY)

    req = seen[0]
    assert req["url"] == config.GITHUB_MODELS_URL
    assert req["headers"]["authorization"] == "Bearer ghs_test"
    assert req["headers"]["accept"] == "application/vnd.github+json"
    assert req["headers"]["x-github-api-version"] == config.GITHUB_MODELS_API_VERSIONS[0]
    body = req["body"]
    assert body["model"] == config.GITHUB_MODEL
    assert body["response_format"]["type"] == "json_schema"
    assert body["response_format"]["json_schema"]["strict"] is True
    assert body["messages"][0]["role"] == "system"
    assert "Today's date: 2026-12-13" in body["messages"][1]["content"]

    assert [l.link for l in out.listings] == ["https://a.com/1"]
    assert out.processed_ids == {stable_id("https://a.com/1"): True, stable_id("https://a.com/2"): False}
    assert out.usage.provider == "github-models"
    assert out.usage.input_tokens == 900 and out.usage.est_cost_usd == 0


def test_batches_are_spaced_out():
    seen, sleeps = [], []
    n = config.LLM_BATCH_SIZE * 2 + 1
    responses = [(200, completion([result(i) for i in range(config.LLM_BATCH_SIZE)]))] * 2 + \
                [(200, completion([result(0)]))]
    out = extractor(responses, seen, sleeps).extract([cand(f"https://a.com/{i}") for i in range(n)], TODAY)
    assert len(seen) == 3 and sleeps == [5, 5]
    assert len(out.listings) == n


def test_rate_limit_stops_and_defers_rest():
    seen = []
    cands = [cand(f"https://a.com/{i}") for i in range(config.LLM_BATCH_SIZE * 3)]
    responses = [(200, completion([result(i) for i in range(config.LLM_BATCH_SIZE)])),
                 (429, {"error": {"code": "RateLimitReached", "message": "daily limit"}})]
    out = extractor(responses, seen).extract(cands, TODAY)
    assert len(seen) == 2
    assert len(out.processed_ids) == config.LLM_BATCH_SIZE  # the rest stay uncached, retried next run
    assert "rate limited" in out.errors[0] and f"{config.LLM_BATCH_SIZE * 2} items deferred" in out.errors[0]


@pytest.mark.parametrize("status", [401, 403])
def test_auth_problem_is_fatal(status):
    seen = []
    out = extractor([(status, {"error": "no"})], seen).extract(
        [cand(f"https://a.com/{i}") for i in range(config.LLM_BATCH_SIZE * 2)], TODAY)
    assert len(seen) == 1
    assert out.errors[0].startswith("authentication failed") and "models: read" in out.errors[0]


def test_server_error_skips_batch_and_continues():
    seen = []
    cands = [cand(f"https://a.com/{i}") for i in range(config.LLM_BATCH_SIZE + 1)]
    out = extractor([(500, {"error": "oops"}), (200, completion([result(0)]))], seen).extract(cands, TODAY)
    assert len(out.listings) == 1 and "HTTP 500" in out.errors[0]


@pytest.mark.parametrize("resp", [
    completion([], finish_reason="length"),
    completion([], refusal="cannot help"),
    {"choices": [{"finish_reason": "stop", "message": {"content": "not json"}}]},
    {"unexpected": True},
])
def test_unusable_replies_defer_batch(resp):
    seen = []
    out = extractor([(200, resp)], seen).extract([cand("https://a.com/1")], TODAY)
    assert out.listings == [] and out.processed_ids == {} and len(out.errors) == 1


def test_choose_extractor(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    assert choose_extractor() is None
    monkeypatch.setenv("GITHUB_TOKEN", "ghs_x")
    assert isinstance(choose_extractor(), GitHubModelsExtractor)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")  # empty secret in Actions = not set
    assert isinstance(choose_extractor(), GitHubModelsExtractor)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    assert type(choose_extractor()).__name__ == "ClaudeExtractor"


@pytest.mark.parametrize("status,body", [(200, ""), (200, "<html>not json</html>"), (301, "")])
def test_non_json_reply_stops_and_is_recorded(status, body):
    seen = []
    cands = [cand(f"https://a.com/{i}") for i in range(config.LLM_BATCH_SIZE * 2)]
    tries = len(config.GITHUB_MODELS_API_VERSIONS)
    out = extractor([(status, body)] * tries, seen).extract(cands, TODAY)
    assert len(seen) == tries  # each API version tried once, then it stops
    assert out.processed_ids == {}
    assert "unexpected reply" in out.errors[0] and f"HTTP {status}" in out.errors[0]


def test_api_version_probe_locks_first_working_version():
    seen = []
    n = config.LLM_BATCH_SIZE + 1
    responses = [(200, "OK\r\n"),  # like the real failure: first version answers plain text
                 (200, completion([result(i) for i in range(config.LLM_BATCH_SIZE)])),
                 (200, completion([result(0)]))]
    ex = extractor(responses, seen)
    out = ex.extract([cand(f"https://a.com/{i}") for i in range(n)], TODAY)
    versions = [r["headers"].get("x-github-api-version") for r in seen]
    assert versions == config.GITHUB_MODELS_API_VERSIONS[:2] + [config.GITHUB_MODELS_API_VERSIONS[1]]
    assert ex.api_version == config.GITHUB_MODELS_API_VERSIONS[1]
    assert len(out.listings) == n and out.errors == []


def test_no_version_header_option():
    seen = []
    ex = extractor([(200, "OK"), (200, "OK"), (200, completion([result(0)]))], seen)
    ex.extract([cand("https://a.com/1")], TODAY)
    assert "x-github-api-version" not in seen[-1]["headers"] and ex.api_version == ""
