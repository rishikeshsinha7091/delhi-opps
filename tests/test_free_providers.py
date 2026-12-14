"""Tests for the free OpenAI-compatible backends (Groq, Gemini). All HTTP is mocked."""
import json
from datetime import date

import httpx
import pytest

from pipeline import config
from pipeline.extract import ClaudeExtractor, KeywordExtractor, OpenAICompatExtractor
from pipeline.main import choose_extractor
from pipeline.models import RawCandidate
from pipeline.normalize import stable_id

TODAY = date(2026, 12, 13)
GROQ = config.FREE_PROVIDERS["groq"]["base_url"]
GEMINI = config.FREE_PROVIDERS["gemini"]["base_url"]


def cand(url, title="VLSI Design Intern", snippet="RTL Verilog internship, Noida"):
    return RawCandidate(url=url, title=title, snippet=snippet, source="tavily")


def result(i, **kw):
    base = dict(candidate_index=i, relevant=True, reject_reason=None, title="VLSI Design Intern",
                org="Acme", type="internship", location="Noida", mode="onsite", deadline="2027-01-15",
                stipend=None, summary="RTL internship.", domain="vlsi", relevance=90)
    base.update(kw)
    return base


def completion(results, finish_reason="stop", refusal=None, content=None):
    return {
        "choices": [{"finish_reason": finish_reason,
                     "message": {"role": "assistant", "refusal": refusal,
                                 "content": content if content is not None else json.dumps({"results": results})}}],
        "usage": {"prompt_tokens": 900, "completion_tokens": 150},
    }


def models(*ids):
    return {"object": "list", "data": [{"id": i, "object": "model"} for i in ids]}


DEFAULT_MODELS = models("openai/gpt-oss-120b", "whisper-large-v3", "llama-3.1-8b-instant")


class Server:
    """Mock provider: GET /models returns `model_list`; POSTs pop from `replies`."""

    def __init__(self, replies, model_list=DEFAULT_MODELS, models_status=200):
        self.replies = list(replies)
        self.model_list = model_list
        self.models_status = models_status
        self.posts = []
        self.gets = 0

    def __call__(self, req):
        if req.method == "GET":
            self.gets += 1
            return httpx.Response(self.models_status, json=self.model_list)
        self.posts.append({"url": str(req.url), "headers": dict(req.headers), "body": json.loads(req.content)})
        status, body, headers = (self.replies.pop(0) + ({},))[:3]
        if isinstance(body, dict):
            return httpx.Response(status, json=body, headers=headers)
        return httpx.Response(status, text=body, headers=headers)


def make(server, provider="groq", model=None, sleeps=None):
    sleeps = sleeps if sleeps is not None else []
    return OpenAICompatExtractor(provider, "key_test", model=model,
                                 client=httpx.Client(transport=httpx.MockTransport(server)),
                                 min_interval=5, sleep=sleeps.append)


def test_request_shape_and_parsing():
    srv = Server([(200, completion([result(0), result(1, relevant=False)]))])
    ex = make(srv)
    out = ex.extract([cand("https://a.com/1"), cand("https://a.com/2", title="Sales Intern")], TODAY)

    req = srv.posts[0]
    assert req["url"] == f"{GROQ}/chat/completions"
    assert req["headers"]["authorization"] == "Bearer key_test"
    body = req["body"]
    assert body["model"] == "openai/gpt-oss-120b"  # first preferred model that the provider lists
    assert body["response_format"]["type"] == "json_schema"
    assert body["messages"][0]["role"] == "system"
    assert "Today's date: 2026-12-13" in body["messages"][1]["content"]

    assert [l.link for l in out.listings] == ["https://a.com/1"]
    assert out.processed_ids == {stable_id("https://a.com/1"): True, stable_id("https://a.com/2"): False}
    assert out.usage.provider == "groq" and out.usage.model == "openai/gpt-oss-120b"
    assert out.usage.est_cost_usd == 0 and out.errors == []


def test_model_choice_falls_back_to_newest_family_member():
    srv = Server([(200, completion([result(0)]))],
                 model_list=models("whisper-large-v3", "llama-4-scout", "llama-3.9-70b", "meta-llama-guard"))
    ex = make(srv)
    ex.extract([cand("https://a.com/1")], TODAY)
    assert ex.model == "llama-4-scout"
    assert srv.posts[0]["body"]["model"] == "llama-4-scout"


def test_gemini_model_ids_with_prefix_and_override():
    srv = Server([(200, completion([result(0)]))],
                 model_list=models("models/gemini-2.5-flash", "models/gemini-9-flash"))
    ex = make(srv, provider="gemini", model="gemini-9-flash")
    ex.extract([cand("https://a.com/1")], TODAY)
    assert srv.posts[0]["url"] == f"{GEMINI}/chat/completions"
    assert ex.model == "gemini-9-flash"


def test_model_listing_failure_still_tries_first_choice():
    srv = Server([(200, completion([result(0)]))], model_list={"error": "x"}, models_status=500)
    ex = make(srv)
    out = ex.extract([cand("https://a.com/1")], TODAY)
    assert ex.model == config.FREE_PROVIDERS["groq"]["preferred_models"][0]
    assert len(out.listings) == 1


def test_bad_key_on_model_listing_stops():
    srv = Server([], models_status=401, model_list={"error": "invalid api key"})
    out = make(srv).extract([cand("https://a.com/1")], TODAY)
    assert srv.posts == [] and out.errors[0].startswith("authentication failed")


