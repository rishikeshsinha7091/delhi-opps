from pipeline.models import Listing
from pipeline.normalize import stable_id


def make(url: str, **kw) -> Listing:
    base = dict(
        id=stable_id(url), title=kw.pop("title", "VLSI Intern"), org="Acme Semi",
        type="internship", location="Noida", mode="onsite", deadline=None, stipend=None,
        link=url, summary="RTL design internship.", domain="vlsi", relevance=80, source="test",
    )
    base.update(kw)
    return Listing(**base)
