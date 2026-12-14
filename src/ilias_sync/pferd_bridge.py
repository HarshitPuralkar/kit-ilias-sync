"""Everything that touches PFERD's API lives here, so a PFERD upgrade only affects this file.

We never write a pferd.cfg: the PFERD config is built in memory for each run.
"""

import asyncio
import logging
import re
from configparser import ConfigParser
from dataclasses import dataclass, field
from pathlib import Path, PurePath

from bs4 import BeautifulSoup
from PFERD.config import Config as PferdConfig
from PFERD.crawl import CRAWLERS
from PFERD.crawl.ilias.kit_ilias_web_crawler import KitIliasWebCrawler, KitIliasWebCrawlerSection
from PFERD.logging import log as pferd_log
from PFERD.pferd import Pferd

from . import auth
from .config import Config

log = logging.getLogger(__name__)

PASSWORD_AUTH = "auth:kit"
TFA_AUTH = "auth:kit-2fa"
DISCOVER_TYPE = "ilias-sync-discover"
DASHBOARD_URL = "https://ilias.studium.kit.edu/ilias.php?baseClass=ilDashboardGUI&cmd=show"


@dataclass
class CrawlSpec:
    name: str  # PFERD crawler name (without "crawl:")
    target: str  # ILIAS course id, or "desktop"
    output_dir: Path
    transform: str = ""
    type: str = "kit-ilias-web"


@dataclass
class CrawlResult:
    added: list[PurePath] = field(default_factory=list)
    changed: list[PurePath] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class RunResult:
    crawls: dict[str, CrawlResult]
    failed: bool


def build_parser(cfg: Config, specs: list[CrawlSpec], *, verbose: bool = False) -> ConfigParser:
    parser = ConfigParser(interpolation=None)
    parser["DEFAULT"] = {
        "working_dir": "/",
        "explain": "yes" if verbose else "no",
        "status": "yes" if verbose else "no",
        "report": "no",  # we write our own report
        "share_cookies": "yes",  # one login per run for all courses
        "check_for_updates": "no",
    }
    parser[PASSWORD_AUTH] = {"type": auth.PASSWORD_AUTH_TYPE, "username": cfg.username}
    parser[TFA_AUTH] = {"type": auth.AUTH_TYPE, "username": cfg.username}
    for spec in specs:
        parser[f"crawl:{spec.name}"] = {
            "type": spec.type,
            "target": spec.target,
            "output_dir": str(spec.output_dir),
            "auth": PASSWORD_AUTH,
            "tfa_auth": TFA_AUTH,
            # Never delete local files; overwrite only when ILIAS has a newer version
            # (the old copy is kept by versions.py).
            "on_conflict": "no-delete",
            "redownload": "never-smart",
            # The PFERD maintainers ask KIT ILIAS users to stay at one request at a time.
            "tasks": "1",
            "downloads": "1",
            "task_delay": "1",
            "videos": "no",
            "forums": "no",
            "links": "ignore",
            "unicode_normalization": "nfc",
            "transform": spec.transform,
        }
    return parser


def _configure_pferd_logging(verbose: bool) -> None:
    pferd_log.output_explain = verbose
    pferd_log.output_status = verbose
    pferd_log.output_report = False
    pferd_log.output_not_deleted = False


def _register() -> None:
    auth.register()
    CRAWLERS[DISCOVER_TYPE] = lambda n, s, c, a: DiscoverCrawler(n, KitIliasWebCrawlerSection(s), c, a)