def test_batches_are_spaced_out():
    srv = Server([(200, completion([result(i) for i in range(config.LLM_BATCH_SIZE)]))] * 2
                 + [(200, completion([result(0)]))])
    sleeps = []
    n = config.LLM_BATCH_SIZE * 2 + 1
    out = make(srv, sleeps=sleeps).extract([cand(f"https://a.com/{i}") for i in range(n)], TODAY)
    assert len(srv.posts) == 3 and sleeps == [5, 5]
    assert len(out.listings) == n


def test_short_rate_limit_waits_and_retries_same_batch():
    srv = Server([(429, {"error": "slow down"}, {"retry-after": "7.5s"}),
                  (200, completion([result(0)]))])
    sleeps = []
    out = make(srv, sleeps=sleeps).extract([cand("https://a.com/1")], TODAY)
    assert sleeps == [8.5] and len(out.listings) == 1 and out.errors == []


def test_long_rate_limit_stops_and_defers_rest():
    cands = [cand(f"https://a.com/{i}") for i in range(config.LLM_BATCH_SIZE * 3)]
    srv = Server([(200, completion([result(i) for i in range(config.LLM_BATCH_SIZE)])),
                  (429, {"error": "daily limit"}, {"retry-after": "3600"})])
    out = make(srv).extract(cands, TODAY)
    assert len(srv.posts) == 2
    assert len(out.processed_ids) == config.LLM_BATCH_SIZE
    assert f"{config.LLM_BATCH_SIZE * 2} items deferred" in out.errors[0]


def test_schema_rejected_falls_back_to_json_object_mode():
    srv = Server([(400, {"error": {"message": "response_format json_schema is not supported by this model"}}),
                  (200, completion([], content="```json\n" + json.dumps({"results": [result(0)]}) + "\n```"))])
    ex = make(srv)
    out = ex.extract([cand("https://a.com/1")], TODAY)
    assert ex.json_mode == "object"
    second = srv.posts[1]["body"]
    assert second["response_format"] == {"type": "json_object"}
    assert "JSON schema" in second["messages"][1]["content"]
    assert len(out.listings) == 1  # also handles code-fenced JSON


@pytest.mark.parametrize("status", [401, 403])
def test_auth_problem_on_completion_is_fatal(status):
    srv = Server([(status, {"error": "no"})])
    out = make(srv).extract([cand(f"https://a.com/{i}") for i in range(config.LLM_BATCH_SIZE * 2)], TODAY)
    assert len(srv.posts) == 1 and out.errors[0].startswith("authentication failed")


def test_server_error_skips_batch_and_continues():
    cands = [cand(f"https://a.com/{i}") for i in range(config.LLM_BATCH_SIZE + 1)]
    srv = Server([(500, {"error": "oops"}), (200, completion([result(0)]))])
    out = make(srv).extract(cands, TODAY)
    assert len(out.listings) == 1 and "HTTP 500" in out.errors[0]


@pytest.mark.parametrize("status,body", [(200, ""), (200, "OK\r\n"), (200, "<html>x</html>")])
def test_non_json_reply_stops_and_is_recorded(status, body):
    srv = Server([(status, body)])
    out = make(srv).extract([cand(f"https://a.com/{i}") for i in range(config.LLM_BATCH_SIZE * 2)], TODAY)
    assert len(srv.posts) == 1 and out.processed_ids == {}
    assert "unexpected reply" in out.errors[0]


@pytest.mark.parametrize("resp", [
    completion([], finish_reason="length"),
    completion([], refusal="cannot help"),
    completion([], content="not json"),
    {"unexpected": True},
])
def test_unusable_replies_defer_batch(resp):
    out = make(Server([(200, resp)])).extract([cand("https://a.com/1")], TODAY)
    assert out.listings == [] and out.processed_ids == {} and len(out.errors) == 1


def test_choose_extractor(monkeypatch):
    for var in ("ANTHROPIC_API_KEY", "GROQ_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    assert isinstance(choose_extractor(), KeywordExtractor)  # no key: free keyword mode, never a crash
    monkeypatch.setenv("GEMINI_API_KEY", "g")
    assert choose_extractor().name == "gemini"
    monkeypatch.setenv("GROQ_API_KEY", "q")
    assert choose_extractor().name == "groq"  # groq preferred when both are set
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")  # empty secret in Actions = not set
    assert choose_extractor().name == "groq"
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    assert isinstance(choose_extractor(), ClaudeExtractor)


def test_reasoning_effort_low_for_gpt_oss_and_dropped_if_rejected():
    srv = Server([(400, {"error": {"message": "unknown parameter: reasoning_effort"}}),
                  (200, completion([result(0)]))])
    ex = make(srv)
    out = ex.extract([cand("https://a.com/1")], TODAY)
    assert srv.posts[0]["body"]["reasoning_effort"] == "low"
    assert "reasoning_effort" not in srv.posts[1]["body"]
    assert len(out.listings) == 1


def test_no_reasoning_effort_for_other_models():
    srv = Server([(200, completion([result(0)]))], model_list=models("llama-3.1-8b-instant"))
    make(srv).extract([cand("https://a.com/1")], TODAY)
    assert "reasoning_effort" not in srv.posts[0]["body"]
