"""Signal: the company's own website, read with a real headless Chromium browser (Playwright).

Why a browser and not a plain HTTP call: most company sites today build their pages with
JavaScript, so the raw HTML often has no text, no job list and no pricing. The browser runs the
page the way a visitor sees it. Public pages only: if the site shows a login wall, a CAPTCHA or a
bot check, we stop and record that, and never try to get around it.
"""
from __future__ import annotations

import re

from app.signals.base import domain_of, normalise_url, result

BLOCK_HINTS = ("just a moment", "attention required", "access denied", "verify you are human",
               "captcha", "are you a robot", "request blocked", "403 forbidden")
LINK_KINDS = {
    "careers": re.compile(r"career|jobs|join[- ]us|we.?re hiring|open roles|work with us", re.I),
    "pricing": re.compile(r"pricing|plans", re.I),
    "customers": re.compile(r"customers|case.stud|testimonial", re.I),
    "blog": re.compile(r"blog|news|press", re.I),
    "contact": re.compile(r"contact|book a demo|request a demo|talk to sales|get a demo", re.I),
}
ATS_HOSTS = ("greenhouse.io", "lever.co", "ashbyhq.com", "workable.com", "smartrecruiters.com",
             "keka.com", "zohorecruit", "darwinbox", "myworkdayjobs.com", "bamboohr.com")
JOB_WORDS = re.compile(r"engineer|developer|manager|designer|analyst|intern|sales|marketing|"
                       r"operations|support|executive|lead|scientist|specialist|associate", re.I)

EXTRACT_JS = """
() => {
  const meta = n => (document.querySelector(`meta[name="${n}"]`) || document.querySelector(`meta[property="${n}"]`) || {}).content || null;
  const heads = [...document.querySelectorAll('h1,h2')].map(h => h.innerText.trim()).filter(Boolean).slice(0, 10);
  const links = [...document.querySelectorAll('a[href]')].map(a => ({t: (a.innerText || a.getAttribute('aria-label') || '').trim().slice(0, 80), h: a.href})).filter(l => l.h.startsWith('http'));
  const text = (document.body ? document.body.innerText : '').replace(/\\s+/g, ' ').trim();
  return {title: document.title, description: meta('description') || meta('og:description'),
          site_name: meta('og:site_name'), headings: heads, links: links.slice(0, 400), text: text.slice(0, 6000)};
}
"""


def launch_args() -> list[str]:
    # Kept small for a 512 MB free instance: one renderer, no zygote helper.
    return ["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu", "--no-zygote",
            "--renderer-process-limit=1", "--disable-extensions"]


def _classify_links(links: list[dict], site: str) -> dict:
    found: dict[str, str] = {}
    for link in links:
        label = f"{link.get('t', '')} {link.get('h', '')}"
        for kind, rx in LINK_KINDS.items():
            if kind not in found and rx.search(label):
                host = domain_of(link["h"])
                if host.endswith(site) or any(a in host for a in ATS_HOSTS):
                    found[kind] = link["h"]
    return found


def _count_jobs(page, url: str, timeout_ms: int) -> dict:
    page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
    page.wait_for_timeout(2500)
    info = page.evaluate(EXTRACT_JS)
    job_like = [link["t"] for link in info["links"]
                if link["t"] and len(link["t"]) < 80 and JOB_WORDS.search(link["t"])]
    seen, unique = set(), []
    for t in job_like:
        if t.lower() not in seen:
            seen.add(t.lower())
            unique.append(t)
    return {"careers_url": page.url, "job_like_links": len(unique), "sample_roles": unique[:8]}


def fetch(name: str, website: str | None, browser_path: str = "", timeout_s: float = 45) -> dict:
    src = "website_browser"
    url = normalise_url(website)
    if not url:
        return result(src, False, {}, "no website known for this company (add one in the Sheet)")
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return result(src, False, {"url": url}, "playwright is not installed")
    timeout_ms = int(timeout_s * 1000)
    try:
        with sync_playwright() as p:
            kwargs = {"headless": True, "args": launch_args()}
            if browser_path:
                kwargs["executable_path"] = browser_path
            browser = p.chromium.launch(**kwargs)
            try:
                ctx = browser.new_context(viewport={"width": 1280, "height": 900},
                                          locale="en-US", java_script_enabled=True)
                page = ctx.new_page()
                try:
                    resp = page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
                except Exception as exc:
                    # "acme.com" typed without a scheme: we try https first, then plain http.
                    typed_scheme = re.match(r"^https?://", (website or "").strip(), re.I)
                    if typed_scheme or "ERR_SSL" not in str(exc) and "ERR_CONNECTION" not in str(exc):
                        raise
                    url = "http://" + url[len("https://"):]
                    page.close()
                    page = ctx.new_page()
                    resp = page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
                try:
                    page.wait_for_load_state("networkidle", timeout=8000)
                except Exception:
                    pass  # busy sites never go fully idle; what has rendered is enough
                info = page.evaluate(EXTRACT_JS)
                status = resp.status if resp else None
                low = (info["title"] or "").lower() + " " + info["text"][:400].lower()
                if (status and status >= 400) or any(h in low for h in BLOCK_HINTS):
                    return result(src, False, {"url": url, "http_status": status, "title": info["title"]},
                                  "site showed a block page or bot check; not bypassed (public pages only)")
                site = domain_of(page.url)
                links = _classify_links(info["links"], site)
                years = [int(y) for y in re.findall(r"(?:©|copyright)\s*(?:\d{4}\s*[-–]\s*)?(20\d{2})",
                                                    info["text"], re.I)]
                data = {
                    "url": url,
                    "final_url": page.url,
                    "http_status": status,
                    "title": info["title"],
                    "description": info["description"],
                    "site_name": info["site_name"],
                    "headings": info["headings"],
                    "text_excerpt": info["text"][:1800],
                    "words_on_homepage": len(info["text"].split()),
                    "has_pages": {k: True for k in links},
                    "links": links,
                    "copyright_year": max(years) if years else None,
                }
                if "careers" in links:
                    try:
                        data["careers"] = _count_jobs(page, links["careers"], timeout_ms)
                    except Exception as exc:
                        data["careers"] = {"error": f"could not open careers page: {str(exc)[:120]}"}
                return result(src, True, data)
            finally:
                browser.close()
    except Exception as exc:
        return result(src, False, {"url": url}, f"browser could not load the site: {str(exc)[:240]}")


def guess_website(name: str) -> str | None:
    """Last resort when neither the Sheet nor Wikidata gives a site: try name.com.
    The judge is told the site was guessed, so it weighs it less."""
    slug = re.sub(r"[^a-z0-9]", "", name.lower())
    return f"https://{slug}.com" if slug else None