def run(cfg: Config, specs: list[CrawlSpec], *, verbose: bool = False) -> tuple[RunResult, dict]:
    """Run the given crawlers through PFERD. Returns results and the crawler objects by name."""
    _register()
    _configure_pferd_logging(verbose)
    pferd_config = PferdConfig(build_parser(cfg, specs, verbose=verbose))
    pferd = Pferd(pferd_config, None, None)
    asyncio.run(pferd.run(debug_transforms=False))

    crawls: dict[str, CrawlResult] = {}
    crawlers = dict(pferd._crawlers)  # noqa: SLF001 - PFERD has no public accessor
    for spec in specs:
        crawler = crawlers.get(f"crawl:{spec.name}")
        if crawler is None:
            crawls[spec.name] = CrawlResult(errors=["crawler failed to load"])
            continue
        report = crawler.report
        crawls[spec.name] = CrawlResult(
            added=sorted(report.added_files),
            changed=sorted(report.changed_files),
            errors=list(report.encountered_errors),
            warnings=list(report.encountered_warnings),
        )
    return RunResult(crawls=crawls, failed=pferd.failed), crawlers


# --- course discovery -----------------------------------------------------------------


@dataclass
class DashboardCourse:
    title: str
    id: int


# ILIAS writes course links in several shapes, depending on version and page.
_COURSE_HREF = re.compile(r"(?:goto\.php/crs/|target=crs_|goto_[^/]*?_crs_|/crs/)(\d+)")
MEMBERSHIP_URL = "https://ilias.studium.kit.edu/ilias.php?baseClass=ilmembershipoverviewgui"


def courses_in_html(html: str) -> list[DashboardCourse]:
    """Every course link on a page, by its id. Titles are the link texts."""
    soup = BeautifulSoup(html, "html.parser")
    found: dict[int, str] = {}
    for a in soup.find_all("a", href=True):
        m = _COURSE_HREF.search(a["href"])
        title = " ".join(a.get_text(" ", strip=True).split())
        if not m or not title:
            continue
        cid = int(m.group(1))
        # Keep the longest text seen for a course (icons and "open" links have short ones).
        if len(title) > len(found.get(cid, "")):
            found[cid] = title
    return [DashboardCourse(t, i) for i, t in sorted(found.items(), key=lambda kv: kv[1].casefold())]


class DiscoverCrawler(KitIliasWebCrawler):
    """Logs in, reads the course lists (dashboard and "My courses"), downloads nothing.

    The raw pages are saved next to the cookies (discover/*.html) so a layout change can
    be diagnosed without another login.
    """

    found: list[DashboardCourse]

    async def _run(self) -> None:
        merged: dict[int, str] = {}
        for label, url in (("dashboard", DASHBOARD_URL), ("membership", MEMBERSHIP_URL)):
            try:
                soup = await self._get_page(url, root_page_allowed=True)
            except Exception as e:  # one page failing should not hide the other
                log.warning("could not open the %s page: %s", label, e)
                continue
            html = str(soup.soup)
            (self._output_dir.resolve(PurePath(f"{label}.html"))).write_text(html, encoding="utf-8")
            for c in courses_in_html(html):
                if len(c.title) > len(merged.get(c.id, "")):
                    merged[c.id] = c.title
        self.found = [DashboardCourse(t, i) for i, t in sorted(merged.items(), key=lambda kv: kv[1].casefold())]


def discover_courses(cfg: Config, cookie_dir: Path, *, verbose: bool = False) -> list[DashboardCourse]:
    """The courses on the ILIAS dashboard ("Favoriten"), with their ref ids."""
    spec = CrawlSpec(name="discover", target="desktop", output_dir=cookie_dir, type=DISCOVER_TYPE)
    result, crawlers = run(cfg, [spec], verbose=verbose)
    crawler = crawlers.get("crawl:discover")
    found = getattr(crawler, "found", None)
    if result.failed or found is None:
        raise RuntimeError("Could not read the ILIAS dashboard (login failed?). Try again with --verbose.")
    return found


def match_course(title: str, found: list[DashboardCourse]) -> DashboardCourse | None:
    """Case-insensitive containment match; None when zero or several courses fit."""
    needle = title.casefold()
    hits = [c for c in found if needle in c.title.casefold()]
    if len(hits) == 1:
        return hits[0]
    exact = [c for c in hits if c.title.casefold() == needle]
    return exact[0] if len(exact) == 1 else None
