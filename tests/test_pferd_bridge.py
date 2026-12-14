from pathlib import Path

from PFERD.config import Config as PferdConfig
from PFERD.crawl.crawler import CrawlerSection

from ilias_sync import pferd_bridge
from ilias_sync.config import parse


def test_pferd_accepts_generated_config():
    cfg = parse({"root": "/x", "username": "uabcd", "course": [{"name": "A", "id": 5}]})
    spec = pferd_bridge.CrawlSpec("a", "5", Path("/x/A"), transform='"a" --> b\n"%(x)s" --> c')
    parser = pferd_bridge.build_parser(cfg, [spec])
    pc = PferdConfig(parser)
    (name, section), = pc.crawl_sections()
    cs = CrawlerSection(section)
    assert name == "crawl:a"
    assert cs.tasks() == 1 and cs.on_conflict().value == "no-delete"
    assert "%(x)s" in cs.transform()  # no interpolation surprises
    assert [n for n, _ in pc.auth_sections()] == [pferd_bridge.PASSWORD_AUTH, pferd_bridge.TFA_AUTH]


def test_match_course():
    found = [
        pferd_bridge.DashboardCourse("Artificial Intelligence & IT-Security", 1),
        pferd_bridge.DashboardCourse("IT Security", 2),
        pferd_bridge.DashboardCourse("Robotics I - Introduction to Robotics", 3),
        pferd_bridge.DashboardCourse("Robotics II", 4),
    ]
    assert pferd_bridge.match_course("IT Security", found).id == 2
    assert pferd_bridge.match_course("Robotics I -", found).id == 3
    assert pferd_bridge.match_course("Robotics", found) is None  # ambiguous


def test_pferd_loads_our_authenticators_and_crawlers(tmp_path):
    """Builds real PFERD crawler objects from our config (no network)."""
    import asyncio

    from PFERD.pferd import Pferd

    from ilias_sync.auth import KeychainPasswordAuthenticator, TotpKeychainAuthenticator

    cfg = parse({"root": str(tmp_path), "username": "uabcd", "course": [{"name": "A", "id": 5}]})
    specs = [
        pferd_bridge.CrawlSpec("a", "5", tmp_path / "A", transform='"x" --> !'),
        pferd_bridge.CrawlSpec("discover", "desktop", tmp_path / "d", type=pferd_bridge.DISCOVER_TYPE),
    ]
    pferd_bridge._register()
    p = Pferd(PferdConfig(pferd_bridge.build_parser(cfg, specs)), None, None)

    async def load():
        p._load_authenticators()
        p._load_crawlers()

    asyncio.run(load())
    assert isinstance(p._authenticators[pferd_bridge.PASSWORD_AUTH], KeychainPasswordAuthenticator)
    assert isinstance(p._authenticators[pferd_bridge.TFA_AUTH], TotpKeychainAuthenticator)
    assert isinstance(p._crawlers["crawl:discover"], pferd_bridge.DiscoverCrawler)
    assert set(p._crawlers) == {"crawl:a", "crawl:discover"}
