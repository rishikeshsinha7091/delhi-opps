import pytest

from pipeline.normalize import content_hash, normalize_url, stable_id


@pytest.mark.parametrize(
    "variant",
    [
        "https://internshala.com/internship/detail/vlsi-intern-123",
        "http://internshala.com/internship/detail/vlsi-intern-123",
        "https://www.internshala.com/internship/detail/vlsi-intern-123/",
        "https://INTERNSHALA.com/internship/detail/vlsi-intern-123#apply",
        "https://internshala.com/internship/detail/vlsi-intern-123?utm_source=x&utm_medium=y",
        "https://m.internshala.com//internship/detail/vlsi-intern-123?ref=home&fbclid=abc",
        "internshala.com/internship/detail/vlsi-intern-123",
        "  https://internshala.com:443/internship/detail/vlsi-intern-123  ",
    ],
)
def test_variants_share_one_id(variant):
    base = "https://internshala.com/internship/detail/vlsi-intern-123"
    assert normalize_url(variant) == base
    assert stable_id(variant) == stable_id(base)


def test_meaningful_query_params_kept_and_sorted():
    a = normalize_url("https://jobs.example.com/view?jobId=42&lang=en")
    b = normalize_url("https://jobs.example.com/view?lang=en&jobId=42&utm_campaign=z")
    assert a == b == "https://jobs.example.com/view?jobId=42&lang=en"


def test_different_postings_differ():
    assert stable_id("https://unstop.com/hackathons/a-1") != stable_id("https://unstop.com/hackathons/a-2")
    assert stable_id("https://x.com/view?jobId=1") != stable_id("https://x.com/view?jobId=2")


def test_path_case_is_preserved():
    # Paths can be case-sensitive (Workday job slugs etc.).
    assert stable_id("https://x.com/Job/ABC") != stable_id("https://x.com/job/abc")


def test_id_format():
    sid = stable_id("https://devfolio.co/hackathons")
    assert len(sid) == 16 and all(c in "0123456789abcdef" for c in sid)


def test_non_default_port_kept():
    assert normalize_url("http://x.com:8080/a") == "https://x.com:8080/a"


@pytest.mark.parametrize("bad", ["", "   ", "https://"])
def test_bad_urls_raise(bad):
    with pytest.raises(ValueError):
        normalize_url(bad)


def test_content_hash_changes_with_text():
    assert content_hash("a", "b") == content_hash(" a ", "b")
    assert content_hash("a", "b") != content_hash("a", "c")
    assert content_hash("ab", "") != content_hash("a", "b")
