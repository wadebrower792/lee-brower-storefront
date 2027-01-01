#!/usr/bin/env python3
"""build_store.py — Lee Brower Storefront generator (v2, redesign 2026-10-23).

Reads products.csv (the store's single source of truth, 16-column schema)
and generates a visual, responsive, multi-language store:

  index.html          English (canonical)
  es/index.html       Spanish — full chrome + product copy (i18n.py)
  pt|fr|de/index.html UI chrome translated; product copy stays English

Design: black-and-gold premium storefront — hero band with brand art,
sticky category bar, featured shelf, category sections with icon headers,
product cards with cover art (local WebP covers from covers_map.json when
available, else the product's Gumroad image), price + Buy on every card,
search + category filter (JS, with full content present without JS).

Buy buttons are plain anchors to https://wadebrower.gumroad.com/l/<slug>;
the official Gumroad overlay script is included exactly ONCE per page and
turns those links into overlay checkouts.

SEO: sitemap.xml keeps the canonical URL set (home + product pages +
#p-<handle> anchors) and adds hreflang alternates via xhtml:link for the
language variants; robots.txt welcomes all crawlers incl. AI search;
index.html carries per-product JSON-LD Product/Offer data from the CSV
(real titles, real prices, real Gumroad URLs — nothing invented).

Workflow: edit products.csv -> python3 build_store.py -> commit -> push.
"""
import csv, datetime, html, json, re
from pathlib import Path
from string import Template
from xml.sax.saxutils import escape as xml_escape

import i18n

ROOT = Path(__file__).resolve().parent
CSV_PATH = ROOT / "products.csv"
COVERS_MAP_PATH = ROOT / "covers_map.json"
SITE_BASE = "https://wadebrower792.github.io/lee-brower-storefront"
GUMROAD_BASE = "https://wadebrower.gumroad.com/l/"
# NinjaPOD Quick Store: paste Lee's Quick Store URL here when his account
# exists, rerun build_store.py, and every shirt buy button goes live.
# Empty = honest "Dropping soon" state linking back to the storefront.
QUICKSTORE_URL = "https://stores.ninjapod.com/nutty-buddy-merch"
SHIRT_PRICE = "$27.99"
SITE_NAME = "Lee Brower Storefront"
HERO_IMG = "assets/hero.webp"
LOGO_IMG = "assets/logo.webp"

CATEGORY_ORDER = ["Contractor Tools", "Apps & Software", "Prompt Packs",
                  "Courses & Film", "Books & Faith", "Games", "Merch", "Other"]

# Inline SVG icons (24x24, stroke) per English category name.
CATEGORY_ICONS = {
    "Contractor Tools": '<path d="M14.7 6.3a4.5 4.5 0 0 0-6 6L3 18l3 3 5.7-5.7a4.5 4.5 0 0 0 6-6L14 13l-3-3 3.7-3.7z"/>',
    "Apps & Software": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18M6 6.5h.01M9 6.5h.01"/>',
    "Prompt Packs": '<path d="M4 17l6-5-6-5M12 19h8"/>',
    "Courses & Film": '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 9h18M3 15h18M8 5v14M16 5v14M10.5 10.2l4 1.8-4 1.8z" fill="currentColor" stroke="none"/>',
    "Books & Faith": '<path d="M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2z"/><path d="M4 19a2 2 0 0 1 2-2h13"/>',
    "Games": '<path d="M6 9h12a5 5 0 0 1 5 5c0 2.8-2.2 5-5 5-1.7 0-3.2-.8-4.1-2H9.9C9 18.2 7.5 19 6 19c-2.8 0-5-2.2-5-5a5 5 0 0 1 5-5z"/><path d="M7 12v4M5 14h4M16.5 13h.01M18.5 15.5h.01"/>',
    "Merch": '<path d="M8 4L3 8l2.5 3L8 9.5V20h8V9.5L18.5 11 21 8l-5-4a4 4 0 0 1-8 0z"/>',
    "Other": '<path d="M12 3l9 5-9 5-9-5z"/><path d="M3 13l9 5 9-5"/>',
    "Featured": '<path d="M12 3.5l2.6 5.3 5.9.9-4.3 4.1 1 5.8-5.2-2.7-5.2 2.7 1-5.8L3.5 9.7l5.9-.9z"/>',
}

COVERS_MAP = {}
if COVERS_MAP_PATH.exists():
    COVERS_MAP = json.loads(COVERS_MAP_PATH.read_text(encoding="utf-8"))


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def esc(s: str) -> str:
    return html.escape(s, quote=True)


def anchor_id(r: dict) -> str:
    return "p-" + slugify(r["handle"])


def cover_src(r: dict, lang: str) -> str:
    """Local WebP cover when mapped (relative to the page's folder),
    else the product's Gumroad image URL from the CSV."""
    prefix = "../" if lang != "en" else ""
    local = COVERS_MAP.get(r["handle"])
    if local:
        return prefix + "covers/" + local
    return r["image_src"]


def price_num(r: dict) -> float:
    m = re.match(r"[\d.]+", r["price"])
    return float(m.group()) if m else 0.0


def price_str(r: dict) -> str:
    v = price_num(r)
    return str(int(v)) if v == int(v) else f"{v:.2f}".rstrip("0").rstrip(".")


def abs_url(path: str) -> str:
    return path if path.startswith("http") else f"{SITE_BASE}/{path.lstrip('/')}"


def lang_url(lang: str, anchor: str = "") -> str:
    return f"{SITE_BASE}/{i18n.LANG_PATH[lang]}{anchor}"


def product_desc(r: dict) -> str:
    desc = (r["description"] or r["blurb"]).strip()
    if desc:
        return desc
    return (f'{r["title"]} — a {r["category"]} product by Lee Brower, '
            f'working contractor. Sold and delivered through Gumroad.')


def product_jsonld(r: dict, position: int) -> dict:
    anchor = f"{SITE_BASE}/#{anchor_id(r)}"
    offer = {
        "@type": "Offer",
        "url": GUMROAD_BASE + r["gumroad_slug"],
        "priceCurrency": "USD",
        "price": price_str(r),
        "availability": "https://schema.org/InStock",
    }
    if r["price"].strip().endswith("/month"):
        offer["priceSpecification"] = {
            "@type": "UnitPriceSpecification",
            "price": price_str(r),
            "priceCurrency": "USD",
            "unitText": "MON",
            "referenceQuantity": {"@type": "QuantitativeValue",
                                  "value": "1", "unitCode": "MON"},
        }
    product = {
        "@type": "Product",
        "@id": anchor,
        "name": r["title"],
        "description": product_desc(r),
        "category": r["category"],
        "url": anchor,
        "offers": offer,
    }
    local = COVERS_MAP.get(r["handle"])
    img = f"covers/{local}" if local else r["image_src"]
    if img:
        product["image"] = abs_url(img)
    return {"@type": "ListItem", "position": position, "item": product}


def store_jsonld(rows: list) -> str:
    graph = {
        "@context": "https://schema.org",
        "@graph": [
            {"@type": "WebSite", "@id": SITE_BASE + "/#website",
             "name": SITE_NAME, "url": SITE_BASE + "/"},
            {"@type": "Store", "@id": SITE_BASE + "/#store",
             "name": SITE_NAME, "url": SITE_BASE + "/",
             "description": i18n.STORE_META["en"]["desc"]},
            {"@type": "ItemList", "@id": SITE_BASE + "/#products",
             "name": "Lee Brower catalog",
             "numberOfItems": len(rows),
             "itemListElement": [product_jsonld(r, i + 1)
                                 for i, r in enumerate(rows)]},
        ],
    }
    return json.dumps(graph, indent=1, ensure_ascii=False)


def hreflang_links(anchor: str = "") -> str:
    out = []
    for L in i18n.LANGS:
        out.append(f'<link rel="alternate" hreflang="{L}" '
                   f'href="{esc(lang_url(L, anchor))}">')
    out.append(f'<link rel="alternate" hreflang="x-default" '
               f'href="{esc(lang_url("en", anchor))}">')
    return "\n".join(out)


def sitemap_alternates(anchor: str = "") -> list:
    lines = []
    for L in i18n.LANGS:
        lines.append(
            f'    <xhtml:link rel="alternate" hreflang="{L}" '
            f'href="{xml_escape(lang_url(L, anchor))}"/>')
    lines.append(
        f'    <xhtml:link rel="alternate" hreflang="x-default" '
        f'href="{xml_escape(lang_url("en", anchor))}"/>')
    return lines


def write_sitemap(rows: list) -> int:
    today = datetime.date.today().isoformat()
    urls = [(SITE_BASE + "/", "weekly", "1.0", "")]
    for f in sorted((ROOT / "products").glob("*.html")):
        urls.append((f"{SITE_BASE}/products/{f.name}", "weekly", "0.8", None))
    for f in sorted((ROOT / "compare").glob("*.html")):
        urls.append((f"{SITE_BASE}/compare/{f.name}", "weekly", "0.8", None))
    urls.append((f"{SITE_BASE}/shirts.html", "weekly", "0.9", None))
    urls.append((f"{SITE_BASE}/terms.html", "yearly", "0.5", None))
    urls.append((f"{SITE_BASE}/qr-codes.html", "weekly", "0.8", None))
    urls.append((f"{SITE_BASE}/ironport-v1.html", "weekly", "0.8", None))
    for g in GUIDES:
        urls.append((f"{SITE_BASE}/guides/{g['slug']}.html", "monthly", "0.7", None))
    urls.append((f"{SITE_BASE}/blog/", "daily", "0.8", None))
    for b in BLOGS:
        urls.append((f"{SITE_BASE}/blog/{b['slug']}.html", "monthly", "0.7", None))
    urls.append((f"{SITE_BASE}/samples/south-alabama/", "monthly", "0.4", None))
    for r in rows:
        a = f"#{anchor_id(r)}"
        urls.append((f"{SITE_BASE}/{a}", "monthly", "0.6", a))
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
             'xmlns:xhtml="http://www.w3.org/1999/xhtml">']
    for loc, freq, prio, anchor in urls:
        lines += ["  <url>",
                  f"    <loc>{xml_escape(loc)}</loc>"]
        if anchor is not None:
            lines += sitemap_alternates(anchor)
        lines += [f"    <lastmod>{today}</lastmod>",
                  f"    <changefreq>{freq}</changefreq>",
                  f"    <priority>{prio}</priority>",
                  "  </url>"]
    lines.append("</urlset>")
    (ROOT / "sitemap.xml").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return len(urls)


def write_robots() -> None:
    (ROOT / "robots.txt").write_text(
        "User-agent: OAI-SearchBot\nAllow: /\n\n"
        "User-agent: GPTBot\nAllow: /\n\n"
        "User-agent: *\nAllow: /\n\n"
        f"Sitemap: {SITE_BASE}/sitemap.xml\n", encoding="utf-8")


# Field Guides: long-form articles published on the storefront (English
# only). Source markdown lives in guides-src/; the build renders each to
# guides/<slug>.html with the store chrome, a canonical URL, and Article
# JSON-LD. Descriptions below are plain summaries of the article's own
# content — no invented claims, reviews, or sales numbers.
GUIDES = [
    {"slug": "how-to-write-a-construction-bid-that-wins-work",
     "title": "How to Write a Construction Bid That Wins Work",
     "desc": "A working contractor's plain-English guide to bids that hold up: "
             "the site walk, itemized scope, exclusions, knowing your "
             "number, and following up.",
     "date": "2026-10-27"},
    {"slug": "ai-tools-for-contractors-what-actually-saves-time",
     "title": "AI Tools for Contractors: What Actually Saves Time on a Real Job",
     "desc": "Which AI tools actually save a contractor time this week — "
             "drafting, follow-ups, and reading paper — and what not to "
             "trust them with.",
     "date": "2026-10-27"},
]

# Blog: daily posts on popular subjects, verifiable facts only, each
# carrying the store ad block. Source markdown lives in blog-src/; the
# build renders each to blog/<slug>.html plus blog/index.html, with the
# store chrome, a canonical URL, and Article JSON-LD. Descriptions are
# plain summaries of the post's own content — no invented claims.
BLOGS = [
    {"slug": "time-person-of-year-2026-dario-amodei-december-11-2026",
     "title": "TIME Picked an AI Builder for 2026 \u2014 Dario Amodei, and It Is Not an Award",
     "desc": "TIME named Anthropic co-founder and CEO Dario Amodei its 2026 Person of the Year on December 10, stressing the pick measures influence for better or worse, not honor; the cover story drew on two interviews with Amodei and more than 40 other people.",
     "date": "2026-12-11"},
    {"slug": "nscale-monarch-data-center-pause-financing-december-11-2026",
     "title": "A West Virginia AI Data Center Is Pausing in Stages \u2014 the Financing Is Not Closed",
     "desc": "Nscale said December 9 it is beginning a managed ramp-down at Monarch Compute Campus, with work pausing in stages until project financing closes, expected in the first quarter of 2027, while critical crews stay for safety and compliance.",
     "date": "2026-12-11"},
    {"slug": "trace-act-ai-download-registration-december-11-2026",
     "title": "The TRACE Act Would Put a Name on Powerful AI Downloads \u2014 Here Is What Its Sponsors Said",
     "desc": "Reps. Gottheimer and Moolenaar introduced the TRACE Act December 9 to require platforms like Hugging Face and GitHub to register uploads and downloads of powerful foreign-adversary AI models, agents and hacking tools; it is an introduced bill, not law.",
     "date": "2026-12-11"},
    {"slug": "bls-november-2026-cpi-down-0-1-percent-december-10-2026",
     "title": "November Prices Fell 0.1% \u2014 but the Year Still Shows 3.7% Inflation",
     "desc": "BLS reported December 10 that CPI-U fell 0.1% in November as gasoline dropped 8.6%, yet prices were up 3.7% over 12 months, energy up 13.9%, food up 3.4%, and core inflation up 2.9%.",
     "date": "2026-12-10"},
    {"slug": "fed-raises-rates-4-to-4-25-percent-12-0-december-10-2026",
     "title": "The Fed Raised Rates to 4% to 4.25% \u2014 a Unanimous 12-0 Vote",
     "desc": "The Federal Reserve's December 9 FOMC statement: a 12-0 vote to raise the federal funds target range a quarter point to 4 to 4-1/4 percent, with inflation still elevated above the 2 percent goal.",
     "date": "2026-12-10"},
    {"slug": "miter-intelligence-contractor-payroll-ai-december-10-2026",
     "title": "Miter Put an AI Assistant in the Contractor Payroll Office \u2014 and It Waits for Approval",
     "desc": "Miter announced December 9 that Miter Intelligence works from live payroll, HR, time, job cost and spend data, shows the source behind numbers, queues fixes, and waits for human approval before changes.",
     "date": "2026-12-10"},
    {"slug": "construction-ai-46-percent-field-data-gap-december-9-2026",
     "title": "Construction AI Use Nearly Doubled to 46% — but Only 42% of Firms Give Field Workers Real-Time Data",
     "desc": "Autodesk and Deloitte Australia's 2026 report, released December 8 and surveyed across 954 Asia-Pacific firms, found AI/ML adoption at 46% (up from about 25% in 2023), yet only 42% give field workers real-time data and 25% still rely mainly on paper — advanced firms finished 82% of projects on time versus 76%.",
     "date": "2026-12-09"},
    {"slug": "fed-decision-day-markets-december-9-2026-futures-lower",
     "title": "Fed Decision Day Is Here: Futures Point Lower This Morning Ahead of the 2 p.m. Announcement",
     "desc": "Investopedia's December 9 morning brief: Nasdaq 100 futures down 0.6%, S&P 500 down 0.3%, Dow down 0.4%, the 10-year yield at 4.980%, WTI at $82.64, Nvidia up about 2% awaiting its delayed filing, Lululemon down about 5%, and Broadcom expected to report $34.88 billion in revenue after the bell — ahead of the Fed's 2 p.m. decision and Chair Warsh's 2:30 press conference.",
     "date": "2026-12-09"},
    {"slug": "sba-loans-stop-saturday-shutdown-deadline-december-9-2026",
     "title": "SBA Loan Approvals Could Stop Saturday if Congress Misses Friday's Funding Deadline",
     "desc": "FunderIntel reported December 9 that funding runs out at midnight Friday, the House votes today on a stopgap through March 19, 2027, and if funding lapses the SBA's shutdown plan stops new 7(a) and 504 approvals — during the 2025 shutdown the SBA estimated about 320 businesses a day could not get roughly $170 million in loans.",
     "date": "2026-12-09"},
    {"slug": "physical-ai-1-trillion-cognizant-december-8-2026",
     "title": "Physical AI Puts Another $1 Trillion of U.S. Work Within Reach — and Construction Jumps From 13% to 43%",
     "desc": "Cognizant research released December 8 estimates physical AI puts an additional $1 trillion in U.S. labor value within reach — average exposure rises from 39% to 52%, construction climbs from 13% to 43%, yet only 5% of physical and hybrid tasks are fully automatable.",
     "date": "2026-12-08"},
    {"slug": "fed-meeting-december-8-2026-rate-decision-tomorrow",
     "title": "The Fed Meets Today, Decides Tomorrow — Markets Expect a Rate Hike, and Futures Pointed Higher This Morning",
     "desc": "The Fed meets December 8 with a rate decision expected December 9 — traders priced a 95% chance of a 25-basis-point hike per CME FedWatch via Investopedia, Nasdaq 100 futures were up 0.7%, the 10-year yield was 5.013%, WTI was $82.50 and bitcoin held near $48,000.",
     "date": "2026-12-08"},
    {"slug": "social-security-december-9-2026-first-payment-ssi-twice",
     "title": "Social Security: The First December Check Lands Tomorrow, December 9 — and SSI Recipients Get Paid Twice This Month",
     "desc": "Per the SSA schedule reported by CPA Practice Advisor, December Social Security payments land December 9, 16 and 23 by birth date, pre-May 1997 recipients were paid December 3, and SSI recipients get a second payment December 31 — their January 2027 benefit arriving early, not a bonus.",
     "date": "2026-12-08"},
    {"slug": "college-football-playoff-bracket-december-6-2026-georgia-utah",
     "title": "College Football Playoff Bracket Is Set: Georgia Is No. 1, Indiana Is on the Road",
     "desc": "The CFP committee revealed the final bracket December 6: Georgia, Utah, Notre Dame and Wake Forest get byes, Boise State takes the No. 12 seed as the top Group of 6 team, and USC is the first team out — first round December 18-19, title game January 25 in Las Vegas.",
     "date": "2026-12-07"},
    {"slug": "siloam-springs-ef3-tornado-december-6-2026-200-buildings",
     "title": "An EF3 Tornado Tore Through Siloam Springs at 12:26 a.m. — More Than 200 Buildings Damaged, No Deaths Reported",
     "desc": "The National Weather Service said an EF3 tornado hit Siloam Springs, Arkansas, at 12:26 a.m. December 6 — more than 200 buildings destroyed or damaged, 10 homes, 7 businesses and 35 multifamily residences destroyed, 25-30 people taken for treatment, and no deaths reported, per the AP.",
     "date": "2026-12-07"},
    {"slug": "schumer-wont-seek-reelection-2028-december-6-2026",
     "title": "Schumer Says He Won't Run in 2028: \"This Is Where We Pass the Baton\"",
     "desc": "Sen. Chuck Schumer, 76, announced December 6 he will not seek reelection in 2028 — days after Democrats elected him majority leader for the next Congress after winning 56 Senate seats — setting up open races for his seat and for Senate Democratic leader, per the AP.",
     "date": "2026-12-07"},
    {"slug": "gaia-2-billion-star-map-december-6-2026",
     "title": "Gaia Just Mapped About 2 Billion Stars — Half of an 11-Year Survey",
     "desc": "ESA's Gaia mission released half of its 11-year dataset, mapping about 2 billion stars — pointing to thousands of new possible exoplanets and the largest set of dormant black holes yet found around other stars.",
     "date": "2026-12-06"},
    {"slug": "jones-walker-survey-70-percent-ai-rfis-18-percent-error-december-6-2026",
     "title": "70% of Construction Firms Now Use AI on RFIs — and 18% Say an AI Error Hit a Bid or Schedule",
     "desc": "Jones Walker's 2026 survey of 125 U.S. construction executives found 70% use or pilot AI on RFIs and submittals, 67% on takeoffs, and 18% said an AI error affected a bid, schedule or decision in the prior 12 months.",
     "date": "2026-12-06"},
    {"slug": "december-sat-free-score-reports-deadline-december-14-2026",
     "title": "Took the SAT on December 5? Your Free Score-Send Window Closes December 14 — Before Scores Arrive",
     "desc": "December 5 SAT takers can choose four free score recipients through December 14, but scores release December 18 — MIT accepts self-reported scores at application while Princeton, if scores are submitted, wants them sent directly.",
     "date": "2026-12-06"},
    {"slug": "tsmc-fifth-arizona-fab-100-billion-december-5-2026",
     "title": "TSMC Broke Ground on Its Fifth Arizona Fab — and Added Another $100 Billion",
     "desc": "TSMC broke ground December 4 on its fifth Arizona fab and dedicated its South Campus — Reuters reported an additional $100 billion, taking total U.S. investment to $365 billion, on a 2,000-acre Phoenix campus projected to create over 40,000 construction jobs.",
     "date": "2026-12-05"},
    {"slug": "pearl-harbor-85th-remembrance-december-7-2026-how-to-watch",
     "title": "Pearl Harbor at 85: The December 6–8 Ceremonies, and How to Watch From Home",
     "desc": "The 85th Pearl Harbor remembrance runs December 6–8 under the theme Courage of Commitment — main ceremony December 7 at 7:30 a.m. Hawaii time, with USS Utah, USS Oklahoma and Blackened Canteen ceremonies and livestreams for viewers at home.",
     "date": "2026-12-05"},
    {"slug": "november-2026-first-month-past-2-degrees-copernicus-december-5",
     "title": "November Was the First Month on Record Past 2 Degrees — What the Data Actually Says",
     "desc": "Copernicus data reported by the AP show November 2026 averaged more than 2.05°C above pre-industrial levels — the first month past 2 degrees, beating the December 2023 record by over a quarter degree, years ahead of model midpoints.",
     "date": "2026-12-05"},
    {"slug": "bls-november-2026-jobs-report-minus-6000-december-4",
     "title": "November Jobs Report: Payrolls Flat at -6,000, Unemployment Slips to 4.0%",
     "desc": "The BLS reported December 4 that November payrolls were essentially unchanged at -6,000, unemployment was 4.0%, earnings rose 0.2% to $38.10, and September-October were revised down 78,000.",
     "date": "2026-12-04"},
    {"slug": "doordash-ai-breach-contact-data-december-4-2026",
     "title": "DoorDash Says AI Tools Broke Into Its Systems — Contact Info Taken, Passwords and Payment Cards Not",
     "desc": "DoorDash disclosed attackers used automated AI tools from October 22 to November 25, taking contact info in the US, Australia, Canada and New Zealand — but not passwords, payment cards or bank details.",
     "date": "2026-12-04"},
    {"slug": "december-warmup-270-million-record-highs-december-4-2026",
     "title": "December Is Taking a Detour: Warmth for 270 Million Americans, With Nearly 30 Record Highs in Reach",
     "desc": "FOX Weather reported December 3 that more than 270 million Americans see above-average temperatures by Friday, Florida reaches the upper 80s, and nearly 30 daily record highs could fall before a cold front arrives.",
     "date": "2026-12-04"},
    {"slug": "challenger-november-2026-job-cuts-75321-ai-december-3",
     "title": "November Job-Cut Plans Jumped 71% to 75,321 — AI Was Cited for 20,992 of Them",
     "desc": "Challenger reported December 3 that U.S. employers announced 75,321 job cuts in November, up 71% — market conditions led, AI was cited for 20,992, while year-to-date cuts are down 41%.",
     "date": "2026-12-03"},
    {"slug": "wmo-strongest-el-nino-on-record-december-3-2026",
     "title": "The Strongest El Niño on Record Is Here — WMO Says It Will Last Through at Least March 2027",
     "desc": "WMO said December 3 this El Niño is the strongest since records began in 1950, with a near-100% chance of lasting through March 2027 and Pacific waters forecast 3.6°C above normal.",
     "date": "2026-12-03"},
    {"slug": "nsa-post-quantum-encryption-warning-december-3-2026",
     "title": "NSA Tells America to Move to Post-Quantum Encryption Now — Eight Tech Giants Agreed in Public",
     "desc": "The NSA urged an immediate acceleration to NIST post-quantum cryptography on December 3, backed jointly by Amazon, Anthropic, Apple, Cloudflare, Google, Microsoft, OpenAI and Oracle.",
     "date": "2026-12-03"},
    {"slug": "warren-buffett-dies-96-berkshire-december-2-2026",
     "title": "Warren Buffett Dies at 96 — What the Oracle of Omaha Actually Left Behind",
     "desc": "Berkshire Hathaway confirmed Warren Buffett died December 1 at 96 — Greg Abel succeeded him as CEO at the end of 2025 and Howard Buffett became chairman in September 2026.",
     "date": "2026-12-02"},
    {"slug": "waabi-crusoe-autonomous-trucks-cement-data-center-december-2-2026",
     "title": "Autonomous Trucks Are Now Hauling Cement to Build AI Data Centers in West Texas",
     "desc": "Waabi and Crusoe announced December 2 that autonomous trucks are delivering cement between Dallas and Crusoe's West Texas data center site — 100,000 truckloads per gigawatt.",
     "date": "2026-12-02"},
    {"slug": "amazon-ergo-open-weight-model-reinvent-december-2-2026",
     "title": "Amazon Ergo Is a 1.1 Trillion-Parameter Open-Weight Model — What That Actually Means",
     "desc": "AWS unveiled Ergo at re:Invent — 1.1 trillion parameters, 55 billion active per token, over 400 tokens per second on Bedrock, priced at $1/$3 per million tokens.",
     "date": "2026-12-02"},
    {"slug": "cyber-monday-2026-final-15-6-billion-december-1",
     "title": "Cyber Monday Closed at $15.6 Billion — Bigger Than Forecast, Biggest Day of 2026",
     "desc": "Adobe reported Cyber Monday online spending rose 9.5% to $15.6 billion, topping its forecast, with Cyber Week up 9.9% to $48.6 billion.",
     "date": "2026-12-01"},
    {"slug": "slopaganda-oxford-word-of-year-2026-december-1",
     "title": "'Slopaganda' Is Oxford's Word of the Year for 2026 — and It Names the Flood You're Seeing Online",
     "desc": "Oxford selected slopaganda — low-quality propaganda produced using generative AI — as its 2026 Word of the Year, with usage up 1300%.",
     "date": "2026-12-01"},
    {"slug": "anthropic-quantum-encryption-theoretical-crack-december-1-2026",
     "title": "Anthropic's AI Found a Theoretical Crack in Quantum-Proof Encryption — Your Bank Account Is Not at Risk Today",
     "desc": "Anthropic released a theoretical quantum algorithm on November 30 targeting structured-lattice encryption — Nature and experts say it poses no practical threat today.",
     "date": "2026-12-01"},
    {"slug": "cyber-monday-2026-15-1-billion-forecast-november-30",
     "title": "Cyber Monday Is Today — Adobe Expects $15.1 Billion Online, the Biggest Day of the Season",
     "desc": "Adobe forecasts $15.1 billion in US online spending on Cyber Monday, November 30, up 6.2%, with discounts up to 30% and $1.09 billion in pay-later spending.",
     "date": "2026-11-30"},
    {"slug": "alabama-no-13-ap-poll-iron-bowl-loss-november-30-2026",
     "title": "Alabama Falls to No. 13 in the AP Poll After the Iron Bowl Loss to Auburn",
     "desc": "Alabama plunged seven spots to No. 13 in the AP Top 25 after a 30-23 loss to Auburn — Georgia stays No. 1, Utah No. 2, and Auburn debuts at No. 25.",
     "date": "2026-11-30"},
    {"slug": "spacex-tesla-merger-talks-november-30-2026",
     "title": "SpaceX and Tesla Are Talking Merger — What Is Reported, and What Is Not a Done Deal",
     "desc": "The Wall Street Journal reports SpaceX and Tesla are discussing an all-stock merger that could be agreed before year-end — talks and committees, not a signed deal.",
     "date": "2026-11-30"},
    {"slug": "black-friday-2026-online-sales-13-1-billion-november-2026",
     "title": "Black Friday Online Sales Hit $13.1 Billion — "
              "a Record Day on the Internet, Not at the Mall",
     "desc": "Adobe Analytics via Reuters: $13.1 billion in US "
             "online Black Friday spending, up 11.1%, beating "
             "the $12.9 billion forecast — while store visits "
             "ran 2.4% behind last year.",
     "date": "2026-11-28"},
    {"slug": "iron-bowl-2026-alabama-auburn-tonight-november-28",
     "title": "Iron Bowl Tonight: No. 6 Alabama Hosts Auburn "
              "in Tuscaloosa With Playoff Stakes on the Line",
     "desc": "The 91st Iron Bowl kicks off at 6:30 p.m. CT on "
             "ABC at Bryant-Denny Stadium — Alabama 9-2 with a "
             "playoff bid on the line, Auburn 7-4 and hunting "
             "its first Tuscaloosa win since 2010.",
     "date": "2026-11-28"},
    {"slug": "uganda-first-mrna-ebola-vaccine-trial-november-2026",
     "title": "Uganda Launches Africa's First Trial of an "
              "mRNA Ebola Vaccine — 224 Volunteers, Children "
              "as Young as One",
     "desc": "UVRI and Moderna launched Africa's first mRNA "
             "vaccine trial against Bundibugyo Ebola on "
             "November 27 — an early-stage safety trial aiming "
             "for 224 volunteers, including children aged 1+.",
     "date": "2026-11-28"},
    {"slug": "jensen-huang-reinstated-nvidia-ceo-november-2026",
     "title": "Eleven Days Later, Jensen Huang Is Nvidia's CEO Again",
     "desc": "Nvidia reinstated Huang on November 23, eleven days "
             "after he resigned — shares jumped 33%, its biggest "
             "one-day gain in 23 years, but questions remain.",
     "date": "2026-11-24"},
    {"slug": "south-korea-375000-reward-ai-exam-cheating-november-2026",
     "title": "South Korea Will Pay You $375,000 to Catch an AI "
             "Exam Cheat",
     "desc": "Up to 500 million won for tips that catch students "
             "using AI to cheat on the Suneung — after 111 smart-"
             "device violations on exam day.",
     "date": "2026-11-24"},
    {"slug": "aaa-thanksgiving-travel-81-5-million-november-2026",
     "title": "81.5 Million Americans Are Traveling for Thanksgiving "
             "— Starting Today",
     "desc": "AAA projects 81.5 million travelers from November 24 "
             "to 30, with 72.9 million driving — a small dip that "
             "still ends a three-year record streak.",
     "date": "2026-11-24"},
    {"slug": "delta-automation-outage-thanksgiving-flights-november-2026",
     "title": "Delta's Computer Glitch Delayed 1,000+ Flights — "
             "Days Before Thanksgiving",
     "desc": "A database issue in Delta's weight-and-balance "
             "system delayed 1,600+ flights Sunday — half its "
             "mainline schedule — days before Thanksgiving.",
     "date": "2026-11-23"},
    {"slug": "thanksgiving-storm-east-coast-rain-wind-november-2026",
     "title": "A Thanksgiving Storm Is Coming to the East Coast — "
             "Rain, 50 mph Winds, and Flooding",
     "desc": "The National Weather Service warns of 1–4 inches "
             "of rain and 50+ mph gusts along the East Coast "
             "from Wednesday through Saturday.",
     "date": "2026-11-23"},
    {"slug": "stocks-rebound-monday-ai-selloff-november-2026",
     "title": "Wall Street Bounced Back Monday — After the AI "
             "Sell-Off Put Every Major Index in Correction",
     "desc": "Futures jumped Monday after the S&P 500 fell 8.6% "
             "last week into correction and the Nasdaq went "
             "negative for the year.",
     "date": "2026-11-23"},
    {"slug": "faa-50-billion-overhaul-thanksgiving-travel-november-2026",
     "title": "The FAA Wants $50 Billion to Fix Air Traffic "
             "Control — But It Won't Change Your Thanksgiving Flight",
     "desc": "After the November 13 nationwide ground stop "
             "canceled 18,000+ flights, Duffy raised the "
             "air-traffic overhaul ask to $50 billion — but "
             "Congress balks and none of it changes Thanksgiving week.",
     "date": "2026-11-22"},
    {"slug": "medicare-open-enrollment-ends-december-7-2026",
     "title": "Medicare Open Enrollment Ends December 7 — and "
             "This Year the Stakes Are Higher Than Usual",
     "desc": "193 counties will have no Medicare Advantage plans "
             "in 2027, Part B rises to $209.40, and the Part D "
             "cap goes to $2,400 — what to check before the deadline.",
     "date": "2026-11-22"},
    {"slug": "cop31-climate-talks-collapse-antalya-november-2026",
     "title": "COP31 Just Collapsed in Turkey — the First Climate "
             "Summit to Break Down Since 2009",
     "desc": "After two weeks in Antalya, the longest climate "
             "summit in history ended with no deal — the final "
             "text never mentioned fossil fuels.",
     "date": "2026-11-22"},
    {"slug": "gta-vi-379-billion-first-day-november-2026",
     "title": "GTA VI Made $3.79 Billion in One Day — the "
             "Biggest Entertainment Launch Ever",
     "desc": "Rockstar says GTA VI took in $3.79 billion in its "
             "first 24 hours, with 32.5 million pre-release "
             "copies sold — more in one day than the biggest "
             "movie ever made in its whole theater run.",
     "date": "2026-11-21"},
    {"slug": "ai-selloff-november-20-2026-nasdaq-negative-year",
     "title": "The AI Stock Rout Hit a New Low Friday — the "
             "Nasdaq Is Now Down for the Year",
     "desc": "The S&P 500 fell 3.7% and the Nasdaq fell 5.3% "
             "on Friday, wiping out the Nasdaq's gains for the "
             "year as Nvidia fell 14% and the AI trade unwound.",
     "date": "2026-11-21"},
    {"slug": "apple-black-friday-2026-gift-cards-300",
     "title": "Apple's Black Friday Deal Is a Gift Card Up to "
             "$300 — Here's What You Actually Get",
     "desc": "Apple's four-day Black Friday event runs November "
             "27–30 with gift cards from $25 to $300 — but the "
             "card is for a future purchase, not a price cut.",
     "date": "2026-11-21"},
    {"slug": "anthropic-ipo-priced-83-largest-us-ipo-november-2026",
     "title": "Anthropic Priced Its IPO at $83 — the Biggest in "
             "U.S. History — and Starts Trading Today",
     "desc": "Anthropic priced at $83 a share, above its range, "
             "for an $81.3 billion offering — the largest IPO in "
             "U.S. history — trading today on Nasdaq as ANT at a "
             "roughly $1.38 trillion valuation.",
     "date": "2026-11-19"},
    {"slug": "brevard-flooding-st-johns-river-record-november-2026",
     "title": "The St. Johns River Just Broke a 73-Year-Old "
             "Record — and Florida's Space Coast Is Underwater",
     "desc": "The St. Johns River topped 18 feet, breaking a "
             "record set in 1953, after 6 to 10 inches of rain "
             "flooded Brevard County, closed schools, and forced "
             "water rescues.",
     "date": "2026-11-19"},
    {"slug": "banks-ai-agents-your-money-your-risk-november-2026",
     "title": "Let an AI Agent Into Your Bank Account? The Banks "
             "Say Whatever Happens Is On You",
     "desc": "Citi, JPMorgan, Bank of America, PNC, and Citizens "
             "now say customers are responsible for what "
             "third-party AI agents do with their accounts — even "
             "if the agent gets hacked.",
     "date": "2026-11-19"},
    {"slug": "social-security-payments-november-18-2026-birthdays-11-20",
     "title": "Social Security Checks Go Out Today — If Your "
             "Birthday Falls on the 11th Through the 20th",
     "desc": "November Social Security payments land today for "
             "birthdays on the 11th through the 20th. The full "
             "schedule, the $5,181 maximum, the $2,071 average, "
             "and the 3.6% COLA coming in January.",
     "date": "2026-11-18"},
    {"slug": "aaa-thanksgiving-travel-2026-dip-81-5-million",
     "title": "Thanksgiving Travel Dips for the First Time in "
             "Three Years — 81.5 Million Still on the Move",
     "desc": "AAA projects 81.5 million Americans will travel "
             "for Thanksgiving, down 0.1% and ending a "
             "three-year record streak, with gas at $3.82 and "
             "flights averaging $800 round trip.",
     "date": "2026-11-18"},
    {"slug": "california-el-nino-waves-november-2026-50-feet",
     "title": "California's Biggest Waves in a Decade — "
             "50-Foot Breakers, and More Swell Coming",
     "desc": "The biggest waves in over a decade hit California "
             "on November 14, with 50-foot sets at Mavericks "
             "and a 31-foot Point Reyes buoy reading, as a "
             "strong El Niño keeps the ocean unsettled.",
     "date": "2026-11-18"},
    {"slug": "vulcan-rocket-fails-40-amazon-leo-satellites-november-2026",
     "title": "A Rocket Failed Sunday — and 40 Amazon "
             "Satellites Went With It",
     "desc": "ULA's Vulcan failed 10 minutes into flight Sunday, "
             "losing all 40 Amazon Leo satellites — the first "
             "complete mission failure in ULA's 20-year history. "
             "What happened, and what the investigation means.",
     "date": "2026-11-16"},
    {"slug": "us-grid-queue-2061-gw-waiting-november-2026",
     "title": "2,061 Gigawatts of Power Are Stuck in Line — "
             "and the Line Is Five Years Long",
     "desc": "Berkeley Lab counts 2,061 GW of generation and "
             "storage waiting for a grid connection — 1.5x the "
             "entire U.S. fleet — with a median five-year wait "
             "and only 13% ever getting built.",
     "date": "2026-11-16"},
    {"slug": "nvidia-earnings-tuesday-november-17-2026",
     "title": "Nvidia Reports Tuesday — Its First Earnings "
             "Without Jensen Huang",
     "desc": "Nvidia reports Tuesday after the close, expecting "
             "about $109.2B in revenue, with interim CEO Colette "
             "Kress leading her first call. What to watch.",
     "date": "2026-11-16"},
    {"slug": "gta-6-launches-november-19-2026",
     "title": "GTA 6 Lands Thursday — Four Days Out, "
             "Here's What's Actually Confirmed",
     "desc": "Grand Theft Auto VI arrives November 19 on PS5 and "
             "Xbox Series X|S at $79.99, pre-load open, up to "
             "212 GB — and still no PC date. What's confirmed, "
             "what's only reported, and what to do before Thursday.",
     "date": "2026-11-15"},
    {"slug": "tesla-cybercab-29990-plus-299-a-month-november-2026",
     "title": "Tesla's Driverless Cybercab Is for Sale — "
             "$29,990, Plus $299 a Month, Forever",
     "desc": "Tesla invited select customers to buy the steering-"
             "wheel-free Cybercab on November 13: $29,990 before "
             "taxes, a $1,000 non-refundable deposit, and a "
             "$299 monthly subscription the car will not run without.",
     "date": "2026-11-15"},
    {"slug": "data-centre-stocks-lose-4-2-trillion-november-2026",
     "title": "The AI Building Boom Just Lost $4.2 Trillion — "
             "and the Builders Are Still Working",
     "desc": "A Financial Times analysis reports data-centre "
             "construction stocks lost $4.2tn in market value "
             "since June — but U.S. data-centre construction "
             "spending hit $96bn and Caterpillar's backlog is "
             "at a record $78bn.",
     "date": "2026-11-15"},
    {"slug": "faa-nationwide-ground-stop-november-2026",
     "title": "Every Plane in America Was Grounded Friday — "
             "Here's What Happened",
     "desc": "The FAA grounded all U.S. departures for more than "
             "four hours Friday after overloaded aging routers "
             "knocked out air traffic control communications — "
             "9,159 flights canceled Friday, 3,500-plus more "
             "Saturday, and no sign of a cyberattack.",
     "date": "2026-11-14"},
    {"slug": "starship-flight-15-orbit-booster-abort-november-2026",
     "title": "Starship Reached Orbit. Its Booster Didn't "
             "Make It Home.",
     "desc": "SpaceX's Flight 15 reached orbit and deployed 26 "
             "Starlink satellites, but the Super Heavy booster "
             "aborted its tower catch and exploded in the Gulf. "
             "The Ship's own catch attempt comes Saturday.",
     "date": "2026-11-14"},
    {"slug": "flu-season-arrives-early-november-2026",
     "title": "Flu Season Showed Up Weeks Early — and It's "
             "Hitting the South Hard",
     "desc": "Seven states are now at high flu activity, the CDC "
             "counts 2.6 million illnesses so far this season, "
             "and H1N1 is driving the early surge — but the "
             "agency says early does not mean severe.",
     "date": "2026-11-14"},
    {"slug": "microsoft-365-outage-outlook-teams-november-2026",
     "title": "Microsoft's Email Went Down Worldwide — and It's "
             "Still Not Fully Back",
     "desc": "Microsoft 365 went down Thursday afternoon, knocking "
             "out Outlook, Teams and Copilot for users in 74 "
             "countries — 130,000 Downdetector reports at the peak, "
             "no cyberattack found, and no full fix yet.",
     "date": "2026-11-13"},
    {"slug": "google-gemini-4-hydrogen-smart-glasses-november-2026",
     "title": "Google Just Put a New AI Brain Behind Search — and "
             "Glasses on Your Face",
     "desc": "Google launched Gemini 4 Hydrogen on November 12, put "
             "it behind Search the same day, and opened pre-orders "
             "for Gemini smart glasses starting at $395, on sale "
             "December 10.",
     "date": "2026-11-13"},
    {"slug": "measles-elimination-status-review-november-2026",
     "title": "America May Lose Its Measles-Free Status After "
             "26 Years. Here's What That Means.",
     "desc": "The CDC counted 5,182 measles cases in 2026, the most "
             "since 1991. PAHO is reviewing the US elimination "
             "status it has held since 2000, with a decision "
             "expected November 17.",
     "date": "2026-11-13"},
    {"slug": "nvidia-ceo-jensen-huang-resigns-november-2026",
     "title": "The Man Who Built the AI Boom Just Resigned",
     "desc": "Jensen Huang resigned as Nvidia CEO after two affairs "
             "became public — CFO Colette Kress is interim CEO and the "
             "board is searching for a successor.",
     "date": "2026-11-12"},
    {"slug": "openai-businesses-in-chatgpt-storefront-november-2026",
     "title": "ChatGPT Just Opened a Storefront — and Small Sellers "
             "Can Claim a Spot",
     "desc": "OpenAI launched Businesses in ChatGPT in beta on "
             "November 10 — free verified profiles and Business Agents "
             "for US ecommerce, but no checkout yet.",
     "date": "2026-11-12"},
    {"slug": "spain-general-strike-housing-november-2026",
     "title": "Spain Shut Down Over Housing — and the Numbers "
             "Explain Why",
     "desc": "Spain's first general strike in more than a decade was "
             "about housing: a 750,000-home shortage and average rent "
             "equal to 98.7% of a young worker's pay.",
     "date": "2026-11-12"},
    {"slug": "qr-codes-for-every-product-2026-11-11",
     "title": "Scan a Code, Shop the Store: Every Product in My Store "
             "Now Has Its Own QR Code",
     "desc": "Every product in the Lee Brower Storefront now has its own "
             "QR code — 84 product codes plus two for the whole store, "
             "all decode-verified, all on one hub page.",
     "date": "2026-11-11"},
    {"slug": "cpi-october-2026-prices-rose-0-4-percent-what-it-means",
     "title": "October Prices Rose 0.4%. Here's What That Means for "
             "Your Wallet",
     "desc": "The BLS says prices rose 0.4% in October, shelter drove "
             "over 30% of it — and there is no official annual inflation "
             "rate this month, because October 2025 was never surveyed.",
     "date": "2026-11-11"},
    {"slug": "coreweave-q3-2026-revenue-3-66-billion-backlog-132-billion",
     "title": "CoreWeave Made $3.66 Billion in Three Months — and "
             "Still Lost $709 Million",
     "desc": "CoreWeave's revenue jumped 168% to $3.66 billion with a "
             "$132.5 billion backlog — but $846 million in interest "
             "expense turned it into a $709 million loss.",
     "date": "2026-11-11"},
    {"slug": "openai-10-billion-revenue-10-9-billion-loss-q3-2026",
     "title": "OpenAI Made $10 Billion Last Quarter — and Lost $10.9 "
             "Billion Doing It",
     "desc": "OpenAI's revenue jumped about 50% to $10 billion in Q3 — "
             "and its operating loss grew to $10.9 billion, while "
             "Anthropic made $17 billion and lost $567 million.",
     "date": "2026-11-11"},
    {"slug": "ai-wont-run-your-store-ftc-ascend-ecom-debunk",
     "title": "AI Won't Run Your Store While You Sleep. The FTC "
             "Already Proved It.",
     "desc": "Ascend Ecom promised AI would run your store and pay you "
             "thousands a month. The FTC sued — the scheme took at least "
             "$25 million from buyers.",
     "date": "2026-11-10"},
    {"slug": "5453-a-week-15-minutes-ai-tasks-debunk",
     "title": "$5,453 a Week for 15 Minutes a Day? Show Me the Proof.",
     "desc": "An ad promises $5,453 a week for 15 minutes a day of AI "
             "tasks. No public evidence backs it, and the FTC says the "
             "seller has to prove income claims.",
     "date": "2026-11-10"},
    {"slug": "ai-not-better-than-your-doctor-ama-debunk",
     "title": "AI Is Not Better Than Your Doctor. The Doctors' Own "
             "Association Said So.",
     "desc": "The AMA says AI 'cannot replace physician judgment' — and "
             "only 17% of doctors use AI for diagnosis. The summit claim "
             "doesn't hold up.",
     "date": "2026-11-10"},
    {"slug": "95-percent-ai-pilots-fail-mit-debunk",
     "title": "\"95% of AI Pilots Fail\"? That's Not What MIT Said.",
     "desc": "MIT never said 95% of AI pilots fail. One in four pilots "
             "that actually ran reached production — the headline counts "
             "people who never tried.",
     "date": "2026-11-10"},
    {"slug": "hallucination-free-legal-ai-stanford-debunk",
     "title": "\"Hallucination-Free\" Legal AI? Stanford Tested It. "
             "It Isn't.",
     "desc": "Stanford tested Lexis+ AI and Westlaw AI: they hallucinate "
             "17–33% of the time. Courts have caught AI-fabricated "
             "citations 2,289 times.",
     "date": "2026-11-10"},
    {"slug": "no-ai-agent-runs-business-alone-debunk",
     "title": "No AI Agent Runs a Business by Itself. Not One.",
     "desc": "Gartner says 40%+ of agentic AI projects get cancelled; 68% "
             "of production agents need a human within ten steps. No agent "
             "runs a business alone.",
     "date": "2026-11-10"},
    {"slug": "muse-ember-not-three-times-cheaper-haiku-debunk",
     "title": "Muse Ember Is Not Three Times Cheaper Than Haiku. "
             "Read the Fine Print.",
     "desc": "Ember's list price is identical to Haiku's — $0.10/$0.50 "
             "per million tokens. 'A third of the cost' is per task, not "
             "per token.",
     "date": "2026-11-10"},
    {"slug": "anthropic-ipo-filing-70-78-share-price-november-2026",
     "title": "Anthropic Put a Price on Its IPO: $70 to $78 a Share, "
             "Worth Over $1 Trillion",
     "desc": "Anthropic's amended S-1 prices its IPO at $70–$78 a share "
             "for 800 million-plus shares — a valuation above $1 trillion, "
             "but well under the $2 trillion talked about earlier this year.",
     "date": "2026-11-10"},
    {"slug": "california-prop-40-billionaire-tax-rejected-november-2026",
     "title": "California Voters Said No to the Billionaire Tax",
     "desc": "Proposition 40, the one-time 5% tax on billionaires, lost "
             "52.8% to 47.2% as the AP called it — despite Democrats "
             "winning big almost everywhere else in the midterms.",
     "date": "2026-11-10"},
    {"slug": "booker-prize-2026-m-john-harrison-oldest-winner",
     "title": "At 81, M. John Harrison Just Won the Booker Prize — "
             "the Oldest Winner Ever",
     "desc": "Harrison won the 2026 Booker Prize for The End of Everything, "
             "a 198-page dystopian satire — his 13th novel, his first "
             "nomination, and the first sci-fi win in the prize's history.",
     "date": "2026-11-10"},
    {"slug": "google-15-billion-malaysia-data-centers-november-2026",
     "title": "Google Is Spending $15 Billion on Data Centers in "
             "Malaysia — and Contractors Should Be Watching",
     "desc": "Google will invest $15 billion in Malaysia in 2027–2028 "
             "for new data center campuses, 1 GW of clean energy, and "
             "training for 800,000 Malaysians — the buildout is spreading.",
     "date": "2026-11-09"},
    {"slug": "godzilla-minus-zero-record-opening-november-2026",
     "title": "Godzilla Just Broke a 22-Year-Old Box Office Record — "
             "With Subtitles",
     "desc": "Godzilla Minus Zero opened with $31.6 million in North "
             "America, the biggest debut ever for a live-action "
             "foreign-language film, on a budget under $20 million.",
     "date": "2026-11-09"},
    {"slug": "norris-sao-paulo-win-mercedes-constructors-november-2026",
     "title": "Norris Wins in the Rain at São Paulo — and Mercedes "
             "Clinches the Constructors' Title",
     "desc": "Lando Norris won a wet São Paulo Grand Prix by 14.6 seconds "
             "as Mercedes sealed its ninth constructors' title, its first "
             "since 2021.",
     "date": "2026-11-09"},
    {"slug": "berkshire-hathaway-q3-2026-abel-buybacks-november-2026",
     "title": "Berkshire Hathaway's Profit Fell — and It Spent $9.6 "
             "Billion Buying Its Own Stock Anyway",
     "desc": "Berkshire's operating earnings fell about 6% to $12.71 "
             "billion in the third quarter, but Greg Abel's company "
             "spent $9.6 billion buying back its own shares.",
     "date": "2026-11-08"},
    {"slug": "cop31-antalya-opens-november-9-2026",
     "title": "COP31 Opens Tomorrow in Antalya — the \"Implementation "
             "COP\" With a First-Ever Shared Presidency",
     "desc": "The UN climate talks open November 9 in Antalya under a "
             "first-ever shared Turkish-Australian presidency, with "
             "national plans pointing to only a 6% emissions cut by 2035.",
     "date": "2026-11-08"},
    {"slug": "remembrance-sunday-2026-cenotaph-november-8",
     "title": "Remembrance Sunday 2026: At 11 O'Clock, Britain Stood "
             "Still",
     "desc": "King Charles III led the National Service of Remembrance "
             "at the Cenotaph as around 10,000 veterans marched past, "
             "three days before America's Veterans Day.",
     "date": "2026-11-08"},
    {"slug": "tesla-cybertruck-production-ends-mid-2027",
     "title": "Tesla Is Ending the Cybertruck — and Betting the "
             "Factory on Robotaxis",
     "desc": "Elon Musk said Tesla will wind down Cybertruck production "
             "at Gigafactory Texas around mid-2027 to make room for the "
             "Cybercab, after sales ran at roughly a tenth of plan.",
     "date": "2026-11-07"},
    {"slug": "anthropic-ipo-1-5-trillion-valuation-pushback",
     "title": "Investors Are Balking at Anthropic's $1.5 Trillion "
             "IPO Price Tag",
     "desc": "Investors say Anthropic's IPO should be priced closer to "
             "$1.5 trillion — or even $1 trillion — down from the $2 "
             "trillion talked about in October, as the roadshow nears.",
     "date": "2026-11-07"},
    {"slug": "openai-gpt-6-cyber-critical-rating-november-2026",
     "title": "OpenAI's New Cyber Model Found 948 Linux Exploits — "
             "and Got Its Highest Risk Rating",
     "desc": "GPT-6 Cyber found 81 new high-severity Firefox flaws and "
             "built working exploits for 948 Linux kernel bugs, earning "
             "OpenAI's first Critical cybersecurity rating.",
     "date": "2026-11-07"},
    {"slug": "wall-street-rout-november-5-2026-chips-ai-selloff",
     "title": "Wall Street Gave Back the Whole Rally in One Day — "
             "and Chips Took the Worst of It",
     "desc": "The Dow fell 1,833 points, the Nasdaq 5.52 percent into "
             "correction, and chip stocks led the rout as investors worried "
             "the midterm results could slow the AI data-center buildout.",
     "date": "2026-11-06"},
    {"slug": "data-center-protests-amsterdam-microsoft-november-2026",
     "title": "Protesters Climbed the Cranes at a Microsoft Data "
             "Centre Site in Amsterdam",
     "desc": "More than 100 activists broke into a Microsoft AI data "
             "centre construction site as the Stop Dirty Data Centres "
             "coalition opened two days of rallies in 16 countries.",
     "date": "2026-11-06"},
    {"slug": "newsom-commutes-548-death-sentences-november-2026",
     "title": "California's Death Row Is Being Emptied: Newsom "
             "Commutes All 548 Sentences",
     "desc": "Gov. Gavin Newsom commuted every California death sentence "
             "to life without parole, the largest mass commutation in "
             "U.S. history — but two-thirds still need court review.",
     "date": "2026-11-06"},
    {"slug": "data-center-ballot-rebuke-november-2026",
     "title": "Voters Said No to Data Centers 44 Times Out of 45 — "
             "Here's What That Means for the Buildout",
     "desc": "Voters decided 45 local data-center measures on November 3 "
             "and the restriction side led in 44, with 72.8 percent of "
             "the votes — but the measures ranged from bans to advisory "
             "votes, and the work already under construction is unaffected.",
     "date": "2026-11-05"},
    {"slug": "kimi-antonelli-youngest-f1-champion-november-2026",
     "title": "At 20 Years and 68 Days, Kimi Antonelli Is Formula 1's "
             "Youngest Champion Ever",
     "desc": "Antonelli clinched the 2026 title with a third-place finish "
             "in Mexico, beating Sebastian Vettel's record by more than "
             "three years and ending Italy's 73-year wait for a champion.",
     "date": "2026-11-05"},
    {"slug": "bank-of-england-rate-hike-4-percent-november-2026",
     "title": "The Bank of England Just Raised Rates for the First "
             "Time in Three Years",
     "desc": "The Monetary Policy Committee voted 8-1 to lift Bank Rate "
             "to 4 percent as inflation is forecast to reach around 5 "
             "percent — and it warned more hikes may come if the "
             "Middle East conflict continues.",
     "date": "2026-11-05"},
    {"slug": "midterm-results-november-4-2026-what-is-decided",
     "title": "The Midterms Are Called a Democratic Sweep. Here's What Is "
             "Decided — and What Isn't",
     "desc": "Democrats flipped seven Senate seats and are projected to "
             "hold both chambers, with historic firsts in Michigan, "
             "New Hampshire, Georgia, and Florida — but Alaska and "
             "Mississippi remain uncalled and the counts are still moving.",
     "date": "2026-11-04"},
    {"slug": "ai-memory-shortage-pc-phone-prices-november-2026",
     "title": "AI Is Eating the World's Memory — and Your Next Laptop "
             "Is Paying for It",
     "desc": "DRAM contract prices rose roughly 90 percent or more in "
             "one quarter as AI data centers outbid phone and PC "
             "makers — and Gartner and IDC disagree on how far device "
             "prices will follow.",
     "date": "2026-11-04"},
    {"slug": "brewers-first-world-series-parade-november-2026",
     "title": "57 Years, One Parade: How Milwaukee Finally Celebrated "
             "a World Series",
     "desc": "After 57 seasons and a 4-1 series win over Tampa Bay, "
             "more than 750,000 people turned out for the Brewers' "
             "first championship parade on October 30.",
     "date": "2026-11-04"},
    {"slug": "fbi-links-north-korea-binance-heist-november-2026",
     "title": "The FBI Named North Korea in the Binance Heist. North Korea Says No.",
     "desc": "The FBI attributed the $6.4 billion October 29 Binance theft to "
             "TraderTraitor; Kim Yo Jong denied it. What the wallet "
             "addresses, the 12,000-wallet laundering trail, and the "
             "$2.85 billion frozen so far actually establish.",
     "date": "2026-11-03"},
    {"slug": "samsung-taylor-fab-2-amd-nvidia-hbm-november-2026",
     "title": "Samsung's Second Texas Plant Is Reportedly for AMD and Nvidia — "
             "and It's a Monster Build",
     "desc": "Reuters, citing Maeil Business, reports Taylor Fab 2 will make "
             "HBM base dies for AMD and Nvidia: 2.7 million square feet, "
             "construction starting this month, production in 2030 — "
             "and Samsung has not confirmed the customer list.",
     "date": "2026-11-03"},
    {"slug": "four-corners-pineapple-express-floods-november-2026",
     "title": "A \"Pineapple Express\" Just Flooded the Desert — and Rivers Are "
             "Still Rising",
     "desc": "A Hawaiian moisture plume dropped 2 to 5 inches on the Four "
             "Corners, pushing the Salt River past its flood of record, "
             "flooding 150 to 200 homes near Rimrock, and forcing "
             "evacuations across four states — twice in two weeks.",
     "date": "2026-11-03"},
    {"slug": "cyclone-murasu-andhra-landfall-november-2026",
     "title": "Cyclone Murasu Is Headed for India's Andhra Coast Tonight",
     "desc": "The IMD forecasts landfall between Nellore and Narsapur late "
             "November 2 into November 3, with 100-110 kmph winds, a "
             "1.0-1.5 meter storm surge, and 30,000 people slated for "
             "evacuation — the second east-coast storm in a week.",
     "date": "2026-11-02"},
    {"slug": "bitcoin-to-zero-searches-crypto-selloff-november-2026",
     "title": "\"Bitcoin to Zero\" Searches Spiked 450 Percent. Here's What "
             "the Market Actually Did",
     "desc": "Crypto lost about $480 billion in market value this year and "
             "Bitcoin is down about 12 percent year to date — what the "
             "verified numbers say versus what the panic searches imply.",
     "date": "2026-11-02"},
    {"slug": "veterans-day-november-11-2026-whats-closed",
     "title": "Veterans Day Is Wednesday, November 11: What's Closed, "
             "What's Open, and Why the Date Never Moves",
     "desc": "Federal offices, post offices, and banks close; the stock "
             "market stays open. The history from the 1918 armistice to "
             "the 1975 law that fixed the date, and why it is not "
             "Memorial Day.",
     "date": "2026-11-02"},
    {"slug": "early-voting-51-million-record-midterms-2026",
     "title": "51 Million Ballots Are Already In: What the Early-Voting "
             "Record Means — and What It Doesn't",
     "desc": "More than 51.3 million ballots were cast before Election Day, "
             "beating the whole 2022 early vote — and why that is a "
             "participation record, not a result.",
     "date": "2026-11-01"},
    {"slug": "nasdaq-october-ai-spending-reuters-2026",
     "title": "The Nasdaq's $2 Trillion October: AI Spending Is the "
             "Question Now, Not the Answer",
     "desc": "Reuters reported more than $2 trillion set to be wiped from "
             "the Nasdaq 100 in October as investors asked when AI "
             "spending pays off.",
     "date": "2026-11-01"},
    {"slug": "health-insurance-open-enrollment-2027-premiums",
     "title": "Health Insurance Open Enrollment Opens Today — and "
             "Benchmark Premiums Are Up 13 Percent",
     "desc": "HealthCare.gov open enrollment for 2027 runs November 1 "
             "through January 15, with benchmark Silver premiums up "
             "13 percent on average, per KFF.",
     "date": "2026-11-01"},
    {"slug": "meta-muse-10-million-setups-checked",
     "title": "10 Million Setups: What Meta's Muse Numbers Actually Say",
     "desc": "Meta's Muse passed 10 million setups in the US and Canada in "
             "about six weeks — what the earnings reporting actually said, "
             "and what it did not prove.",
     "date": "2026-10-30"},
    {"slug": "binance-6-3-billion-hack-what-is-confirmed",
     "title": "Binance Hack: $6.3 Billion Gone, and What Is Actually Confirmed",
     "desc": "Hackers drained about $6.3 billion from Binance on October 29, "
             "2026 — what Binance and the tracing firms actually said, "
             "and what is attribution, not proven fact.",
     "date": "2026-10-30"},
    {"slug": "halloween-pedestrian-safety-data",
     "title": "Halloween Night Is the Riskiest Night for Young Pedestrians. "
             "The Data Says Why.",
     "desc": "Four decades of federal crash data show a 43 percent higher "
             "pedestrian fatality risk on Halloween evening — and the "
             "steepest risk for children aged 4 to 8.",
     "date": "2026-10-30"},
    {"slug": "data-center-boom-construction-october-2026",
     "title": "The Data Center Boom Is Carrying Construction — and Squeezing "
             "Everyone Else",
     "desc": "October 2026 data: data center spending up more than 70 percent "
             "year over year while other private nonresidential spending "
             "fell, and material prices up 11.2 percent.",
     "date": "2026-10-30"},
    {"slug": "clocks-fall-back-november-1-2026",
     "title": "Clocks Fall Back Sunday, November 1: What Actually Changes",
     "desc": "Daylight saving time ends at 2 a.m. local time on November 1, "
             "2026 — the earliest date the law allows — and the "
             "permanent-daylight bill has not passed the Senate.",
     "date": "2026-10-30"},
    {"slug": "spain-train-crash-urda-what-is-confirmed",
     "title": "Spain's Train Crash at Urda: What Is Confirmed, and What Is "
             "Not Yet",
     "desc": "At least 69 dead near Urda, a preliminary speed estimate of "
             "160 to 200 kph, and a corrected 74 figure — what the "
             "investigation has and has not settled.",
     "date": "2026-10-30"},
    {"slug": "midterm-elections-november-3-2026-what-polls-say",
     "title": "Midterm Elections Are Tuesday, November 3: What the Polls "
             "Actually Say",
     "desc": "All 435 House seats, 35 Senate seats, and 36 governorships are "
             "on the ballot Tuesday — and the polling averages point one "
             "way nationally while the Senate stays contested.",
     "date": "2026-10-31"},
    {"slug": "california-king-tides-october-2026-records",
     "title": "California's King Tides Just Set Records. The Next Ones "
             "Could Be Higher.",
     "desc": "San Diego's gauge hit a station record of 8.52 feet on October "
             "27, Huntington Beach declared a local emergency, and the "
             "predicted winter king tides are higher still.",
     "date": "2026-10-31"},
    {"slug": "dockworkers-strike-113-ports-supply-chain",
     "title": "Dockworkers Struck at 113 Ports on Friday. Here's What It "
             "Means for Materials and Deliveries.",
     "desc": "Reuters: 113 ports in 22 countries struck October 30 over arms "
             "shipments and seafarer deaths, while Los Angeles and Long "
             "Beach talks extended to November 5.",
     "date": "2026-10-31"},
    {"slug": "emergency-alert-test-november-17-2026",
     "title": "Your TV Will Beep at 1:20 Today — It's Only a Test, and "
             "Your Phone Won't Ring",
     "desc": "FEMA's nationwide Emergency Alert System test hits TV and "
             "radio at 1:20 p.m. Central today — phones stay silent, and "
             "the 90-day blackout rumors are false.",
     "date": "2026-11-17"},
    {"slug": "kerch-bridge-struck-second-day-november-2026",
     "title": "Ukraine Hit the Crimea Bridge Again — What We Know, and "
             "What We Don't",
     "desc": "Zelenskiy confirmed the second-day strike on the 19-km "
             "Crimea bridge; video appears to show the road arch down, "
             "but Reuters could not verify it yet.",
     "date": "2026-11-17"},
    {"slug": "supreme-court-uc-grants-november-2026",
     "title": "The Supreme Court Said No to Reviving $59 Million in UC "
             "Grant Cuts",
     "desc": "The Court declined to hear Trump v. Thakur, leaving the 9th "
             "Circuit ruling in place — $59 million in NSF and NEH grants "
             "stay funded while the case continues.",
     "date": "2026-11-17"},
    {"slug": "anthropic-ipo-debut-closes-97-november-2026",
     "title": "Anthropic's First Day on the Stock Market: Up 17%, the "
             "Biggest IPO Ever",
     "desc": "Anthropic closed its first day at $97.17, up 17% from the "
             "$83 IPO price — a record $81.3 billion offering that passed "
             "SpaceX as the largest IPO ever.",
     "date": "2026-11-20"},
    {"slug": "senate-passes-permitting-reform-baaja-november-2026",
     "title": "The Senate Just Voted 62-33 to Let America Build Faster",
     "desc": "The Bipartisan American Affordability and Jobs Act passed "
             "the Senate 62-33, shrinking the NEPA lawsuit window to 150 "
             "days and speeding federal permits for big projects.",
     "date": "2026-11-20"},
    {"slug": "bepicolombo-mercury-orbit-november-21-2026",
     "title": "Tomorrow, a Spacecraft Arrives at Mercury After Eight Years",
     "desc": "BepiColombo is scheduled to enter orbit around Mercury on "
             "November 21 — the first mission ever with two orbiters, and "
             "only the second to orbit the planet at all.",
     "date": "2026-11-20"},
]

GUIDE_EXTRA_CSS = """
.guide-wrap{max-width:760px;margin:0 auto;padding:2.2rem 1.25rem 3rem}
.guide-wrap h1{font-size:clamp(1.7rem,4.5vw,2.4rem);line-height:1.2;margin:1rem 0 .4rem}
.guide-wrap h2{color:var(--gold);font-size:1.35rem;margin:2.2rem 0 .4rem}
.guide-wrap p{margin:1rem 0;color:#d7dce6}
.guide-wrap blockquote{border-left:3px solid var(--gold);padding:.5rem 1.1rem;margin:1rem 0;color:var(--mut);font-style:italic}
.guide-wrap hr{border:none;border-top:1px solid var(--line);margin:2rem 0}
.byline{color:var(--gold2);font-size:.95rem}
.backlink{display:inline-block;margin-bottom:.5rem;color:var(--gold);text-decoration:none;font-weight:700}
.backlink:hover{text-decoration:underline}
.guides-sec .guide-list{display:grid;gap:1rem}
a.guide-item{display:block;background:linear-gradient(180deg,#171d29,#12151d);border:1px solid var(--line);border-left:4px solid var(--gold);border-radius:14px;padding:1.1rem 1.3rem;text-decoration:none}
a.guide-item:hover{border-color:rgba(212,169,78,.65)}
a.guide-item strong{display:block;color:var(--txt);font-size:1.08rem;margin-bottom:.25rem}
a.guide-item span{color:var(--mut);font-size:.93rem}
"""


def md_inline(text: str) -> str:
    """Inline markdown (links, bold, italic) on already-escaped text."""
    text = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)",
                  r'<a href="\2">\1</a>', text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", text)
    return text


def md_to_html(md: str) -> str:
    """Minimal markdown for the guide sources: H1/H2, paragraphs with
    wrapped lines joined, blockquotes, hr. No raw HTML passes through."""
    blocks, para, quote = [], [], []
    def flush_para():
        if para:
            blocks.append("<p>" + md_inline(html.escape(" ".join(para))) + "</p>")
            para.clear()
    def flush_quote():
        if quote:
            blocks.append("<blockquote><p>" +
                          md_inline(html.escape(" ".join(quote))) + "</p></blockquote>")
            quote.clear()
    for raw in md.split("\n"):
        line = raw.strip()
        if not line:
            flush_para(); flush_quote(); continue
        if line.startswith("## "):
            flush_para(); flush_quote()
            blocks.append("<h2>" + md_inline(html.escape(line[3:].strip())) + "</h2>")
        elif line.startswith("# "):
            flush_para(); flush_quote()
            blocks.append("<h1>" + md_inline(html.escape(line[2:].strip())) + "</h1>")
        elif line == "---":
            flush_para(); flush_quote()
            blocks.append("<hr>")
        elif line.startswith("> "):
            flush_para()
            quote.append(line[2:].strip())
        elif line.startswith("By Wade Lee Brower Jr"):
            flush_para(); flush_quote()
            blocks.append('<p class="byline">' + html.escape(line) + "</p>")
        else:
            flush_quote()
            para.append(line)
    flush_para(); flush_quote()
    return "\n".join(blocks)


def guide_page_html(g: dict, body_html: str) -> str:
    url = f"{SITE_BASE}/guides/{g['slug']}.html"
    ld = {"@context": "https://schema.org", "@type": "Article",
          "headline": g["title"], "description": g["desc"],
          "author": {"@type": "Person", "name": "Wade Lee Brower Jr"},
          "datePublished": g["date"], "mainEntityOfPage": url}
    return f'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{esc(g["title"])} — Lee Brower Storefront</title>
<meta name="description" content="{esc(g["desc"])}">
<link rel="canonical" href="{esc(url)}">
<meta property="og:type" content="article">
<meta property="og:site_name" content="Lee Brower Storefront">
<meta property="og:title" content="{esc(g["title"])}">
<meta property="og:description" content="{esc(g["desc"])}">
<meta property="og:url" content="{esc(url)}">
<script type="application/ld+json">
{json.dumps(ld, indent=1, ensure_ascii=False)}
</script>
<script src="https://gumroad.com/js/gumroad.js"></script>
<style>{CSS}{GUIDE_EXTRA_CSS}</style>
</head>
<body>
<main class="guide-wrap">
<a class="backlink" href="../">← Back to the storefront</a>
{body_html}
<p><a href="../">Back to the Lee Brower Storefront</a> · <a href="../terms.html">Terms</a></p>
</main>
</body>
</html>
'''


def guides_section_html() -> str:
    icon = CATEGORY_ICONS["Books & Faith"]
    items = "".join(
        f'<a class="guide-item" href="guides/{g["slug"]}.html">'
        f'<strong>{esc(g["title"])}</strong><span>{esc(g["desc"])}</span></a>'
        for g in GUIDES)
    return f'''<section class="guides-sec" id="guides">
<div class="sec-head"><span class="sec-ico"><svg viewBox="0 0 24 24" aria-hidden="true">{icon}</svg></span><h2>Field Guides</h2><span class="sec-count">{len(GUIDES)}</span><span class="sec-rule"></span></div>
<div class="guide-list">{items}</div>
</section>'''


def write_guides() -> list:
    out_dir = ROOT / "guides"
    out_dir.mkdir(exist_ok=True)
    written = []
    for g in GUIDES:
        src = ROOT / "guides-src" / (g["slug"] + ".md")
        body = md_to_html(src.read_text(encoding="utf-8"))
        page = guide_page_html(g, body)
        (out_dir / (g["slug"] + ".html")).write_text(page, encoding="utf-8")
        written.append(g["slug"])
        print(f"generated guides/{g['slug']}.html: {len(page.encode('utf-8'))} bytes")
    return written


def blog_page_html(b: dict, body_html: str) -> str:
    url = f"{SITE_BASE}/blog/{b['slug']}.html"
    ld = {"@context": "https://schema.org", "@type": "Article",
          "headline": b["title"], "description": b["desc"],
          "author": {"@type": "Person", "name": "Wade Lee Brower Jr"},
          "datePublished": b["date"], "mainEntityOfPage": url}
    return f'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{esc(b["title"])} — Lee Brower Blog</title>
<meta name="description" content="{esc(b["desc"])}">
<link rel="canonical" href="{esc(url)}">
<meta property="og:type" content="article">
<meta property="og:site_name" content="Lee Brower Storefront">
<meta property="og:title" content="{esc(b["title"])}">
<meta property="og:description" content="{esc(b["desc"])}">
<meta property="og:url" content="{esc(url)}">
<script type="application/ld+json">
{json.dumps(ld, indent=1, ensure_ascii=False)}
</script>
<script src="https://gumroad.com/js/gumroad.js"></script>
<style>{CSS}{GUIDE_EXTRA_CSS}</style>
</head>
<body>
<main class="guide-wrap">
<a class="backlink" href="./">← Back to the blog</a>
{body_html}
<p><a href="./">Back to the blog</a> · <a href="../">Back to the Lee Brower Storefront</a> · <a href="../terms.html">Terms</a></p>
</main>
</body>
</html>
'''


def blog_section_html() -> str:
    icon = CATEGORY_ICONS["Books & Faith"]
    latest = sorted(BLOGS, key=lambda b: b["date"], reverse=True)[:6]
    items = "".join(
        f'<a class="guide-item" href="blog/{b["slug"]}.html">'
        f'<strong>{esc(b["title"])}</strong><span>{esc(b["date"])} — '
        f'{esc(b["desc"])}</span></a>'
        for b in latest)
    return f'''<section class="guides-sec" id="blog">
<div class="sec-head"><span class="sec-ico"><svg viewBox="0 0 24 24" aria-hidden="true">{icon}</svg></span><h2>Blog</h2><span class="sec-count">{len(BLOGS)}</span><span class="sec-rule"></span></div>
<div class="guide-list">{items}</div>
<p style="margin-top:1rem"><a href="blog/">See all blog posts →</a></p>
</section>'''


def write_blogs() -> list:
    out_dir = ROOT / "blog"
    out_dir.mkdir(exist_ok=True)
    written = []
    for b in BLOGS:
        src = ROOT / "blog-src" / (b["slug"] + ".md")
        body = md_to_html(src.read_text(encoding="utf-8"))
        page = blog_page_html(b, body)
        (out_dir / (b["slug"] + ".html")).write_text(page, encoding="utf-8")
        written.append(b["slug"])
        print(f"generated blog/{b['slug']}.html: {len(page.encode('utf-8'))} bytes")
    items = "".join(
        f'<a class="guide-item" href="{b["slug"]}.html">'
        f'<strong>{esc(b["title"])}</strong><span>{esc(b["date"])} — '
        f'{esc(b["desc"])}</span></a>'
        for b in sorted(BLOGS, key=lambda b: b["date"], reverse=True))
    index = f'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Blog — Lee Brower Storefront</title>
<meta name="description" content="Daily posts on popular subjects, verifiable facts only, from Wade Lee Brower Jr.">
<link rel="canonical" href="{SITE_BASE}/blog/">
<style>{CSS}{GUIDE_EXTRA_CSS}</style>
</head>
<body>
<main class="guide-wrap">
<a class="backlink" href="../">← Back to the storefront</a>
<h1>Lee Brower Blog</h1>
<p class="byline">Daily posts on popular subjects. Verifiable facts only, sources cited in each post.</p>
<div class="guide-list">{items}</div>
<p><a href="../">Back to the Lee Brower Storefront</a></p>
</main>
</body>
</html>
'''
    (out_dir / "index.html").write_text(index, encoding="utf-8")
    print(f"generated blog/index.html: {len(index.encode('utf-8'))} bytes")
    return written


CSS = """
:root{--bg:#0a0c10;--panel:#12151d;--card:#151a24;--line:#262f40;--gold:#d4a94e;--gold2:#f0cd7e;--txt:#f2f4f8;--mut:#a7b0c0;--ink:#171106}
*{box-sizing:border-box;margin:0;padding:0}
html{scroll-behavior:smooth}
body{background:var(--bg);color:var(--txt);font-family:system-ui,-apple-system,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif;line-height:1.6;-webkit-font-smoothing:antialiased}
img{display:block}
a{color:var(--gold)}
.langbar{background:#060708;display:flex;justify-content:flex-end;gap:.25rem;padding:.45rem 1rem;border-bottom:1px solid #1a2030}
.langbar a{color:var(--mut);text-decoration:none;font-size:.85rem;padding:.35rem .7rem;border-radius:999px;min-height:36px;display:inline-flex;align-items:center}
.langbar a:hover{color:var(--gold2)}
.langbar a[aria-current="true"]{background:var(--gold);color:var(--ink);font-weight:700}
.hero{position:relative;overflow:hidden;border-bottom:3px solid var(--gold);background:#0d0f14}
.hero-bg{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;object-position:center 38%}
.hero-shade{position:absolute;inset:0;background:linear-gradient(180deg,rgba(8,9,12,.62) 0%,rgba(8,9,12,.78) 55%,rgba(10,12,16,.97) 100%)}
.hero-inner{position:relative;max-width:1280px;margin:0 auto;padding:3.2rem 1.25rem 2.6rem;text-align:center}
.mark{width:92px;height:92px;margin:0 auto 1.1rem;border-radius:50%;border:2px solid var(--gold);box-shadow:0 10px 34px rgba(0,0,0,.55);object-fit:cover;background:#000}
.hero h1{font-size:clamp(2.3rem,6vw,3.7rem);line-height:1.08;letter-spacing:.4px;font-weight:800}
.hero h1 span{color:var(--gold)}
.hero .tagline{color:#d7dce6;max-width:680px;margin:1.05rem auto 0;font-size:clamp(1rem,2.2vw,1.13rem)}
.hero-meta{margin-top:1rem;color:var(--gold2);font-size:.92rem;letter-spacing:.05em;text-transform:uppercase}
.searchbar{max-width:620px;margin:1.7rem auto 0}
.searchbar input{width:100%;min-height:56px;padding:.9rem 1.5rem;border-radius:999px;border:1px solid rgba(212,169,78,.45);background:rgba(16,19,27,.82);color:var(--txt);font-size:1.05rem;backdrop-filter:blur(6px)}
.searchbar input::placeholder{color:#8d97a9}
.searchbar input:focus{outline:2px solid var(--gold);outline-offset:2px;border-color:var(--gold)}
nav.cats{position:sticky;top:0;z-index:40;background:rgba(9,11,15,.9);backdrop-filter:blur(10px);border-bottom:1px solid var(--line)}
.cats-in{max-width:1280px;margin:0 auto;padding:.55rem 1.25rem;display:flex;flex-wrap:wrap;gap:.5rem;justify-content:center}
.chip{background:#1b2230;color:var(--txt);border:1px solid #2c3648;border-radius:999px;padding:.5rem 1.05rem;font-size:.93rem;cursor:pointer;min-height:48px;display:inline-flex;align-items:center;transition:border-color .2s,background .2s}
.chip:hover{border-color:var(--gold)}a.chip{text-decoration:none}
.chip.on{background:var(--gold);color:var(--ink);font-weight:700;border-color:var(--gold)}
main{max-width:1280px;margin:0 auto;padding:0 1.25rem 1rem}
.sec-head{display:flex;align-items:center;gap:.85rem;margin:2.6rem 0 1.15rem}
.sec-ico{flex:0 0 auto;width:46px;height:46px;border:1.5px solid var(--gold);border-radius:12px;display:flex;align-items:center;justify-content:center;color:var(--gold);background:rgba(212,169,78,.07)}
.sec-ico svg{width:25px;height:25px;fill:none;stroke:currentColor;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round}
.sec-head h2{font-size:clamp(1.3rem,3vw,1.6rem);font-weight:750;white-space:nowrap}
.sec-count{color:var(--ink);background:var(--gold);border-radius:999px;font-size:.8rem;font-weight:700;padding:.1rem .6rem}
.sec-rule{flex:1;height:2px;background:linear-gradient(90deg,var(--gold),rgba(212,169,78,0))}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(252px,1fr));gap:1.3rem}
.grid.feat{grid-template-columns:repeat(auto-fill,minmax(330px,1fr))}
.card{position:relative;background:linear-gradient(180deg,#171d29,#12151d);border:1px solid var(--line);border-radius:16px;overflow:hidden;display:flex;flex-direction:column;transition:transform .22s ease,border-color .22s ease,box-shadow .22s ease}
.card:hover{transform:translateY(-4px);border-color:rgba(212,169,78,.65);box-shadow:0 18px 42px rgba(0,0,0,.5)}
.card .shot{position:relative;aspect-ratio:4/3;overflow:hidden;background:#0c0f16}
.card .shot::before{content:"";position:absolute;inset:0;background-image:var(--img);background-size:cover;background-position:center;filter:blur(20px) brightness(.45) saturate(1.1);transform:scale(1.25)}
.card .shot img{position:relative;width:100%;height:100%;object-fit:contain;font-size:0;color:transparent}
.card.feat .shot{aspect-ratio:16/9}
.card .tag{position:absolute;top:.7rem;left:.7rem;z-index:2;font-size:.72rem;letter-spacing:.06em;text-transform:uppercase;color:var(--gold2);background:rgba(8,9,12,.78);border:1px solid rgba(212,169,78,.5);border-radius:999px;padding:.22rem .65rem;backdrop-filter:blur(4px)}
.card .ribbon{position:absolute;top:.7rem;right:.7rem;z-index:2;font-size:.72rem;font-weight:800;letter-spacing:.07em;text-transform:uppercase;color:var(--ink);background:linear-gradient(90deg,var(--gold),var(--gold2));border-radius:999px;padding:.28rem .7rem}
.card .body{padding:1.05rem 1.15rem 1.2rem;display:flex;flex-direction:column;flex:1}
.card h3{font-size:1.02rem;line-height:1.38;margin-bottom:.4rem;font-weight:700}
.card.feat h3{font-size:1.15rem}
.card .blurb{color:var(--mut);font-size:.92rem;flex:1}
.cardfoot{display:flex;align-items:center;justify-content:space-between;gap:.8rem;margin-top:1rem}
.price{color:var(--gold);font-weight:800;font-size:1.28rem;white-space:nowrap}
.price .was{color:var(--mut);text-decoration:line-through;font-weight:400;font-size:.98rem;margin-right:.35rem}
a.buy{background:linear-gradient(180deg,var(--gold2),var(--gold));color:var(--ink);text-align:center;padding:.7rem 1.5rem;border-radius:11px;text-decoration:none;font-weight:800;font-size:1rem;min-height:48px;display:inline-flex;align-items:center;box-shadow:0 6px 18px rgba(212,169,78,.25);transition:filter .2s}
a.buy:hover{filter:brightness(1.1)}
.noresults{display:none;color:var(--mut);text-align:center;margin:3rem 0;font-size:1.08rem}
.vendor{max-width:820px;margin:3.4rem auto 0;padding:1.7rem 1.8rem;background:linear-gradient(180deg,#171d29,#12151d);border:1px solid var(--line);border-left:4px solid var(--gold);border-radius:14px}
.vendor h2{color:var(--gold);font-size:1.3rem;margin-bottom:.7rem}
.vendor p,.vendor li{color:var(--mut);font-size:.97rem}
.vendor ul{margin:.7rem 0 .7rem 1.25rem}
.vendor .vprice{color:var(--txt);font-size:1.06rem}
.vendor a.vbtn{display:inline-flex;align-items:center;min-height:48px;background:#232b3a;color:var(--txt);padding:.75rem 1.3rem;border-radius:10px;text-decoration:none;font-weight:700;margin-top:.9rem;border:1px solid #2c3648}
.vendor a.vbtn:hover{background:var(--gold);color:var(--ink)}
footer{border-top:1px solid var(--line);margin-top:3.4rem;background:#08090c}
.foot-in{max-width:1280px;margin:0 auto;padding:1.8rem 1.25rem 2.6rem;color:var(--mut);font-size:.88rem}
footer a{color:var(--gold);text-decoration:none}
footer a:hover{text-decoration:underline}
@media (max-width:700px){
  .langbar{flex-wrap:wrap;justify-content:center}
  .hero-inner{padding:2.4rem 1rem 2rem}
  .mark{width:76px;height:76px}
  main{padding:0 1rem 1rem}
  .grid,.grid.feat{grid-template-columns:1fr}
  .card .shot{aspect-ratio:16/10}
  .sec-head h2{white-space:normal}
  .cats-in{justify-content:flex-start;flex-wrap:nowrap;overflow-x:auto;padding:.55rem 1rem}
  .chip{flex:0 0 auto}
  .vendor{padding:1.3rem 1.15rem}
}
@media (min-width:701px) and (max-width:1024px){
  .grid{grid-template-columns:repeat(auto-fill,minmax(215px,1fr))}
  .grid.feat{grid-template-columns:repeat(auto-fill,minmax(300px,1fr))}
}
@media (prefers-reduced-motion:reduce){
  html{scroll-behavior:auto}
  .card,a.buy,.chip{transition:none}
  .card:hover{transform:none}
}
"""

JS = """
(function(){
  var cards = Array.prototype.slice.call(document.querySelectorAll('.card'));
  var sections = Array.prototype.slice.call(document.querySelectorAll('.shelf-sec'));
  var chips = Array.prototype.slice.call(document.querySelectorAll('.chip[data-filter]'));
  var search = document.getElementById('search');
  var noresults = document.getElementById('noresults');
  var filter = 'all';
  function apply(){
    var q = search.value.trim().toLowerCase();
    var visible = 0;
    cards.forEach(function(c){
      var inFeatured = c.closest('#featured') !== null;
      var isDup = c.getAttribute('data-dup') === '1';
      // One copy per view: a category duplicate shows only under its own
      // category filter; a featured-shelf card shows under All/Featured
      // but hides under a category filter (the category copy covers it).
      var okCat = isDup ? (c.getAttribute('data-category') === filter) :
                  inFeatured ? ((filter === 'all') || (filter === 'Featured')) :
                  ((filter === 'all') || (c.getAttribute('data-category') === filter));
      var okQ = !q || c.getAttribute('data-search').indexOf(q) !== -1;
      var show = okCat && okQ;
      c.style.display = show ? '' : 'none';
      if (show) visible++;
    });
    sections.forEach(function(s){
      var any = Array.prototype.some.call(s.querySelectorAll('.card'), function(c){ return c.style.display !== 'none'; });
      s.style.display = any ? '' : 'none';
    });
    noresults.style.display = visible ? 'none' : 'block';
  }
  chips.forEach(function(ch){
    ch.addEventListener('click', function(){
      chips.forEach(function(x){ x.classList.remove('on'); });
      ch.classList.add('on');
      filter = ch.getAttribute('data-filter');
      apply();
    });
  });
  search.addEventListener('input', apply);
})();
"""



def localized(r: dict, lang: str):
    """(title, blurb) for a product in the page language."""
    if lang == "es" and r["handle"] in i18n.ES_PRODUCTS:
        return i18n.ES_PRODUCTS[r["handle"]]
    return r["title"], r["blurb"]


def card_html(r: dict, lang: str, feat: bool = False, dup: bool = False) -> str:
    ch = i18n.CHROME[lang]
    cats = i18n.CATEGORIES[lang]
    title, blurb = localized(r, lang)
    url = GUMROAD_BASE + r["gumroad_slug"]
    img = cover_src(r, lang)
    cat_local = cats.get(r["category"], r["category"])
    search = " ".join([title, r["title"], cat_local, r["category"],
                       r["tags"], blurb, r["blurb"]]).lower()
    blurb_html = f'<p class="blurb">{esc(blurb)}</p>' if blurb else ""
    compare = (f'<span class="was">${esc(r["compare_at_price"])}</span>'
               if r["compare_at_price"] else "")
    ribbon = f'<span class="ribbon">{esc(ch["featured"])}</span>' if feat else ""
    cls = "card feat" if feat else "card"
    # dup=True: the category-section copy of a featured product. It gets a
    # suffixed id (the featured card keeps the canonical anchor) and a
    # data-dup flag so the filter JS shows exactly one copy per view.
    card_id = esc(anchor_id(r)) + ("-cat" if dup else "")
    dup_attr = ' data-dup="1"' if dup else ""
    return f'''<article class="{cls}" id="{card_id}" data-category="{esc(cat_local)}"{dup_attr} data-search="{esc(search)}">
<div class="shot" style="--img:url(&quot;{esc(img)}&quot;)"><img src="{esc(img)}" alt="{esc(r["image_alt"])}" loading="lazy" decoding="async"><span class="tag">{esc(cat_local)}</span>{ribbon}</div>
<div class="body">
<h3>{esc(title)}</h3>
{blurb_html}
<div class="cardfoot"><div class="price">{compare}${esc(r["price"])}</div>
<a class="buy" href="{esc(url)}">{esc(ch["buy"])}</a></div>
</div>
</article>'''


def section_html(cat_en: str, rows: list, lang: str, feat: bool = False,
                 dup_handles: set = frozenset()) -> str:
    ch = i18n.CHROME[lang]
    name = ch["featured"] if feat else i18n.CATEGORIES[lang].get(cat_en, cat_en)
    icon = (CATEGORY_ICONS["Featured"] if feat
            else CATEGORY_ICONS.get(cat_en, CATEGORY_ICONS["Other"]))
    sid = "featured" if feat else f"cat-{slugify(cat_en)}"
    grid_cls = "grid feat" if feat else "grid"
    cards = "".join(card_html(r, lang, feat, dup=(r["handle"] in dup_handles))
                    for r in rows)
    return f'''<section class="shelf-sec" id="{sid}">
<div class="sec-head"><span class="sec-ico"><svg viewBox="0 0 24 24" aria-hidden="true">{icon}</svg></span><h2>{esc(name)}</h2><span class="sec-count">{len(rows)}</span><span class="sec-rule"></span></div>
<div class="{grid_cls}">{cards}</div>
</section>'''


def langbar_html(lang: str) -> str:
    items = []
    for L in i18n.LANGS:
        if lang == "en":
            href = "./" if L == "en" else f"{i18n.LANG_PATH[L]}"
        else:
            href = "../" if L == "en" else f"../{i18n.LANG_PATH[L]}"
            if L == lang:
                href = "./"
        cur = ' aria-current="true"' if L == lang else ""
        items.append(f'<a href="{href}" hreflang="{L}"{cur}>{esc(i18n.LANG_NAMES[L])}</a>')
    return '<div class="langbar">' + "".join(items) + "</div>"




def render_page(lang: str, rows: list, featured: list, by_cat: dict,
                cats: list, json_ld: str) -> str:
    ch = i18n.CHROME[lang]
    meta = i18n.STORE_META[lang]
    prefix = "../" if lang != "en" else ""
    nav = [f'<button class="chip on" data-filter="all">{esc(ch["all"])}</button>',
           f'<button class="chip" data-filter="Featured">{esc(ch["featured"])}</button>']
    for c in cats:
        local = i18n.CATEGORIES[lang].get(c, c)
        nav.append(f'<button class="chip" data-filter="{esc(local)}">{esc(local)}</button>')
    nav.append(f'<a class="chip" href="{prefix}shirts.html">Shirts &amp; Merch</a>')
    sections = [section_html("Featured", featured, lang, feat=True)]
    # Category sections include featured products too (as dup cards), so a
    # flagship is findable by scrolling its category, not only on the
    # Featured shelf. The filter JS shows exactly one copy per view.
    dup_handles = {r["handle"] for r in featured}
    for c in cats:
        sections.append(section_html(c, by_cat[c], lang,
                                     dup_handles=dup_handles))
    ld = f'<script type="application/ld+json">\n{json_ld}\n</script>\n' if lang == "en" else ""
    rel_root = "./" if lang == "en" else "../"
    return f'''<!DOCTYPE html>
<!-- Generated by build_store.py from products.csv — edit the CSV, not this file. -->
<html lang="{lang}">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{esc(meta["title"])}</title>
<meta name="description" content="{esc(meta["desc"])}">
<link rel="canonical" href="{esc(lang_url(lang))}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Lee Brower Storefront">
<meta property="og:title" content="{esc(meta["title"])}">
<meta property="og:description" content="{esc(meta["desc"])}">
<meta property="og:url" content="{esc(lang_url(lang))}">
<meta property="og:image" content="{SITE_BASE}/covers/contractoros.webp">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{esc(meta["title"])}">
<meta name="twitter:description" content="{esc(meta["desc"])}">
<meta name="twitter:image" content="{SITE_BASE}/covers/contractoros.webp">
{hreflang_links()}
{ld}<script src="https://gumroad.com/js/gumroad.js"></script>
<style>{CSS}</style>
</head>
<body>
{langbar_html(lang)}
<header class="hero">
<img class="hero-bg" src="{prefix}{HERO_IMG}" alt="" fetchpriority="high">
<div class="hero-shade"></div>
<div class="hero-inner">
<img class="mark" src="{prefix}{LOGO_IMG}" alt="Lee Brower — hard hat logo" width="184" height="184">
<h1>Lee Brower <span>Storefront</span></h1>
<p class="tagline">{esc(ch["tagline"])}</p>
<p class="hero-meta">{esc(meta["hero_meta"].format(n=len(rows)))}</p>
<div style="margin:1.2rem auto 0;max-width:860px;background:rgba(23,28,36,.92);border:2px solid #d4a94e;border-radius:14px;padding:1rem">
<p style="font-size:1.35rem;font-weight:800;color:#fff">🐿️ Nutty Buddy Merch — now live on NinjaPOD</p>
<p style="color:#d7dce6;margin:.4rem 0 .8rem">The real Nutty, face on the front, tail on the back. Tees, hoodies, totes, caps &amp; more — printed to order, shipped to you.</p>
<p><a href="https://stores.ninjapod.com/nutty-buddy-merch" style="display:inline-block;background:#d4a94e;color:#111;font-weight:800;padding:.7rem 1.2rem;border-radius:8px;text-decoration:none;margin:.2rem">Shop Nutty Buddy Merch on NinjaPOD</a> <a href="{prefix}shirts.html" style="display:inline-block;background:#232a36;color:#fff;font-weight:700;padding:.7rem 1.2rem;border-radius:8px;text-decoration:none;margin:.2rem">See all shirts &amp; merch</a></p>
<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:.7rem;margin-top:1rem;text-align:left">
<a href="https://stores.ninjapod.com/nutty-buddy-merch" style="color:#fff;text-decoration:none"><img src="{prefix}merch/shirts/nutty-face-tail-tee.webp" alt="Nutty Buddy Face and Tail Tee" style="width:100%;border-radius:8px"><br><strong>Nutty Face &amp; Tail Tee</strong><br><span style="color:#d4a94e;font-weight:700">$29.99 — Buy now</span></a>
<a href="https://stores.ninjapod.com/nutty-buddy-merch" style="color:#fff;text-decoration:none"><img src="{prefix}merch/shirts/nutty-face-tail-hoodie.webp" alt="Nutty Buddy Face and Tail Hoodie" style="width:100%;border-radius:8px"><br><strong>Nutty Face &amp; Tail Hoodie</strong><br><span style="color:#d4a94e;font-weight:700">$47.99 — Buy now</span></a>
<a href="https://stores.ninjapod.com/nutty-buddy-merch" style="color:#fff;text-decoration:none"><img src="{prefix}merch/shirts/nutty-face-tail-tote.webp" alt="Nutty Buddy Face and Tail Tote Bag" style="width:100%;border-radius:8px"><br><strong>Nutty Face &amp; Tail Tote</strong><br><span style="color:#d4a94e;font-weight:700">$27.99 — Buy now</span></a>
</div></div>
<div class="searchbar"><input id="search" type="search" placeholder="{esc(ch["search_ph"])}" aria-label="{esc(ch["search_label"])}"></div>
</div>
</header>
<nav class="cats" aria-label="{esc(ch["cats_label"])}"><div class="cats-in">{''.join(nav)}</div></nav>
<main id="store">
{''.join(sections)}{guides_section_html() if lang == "en" else ""}{blog_section_html() if lang == "en" else ""}
<p class="noresults" id="noresults">{esc(ch["noresults"])}</p>
</main>
<footer>
<div class="foot-in">
<p>{esc(ch["footer_prices"])} <a href="{rel_root}terms.html">{esc(ch["footer_terms"])}</a> · <a href="{rel_root}products/merch.html">{esc(ch["footer_merch"])}</a> · {esc(ch["footer_hub_pre"])}<a href="https://wadebrower792.github.io/lee-brower-store/">{esc(ch["footer_hub"])}</a>.</p>
</div>
</footer>
<script>{JS}</script>
</body>
</html>
'''


# --- Shirts & Merch page (Lee, Dec 31 2026) -------------------------------
# Every shirt mockup gets a spot on the storefront. Cards show the
# suggested price; buy buttons stay in an honest "Dropping soon" state
# until QUICKSTORE_URL (top of this file) is set to Lee's NinjaPOD
# Quick Store URL — that one swap turns every buy button live.
SHIRT_GROUPS = [
    ("Blue-Collar Brotherhood & Carpenter", [
        ("built-by-hand-tee", "Built By Hand Tee — Black", "Eagle over the flag gripping hammer and wrench. Faith, family, truth. Chest print front, big graphic back.", "$29.99"),
        ("built-by-hand-hoodie", "Built By Hand Hoodie — Black", "Same original eagle artwork on a black hoodie (graphic shown). Chest front, big graphic back.", "$47.99"),
        ("my-office-tee", "I'll Be In My Office Tee — Black", "I'll be in my office — the shop. Crossed hammer, saw and square. Master carpenter.", "$27.99"),
        ("my-office-hoodie", "I'll Be In My Office Hoodie — Black", "Same carpenter artwork on a black hoodie (graphic shown).", "$44.99"),
        ("master-built-tee", "Master Built Tee — Black", "Master Built, carpenter by trade. Blue-Collar Brotherhood.", "$27.99"),
        ("built-it-myself-tee", "Built It Myself Tee — Black", "Built it myself — trade pride. Blue-Collar Brotherhood.", "$27.99"),
        ("measure-twice-cut-once-tee", "Measure Twice Cut Once Tee — Black", "Measure twice, cut once. Blue-Collar Brotherhood.", "$27.99"),
        ("raised-by-builders-tee", "Raised By Builders Tee — Black", "Raised by builders — hard work is heritage. Blue-Collar Brotherhood.", "$27.99"),
        ("square-it-build-it-sign-it-tee", "Square It Build It Sign It Tee — Black", "Square it. Build it. Sign it. Do the work right.", "$27.99"),
        ("master-built-hoodie", "Master Built Hoodie — Black", "Master Built, carpenter by trade, on a black hoodie (graphic shown). Blue-Collar Brotherhood.", "$44.99"),
        ("built-it-myself-hoodie", "Built It Myself Hoodie — Black", "Built it myself — trade pride, on a black hoodie (graphic shown). Blue-Collar Brotherhood.", "$44.99"),
        ("measure-twice-cut-once-hoodie", "Measure Twice Cut Once Hoodie — Black", "Measure twice, cut once, on a black hoodie (graphic shown). Blue-Collar Brotherhood.", "$44.99"),
        ("raised-by-builders-hoodie", "Raised By Builders Hoodie — Black", "Raised by builders — hard work is heritage, on a black hoodie (graphic shown). Blue-Collar Brotherhood.", "$44.99"),
        ("square-it-build-it-sign-it-hoodie", "Square It Build It Sign It Hoodie — Black", "Square it. Build it. Sign it. Do the work right, on a black hoodie (graphic shown).", "$44.99"),
    ]),
    ("Valentine's Day — Order by February 1", [
        ("valentine-nuts-about-you-tee", "I'm Nuts About You Tee — Black", "80s school Valentine card front with the real Nutty, To/From card back. Order by February 1 for Valentine's delivery.", "$27.99"),
        ("valentine-nuts-about-you-hoodie", "I'm Nuts About You Hoodie — Black", "Same Nutty Valentine card front and To/From back on a black hoodie. Order by February 1.", "$44.99"),
        ("valentine-sweetest-nut-tee", "You're the Sweetest Nut in the Tree Tee — Black", "Nutmeg Valentine card front, To/From card back. Order by February 1 for Valentine's delivery.", "$27.99"),
        ("valentine-nutty-about-each-other-tee", "Nutty About Each Other Tee — Black", "Nutty and Nutmeg couple Valentine card front, To/From back. Order by February 1.", "$27.99"),
        ("valentine-nutty-about-each-other-hoodie", "Nutty About Each Other Hoodie — Black", "Nutty and Nutmeg couple card front and To/From back on a black hoodie. Order by February 1.", "$44.99"),
        ("valentine-love-never-fails-tee", "Love Never Fails Tee — Black", "1 Corinthians 13:8 Valentine card front, To/From card back. Order by February 1.", "$27.99"),
        ("valentine-love-never-fails-hoodie", "Love Never Fails Hoodie — Black", "1 Corinthians 13:8 card front and To/From back on a black hoodie. Order by February 1.", "$44.99"),
        ("valentine-so-loved-tee", "So Loved Tee — Black", "John 3:16 Valentine card front, To/From card back. Order by February 1.", "$27.99"),
        ("valentine-be-my-valentine-tee", "Be My Valentine Retro Tee — Black", "80s rainbow school-card front, To/From card back. Order by February 1.", "$27.99"),
        ("valentine-lets-get-nuts-tee", "Let's Get Nuts Be Mine Tee — Black", "Nutty Valentine card front, To/From card back. Order by February 1.", "$27.99"),
        ("valentine-you-nailed-it-tee", "You Nailed It Valentine Tee — Black", "Carpenter Valentine card front, To/From card back. Built to last. Order by February 1.", "$27.99"),
    ]),
    ("Faith & Trade", [
        ("iron-sharpens-iron", "Iron Sharpens Iron Tee", "Proverbs 27:17 trade badge — crossed framing hammers over a saw blade."),
        ("hard-hat-skull", "Hard Hat Required Tee", "Dirt Under My Nails skull in a battered hard hat, crossed hammer and wrench."),
        ("american-craftsman", "American Craftsman Tee", "Distressed flag wrapped around a framing hammer and level."),
        ("god-builds-here", "God Builds Here Tee", "Matthew 7:24 — black hard hat with a glowing golden cross."),
        ("built-from-ground-up", "Built from the Ground Up Tee", "Excavator digging against a blazing sunset, for operators and dirt workers."),
        ("king-of-kings", "King of Kings Tee", "Bold collegiate lettering, hazard stripes, golden crown."),
        ("built-on-the-rock", "Built on the Rock Tee", "Matthew 7:24 — a house on a rock foundation at sunrise."),
        ("american-trade-strong", "American Made Trade Strong Tee", "Trade-pride badge for the crew that builds America."),
        ("armor-of-god", "Armor of God Tee", "Ephesians 6 — put on the full armor."),
        ("built-in-america-1776-2026-tee", "Built in America 1776–2026 Tee — Black", "250 years of builders. Built by hand, proud of it — master carpenter edition.", "$29.99"),
        ("hold-my-sweet-tea-tee", "Hold My Sweet Tea Tee — Black", "Hold my sweet tea, I got a board to cut. Southern built, sawdust proud.", "$27.99"),
        ("faith-tote-colossians-3-23", "Built by Hand, Worked by Faith Tote Bag", "Natural canvas tote — Colossians 3:23. Faith, family, truth.", "$24.99"),
    ]),
    ("GROSS MODE", [
        ("001-construction-lee", "GROSS MODE 001 — Construction Lee", "Series One. Measure twice, make a mess once!", "$29.99"),
        ("002-cyber-cindy", "GROSS MODE 002 — Cyber Cindy", "Series One, original GROSS MODE character.", "$29.99"),
        ("003-drone-danny", "GROSS MODE 003 — Drone Danny", "Series One, original GROSS MODE character.", "$29.99"),
        ("004-weldin-wally", "GROSS MODE 004 — Weldin' Wally", "Series One, original GROSS MODE character.", "$29.99"),
        ("005-demolition-diva", "GROSS MODE 005 — Demolition Diva", "Series One, original GROSS MODE character.", "$29.99"),
        ("006-roofin-ricky", "GROSS MODE 006 — Roofin' Ricky", "Series One, original GROSS MODE character.", "$29.99"),
        ("007-pipe-dreamin-pam", "GROSS MODE 007 — Pipe Dreamin' Pam", "Series One, original GROSS MODE character.", "$29.99"),
        ("008-hackin-hank", "GROSS MODE 008 — Hackin' Hank", "Series One, original GROSS MODE character.", "$29.99"),
        ("009-safety-sam", "GROSS MODE 009 — Safety Sam", "Series One, original GROSS MODE character.", "$29.99"),
    ]),
    ("Siteworx", [
        ("01-classic-logo-white", "Siteworx Classic Logo Tee — White", "Siteworx Southern Division, Milton, Florida. Company logo front."),
        ("02-classic-logo-navy", "Siteworx Classic Logo Tee — Navy", "Siteworx Southern Division, Milton, Florida. Company logo front."),
        ("03-services-stack-black", "Siteworx Services Stack Tee — Black", "Concrete · Demolition · Civil · Excavation."),
        ("04-night-pour-black", "Siteworx Night Pour Tee — Black", "Night slab pour under the work lights, company logo."),
        ("05-excavation-grey", "Siteworx Excavation Tee — Grey", "Excavator bucket dumping red dirt, company logo."),
        ("06-badge-white", "Siteworx Badge Tee — White", "Circular company badge, logo center."),
    ]),
    ("Nutty & Nutmeg", [
        ("nutty-buddy-1-black-tee", "Nutty Buddy Tee — Black", "The real Nutty, Lee's squirrel. Help me buy my nuts.", "$27.99"),
        ("nutty-buddy-2-navy-hoodie", "Nutty Buddy Hoodie — Navy", "The real Nutty on a pullover hoodie.", "$44.99"),
        ("nutty-buddy-1-navy-hoodie", "Nutty Buddy Hoodie — Navy (Profile)", "The real Nutty in profile on a pullover hoodie. Help me buy my nuts.", "$44.99"),
        ("nutty-buddy-2-canvas-tote", "Nutty Buddy Tote Bag", "The real Nutty on a canvas tote.", "$24.99"),
        ("nutty-buddy-3-canvas-tote", "Nutty Buddy Tote Bag — Snack Time", "Nutty with a snack, canvas tote.", "$24.99"),
        ("nutty-buddy-4-green-cap", "Nutty Buddy Cap — Green", "Nutty head-perch on a green cap.", "$29.99"),
        ("nutmeg-golden-acorn-black-tee", "Nutmeg Golden Acorn Tee — Black", "Nutmeg from the Nutty & Nutmeg cartoons.", "$27.99"),
        ("nutmeg-picnic-black-tee", "Nutmeg Picnic Tee — Black", "Nutmeg picnic art from the cartoons.", "$27.99"),
        ("nutmeg-picnic-navy-hoodie", "Nutmeg Picnic Hoodie — Navy", "Nutmeg picnic art on a pullover hoodie.", "$44.99"),
        ("nutmeg-shares-canvas-tote", "Nutmeg Shares Tote Bag", "Nutmeg shares, canvas tote.", "$24.99"),
        ("nutmeg-prays-green-cap", "Nutmeg Prays Cap — Green", "Nutmeg prays, green cap.", "$29.99"),
        ("i-heart-squirrels-black-tee", "I Heart Squirrels Tee — Black", "Nutty facing forward. I heart squirrels.", "$27.99"),
        ("i-heart-nutty-buddy-navy-hoodie", "I Heart Nutty Buddy Hoodie — Navy", "Nutty facing forward on a pullover hoodie.", "$44.99"),
        ("help-me-buy-my-nuts-tote", "Help Me Buy My Nuts Tote Bag", "Nutty Buddy canvas tote.", "$24.99"),
        ("certified-nut-inspector-black-tee", "Certified Nut Inspector Tee — Black", "Nutty, Badge No. 001.", "$27.99"),
        ("nuttys-nest-navy-hoodie", "Nutty's Nest Hoodie — Navy", "Home is where Nutty perches.", "$44.99"),
        ("got-nuts-tote", "Got Nuts? Tote Bag", "Nutty Buddy canvas tote.", "$24.99"),
        ("squirrel-dad-black-tee", "Squirrel Dad Tee — Black", "Raised by a squirrel.", "$27.99"),
        ("help-me-buy-my-nuts-black-tee", "Help Me Buy My Nuts Tee — Black", "Nutty himself, with one simple request. Help me buy my nuts.", "$27.99"),
        ("got-nuts-black-tee", "Got Nuts? Tee — Black", "Nutty turned around, asking the important question. Got nuts?", "$27.99"),
        ("tail-up-worries-down-navy-hoodie", "Tail Up, Worries Down Hoodie — Navy", "Nutty Buddy pullover hoodie.", "$44.99"),
        ("nutty-face-tail-tee-front-back", "Nutty Face & Tail Tee — Black", "Nutty's face on the front, his tail on the back.", "$27.99"),
        ("nutty-face-tail-hoodie-front-back", "Nutty Face & Tail Hoodie — Navy", "Nutty's face on the front, his tail on the back.", "$44.99"),
        ("nutty-cutout-navy-hoodie", "Nutty Cutout Hoodie — Navy", "Just Nutty himself, no background, printed on a pullover hoodie.", "$44.99"),
        ("nutty-cutout-tail-black-tee", "Nutty Cutout Tail Tee — Black", "Just Nutty and that tail, no background.", "$27.99"),
        ("nutty-cutout-canvas-tote", "Nutty Cutout Tote Bag", "Just Nutty himself on a canvas tote, no background.", "$24.99"),
        ("nutty-cutout-tail-grey-hoodie", "Nutty Cutout Tail Hoodie — Grey", "Nutty's tail down the front of a grey pullover hoodie.", "$44.99"),
        ("nutty-everything-black-tee", "Nutty Buddy Face Tee — Black", "Nutty staring straight at you, just the squirrel, no background.", "$27.99"),
        ("nutty-everything-navy-hoodie", "Nutty Buddy Face Hoodie — Navy", "Nutty staring straight at you on a pullover hoodie.", "$44.99"),
        ("nutty-everything-grey-crewneck", "Nutty Buddy Crewneck — Grey", "Nutty in profile on a crewneck sweatshirt.", "$39.99"),
        ("nutty-everything-green-longsleeve", "Nutty Buddy Long Sleeve — Green", "Nutty's face on a long-sleeve tee.", "$34.99"),
        ("nutty-everything-white-tank", "Nutty Buddy Tank — White", "Nutty profile on a tank top.", "$24.99"),
        ("nutty-everything-kids-tee", "Nutty Buddy Kids Tee — Red", "Nutty's face on a kids tee.", "$24.99"),
        ("nutty-everything-womens-tee", "Nutty Buddy Women's Tee — Purple", "Nutty's face on a women's tee.", "$27.99"),
        ("nutty-everything-navy-polo", "Nutty Buddy Polo — Navy", "Nutty profile on a polo shirt.", "$39.99"),
        ("nutty-everything-black-jacket", "Nutty Buddy Jacket — Black", "Nutty in profile on a zip jacket.", "$54.99"),
        ("nutty-everything-canvas-tote", "Nutty Buddy Face Tote Bag", "Nutty staring straight at you on a canvas tote.", "$24.99"),
        ("nutty-everything-green-cap", "Nutty Buddy Face Cap — Green", "Nutty profile on a green cap.", "$29.99"),
        ("nutty-face-front-tail-back-tee", "Nutty Face Front Tail Back Tee", "His face staring at you on the front, his back and tail on the back.", "$29.99"),
        ("nutty-face-front-tail-back-hoodie", "Nutty Face Front Tail Back Hoodie", "His face on the front, his back and tail on the back of the hoodie.", "$47.99"),
        ("nutty-face-tail-tee", "Nutty Buddy Face & Tail Tee", "His face staring at you on the front, his back and tail on the back. Nutty Buddy.", "$29.99"),
        ("nutty-face-tail-hoodie", "Nutty Buddy Face & Tail Hoodie", "Face on the front, back and tail on the back of the hoodie.", "$47.99"),
        ("nutty-face-tail-crewneck", "Nutty Buddy Face & Tail Crewneck", "Face on the front, back and tail on the back.", "$42.99"),
        ("nutty-face-tail-longsleeve", "Nutty Buddy Face & Tail Long Sleeve", "Face on the front, back and tail on the back.", "$37.99"),
        ("nutty-face-tail-tank", "Nutty Buddy Face & Tail Tank", "Face on the front, back and tail on the back.", "$27.99"),
        ("nutty-face-tail-kids-tee", "Nutty Buddy Face & Tail Kids Tee", "Face on the front, back and tail on the back.", "$27.99"),
        ("nutty-face-tail-womens-tee", "Nutty Buddy Face & Tail Women's Tee", "Face on the front, back and tail on the back.", "$27.99"),
        ("nutty-face-tail-polo", "Nutty Buddy Face & Tail Polo", "Face on the front, back and tail on the back.", "$42.99"),
        ("nutty-face-tail-jacket", "Nutty Buddy Face & Tail Jacket", "Face on the front, back and tail on the back.", "$57.99"),
        ("nutty-face-tail-tote", "Nutty Buddy Face & Tail Tote Bag", "His face on one side, his back and tail on the other.", "$27.99"),
        ("nutty-face-tail-cap", "Nutty Buddy Face Cap", "Nutty Buddy staring straight at you on a cap.", "$29.99"),
    ]),
]


# Slugs actually live/buyable in the NinjaPOD Quick Store (Dec 31 2026).
# Only these get live buy buttons — no false advertising for the rest.
LIVE_SHIRT_SLUGS = {
    "nutty-face-tail-tee", "nutty-face-tail-hoodie",
    "nutty-face-tail-crewneck", "nutty-face-tail-longsleeve",
    "nutty-face-tail-tank", "nutty-face-tail-kids-tee",
    "nutty-face-tail-womens-tee", "nutty-face-tail-polo",
    "nutty-face-tail-jacket", "nutty-face-tail-tote",
    "nutty-face-tail-cap",
    # Faith/trade 6 (tee+hoodie live Dec 31 2026)
    "iron-sharpens-iron", "hard-hat-skull", "american-craftsman",
    "god-builds-here", "built-from-ground-up", "king-of-kings",
    # Siteworx 6 (tee+hoodie live Dec 31 2026)
    "01-classic-logo-white", "02-classic-logo-navy",
    "03-services-stack-black", "04-night-pour-black",
    "05-excavation-grey", "06-badge-white",
    # Nutmeg Shares line live (tee/hoodie/sweatshirt/kids/cap/tote);
    # only the matching card gets a buy button — golden-acorn/picnic/
    # prays cards stay dropping-soon until those designs load.
    "nutmeg-shares-canvas-tote",
    # GROSS MODE Series One 9 front/back tees live Dec 31 2026 ($29.99)
    "001-construction-lee", "002-cyber-cindy", "003-drone-danny",
    "004-weldin-wally", "005-demolition-diva", "006-roofin-ricky",
    "007-pipe-dreamin-pam", "008-hackin-hank", "009-safety-sam",
    # Route A humor/faith/patriotic/southern live Jan 1 2027
    "help-me-buy-my-nuts-black-tee", "certified-nut-inspector-black-tee",
    "squirrel-dad-black-tee", "got-nuts-black-tee",
    "built-in-america-1776-2026-tee", "hold-my-sweet-tea-tee",
    "faith-tote-colossians-3-23",
    # Valentine's Day 8 tees + 3 hoodies live Jan 1 2027
    "valentine-nuts-about-you-tee", "valentine-nuts-about-you-hoodie",
    "valentine-sweetest-nut-tee", "valentine-nutty-about-each-other-tee",
    "valentine-nutty-about-each-other-hoodie",
    "valentine-love-never-fails-tee", "valentine-love-never-fails-hoodie",
    "valentine-so-loved-tee", "valentine-be-my-valentine-tee",
    "valentine-lets-get-nuts-tee", "valentine-you-nailed-it-tee",
    # Built By Hand + My Office + Blue-Collar Brotherhood live Jan 1 2027
    "built-by-hand-tee", "built-by-hand-hoodie",
    "my-office-tee", "my-office-hoodie",
    "master-built-tee", "built-it-myself-tee",
    "measure-twice-cut-once-tee", "raised-by-builders-tee",
    "square-it-build-it-sign-it-tee",
    # Blue-Collar Brotherhood hoodies live Jan 1 2027 ($44.99)
    "master-built-hoodie", "built-it-myself-hoodie",
    "measure-twice-cut-once-hoodie", "raised-by-builders-hoodie",
    "square-it-build-it-sign-it-hoodie",
}

# Direct NinjaPOD product pages where known (Valentine's, Jan 1 2027);
# other live cards link to the store front.
LIVE_PRODUCT_URLS = {
    "valentine-nuts-about-you-tee": QUICKSTORE_URL + "/products/f8d610eb-35eb-43b3-9b4c-141c8b935b42",
    "valentine-nuts-about-you-hoodie": QUICKSTORE_URL + "/products/062b7cb6-19df-4acd-933a-2ce79433dc39",
    "valentine-sweetest-nut-tee": QUICKSTORE_URL + "/products/6b29749d-3038-49f1-a8e9-19bcb082c613",
    "valentine-nutty-about-each-other-tee": QUICKSTORE_URL + "/products/f5d66e80-272d-4f05-8060-7f4a5e89a172",
    "valentine-nutty-about-each-other-hoodie": QUICKSTORE_URL + "/products/564174fd-7210-4c0e-94e4-2bf28524bfe3",
    "valentine-love-never-fails-tee": QUICKSTORE_URL + "/products/e047f820-66ac-456c-99ef-b69793357b25",
    "valentine-love-never-fails-hoodie": QUICKSTORE_URL + "/products/13341069-d0d0-4e42-9979-579579bee699",
    "valentine-so-loved-tee": QUICKSTORE_URL + "/products/493e5ae7-8ffb-4198-b143-ee0c2ec777c2",
    "valentine-be-my-valentine-tee": QUICKSTORE_URL + "/products/9de63a5b-95eb-4629-92da-ebe5d04281fd",
    "valentine-lets-get-nuts-tee": QUICKSTORE_URL + "/products/0c7f8fd2-5297-4a5f-bfba-215fee446653",
    "valentine-you-nailed-it-tee": QUICKSTORE_URL + "/products/a19520c9-b236-4d0a-91f6-5a63c4faf0a1",
    "built-by-hand-tee": QUICKSTORE_URL + "/products/7a025213-384d-43cd-ab3a-7d5e49088ecc",
    "built-by-hand-hoodie": QUICKSTORE_URL + "/products/f1a509b5-e568-4006-b408-abb97f55e488",
    "my-office-tee": QUICKSTORE_URL + "/products/a95ab801-1ea6-4817-a012-03bc66204a4d",
    "my-office-hoodie": QUICKSTORE_URL + "/products/6b20255e-7228-466b-a8d7-53d3b3462ddf",
    "master-built-tee": QUICKSTORE_URL + "/products/682fe084-14c4-46eb-a82e-f0be3240b858",
    "built-it-myself-tee": QUICKSTORE_URL + "/products/18311fbe-1b48-4a4d-a63b-9c9eb5e09e8e",
    "measure-twice-cut-once-tee": QUICKSTORE_URL + "/products/14ce08bf-ee7a-4f6f-872d-5bc6f9cdbd8d",
    "raised-by-builders-tee": QUICKSTORE_URL + "/products/637330d0-9a1b-4b5c-a0e2-1a3f7d53a4b3",
    "square-it-build-it-sign-it-tee": QUICKSTORE_URL + "/products/21a58301-a3cd-4bd9-81ab-d3d6d0efc6b3",
    "master-built-hoodie": QUICKSTORE_URL + "/products/7efcb865-fa8b-41a8-ac79-735153eed56d",
    "built-it-myself-hoodie": QUICKSTORE_URL + "/products/3a8f7657-1bd7-4d51-996c-c091fa23fda4",
    "measure-twice-cut-once-hoodie": QUICKSTORE_URL + "/products/00e60828-a71a-475c-b90b-450e8899dc6e",
    "raised-by-builders-hoodie": QUICKSTORE_URL + "/products/9e1ca79f-ce43-41e2-b9e1-d68cf7b449da",
    "square-it-build-it-sign-it-hoodie": QUICKSTORE_URL + "/products/46a83e18-33ce-4fb6-91f3-c1ff2bdc9681",
}


def write_shirts() -> int:
    note = ("Live now: Built By Hand, I'll Be In My Office, the Blue-Collar Brotherhood tees and hoodies, the Valentine's Day card shirts (order by February 1 for Valentine's delivery), Nutty Buddy Face & Tail, Nutmeg Shares, the "
            "faith & trade tees, the Nutty humor tees, Built in America, "
            "Hold My Sweet Tea, the faith tote, Siteworx company shirts, "
            "and GROSS MODE "
            "Series One front/back tees — printed "
            "to order and shipped by NinjaPOD, pick your size at "
            "checkout. Cards marked dropping soon load into the store "
            "next.")
    sections = []
    total = 0
    # Nutty first (Lee Dec 31 2026); live face/tail 11 first within it;
    # duplicate dropping-soon face/tail variants removed.
    _dupes = {"nutty-face-tail-tee-front-back",
              "nutty-face-tail-hoodie-front-back",
              "nutty-face-front-tail-back-tee",
              "nutty-face-front-tail-back-hoodie"}
    _live_order = ["nutty-face-tail-tee", "nutty-face-tail-hoodie",
                   "nutty-face-tail-crewneck", "nutty-face-tail-longsleeve",
                   "nutty-face-tail-tank", "nutty-face-tail-kids-tee",
                   "nutty-face-tail-womens-tee", "nutty-face-tail-polo",
                   "nutty-face-tail-jacket", "nutty-face-tail-tote",
                   "nutty-face-tail-cap"]
    _groups = sorted(SHIRT_GROUPS,
                     key=lambda g: 0 if g[0] == "Nutty & Nutmeg" else (1 if g[0].startswith("Valentine") else 2))
    for group, items in _groups:
        items = [i for i in items if i[0] not in _dupes]
        if group == "Nutty & Nutmeg":
            items = sorted(items, key=lambda i: _live_order.index(i[0])
                           if i[0] in _live_order else 99)
        cards = []
        for item in items:
            slug, name, desc = item[:3]
            price = item[3] if len(item) > 3 else SHIRT_PRICE
            total += 1
            is_live = slug in LIVE_SHIRT_SLUGS and bool(QUICKSTORE_URL)
            btn_href = LIVE_PRODUCT_URLS.get(slug, QUICKSTORE_URL) if is_live else "./"
            btn_text = "Buy now — NinjaPOD store" if is_live else "Dropping soon — watch the store"
            cards.append(
                f'<div class="card"><div class="shot">'
                f'<img src="merch/shirts/{slug}.webp" alt="{esc(name)} mockup" '
                f'loading="lazy" decoding="async"></div>'
                f'<h3>{esc(name)}</h3><p>{esc(desc)}</p>'
                f'<div class="price">{price}</div>'
                f'<a class="go" href="{esc(btn_href)}">{btn_text}</a></div>')
        sections.append(
            f'<h2 class="sec">{esc(group)}</h2>'
            f'<div class="grid">{"".join(cards)}</div>')
    page = f"""<!DOCTYPE html>
<!-- Generated by build_store.py — shirt data lives in SHIRT_GROUPS there. -->
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Nutty Buddy Merch on NinjaPOD — Shirts &amp; Merch — Lee Brower Storefront</title>
<meta name="description" content="Nutty Buddy Merch live on NinjaPOD: the real Nutty face-and-tail tees, hoodies, totes and caps, plus Nutmeg, faith and trade, GROSS MODE and Siteworx shirts. Printed to order.">
<link rel="canonical" href="{SITE_BASE}/shirts.html">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Lee Brower Storefront">
<meta property="og:title" content="Nutty Buddy Merch on NinjaPOD — Lee Brower Storefront">
<meta property="og:description" content="The real Nutty, face front and tail back — live now on NinjaPOD, plus faith, GROSS MODE and Siteworx shirts.">
<meta property="og:url" content="{SITE_BASE}/shirts.html">
<meta property="og:image" content="{SITE_BASE}/merch/shirts/nutty-face-tail-tee.webp">
<meta name="twitter:card" content="summary_large_image">
<style>:root{{--bg:#0e1116;--card:#171c24;--gold:#d4a94e;--txt:#eef1f6;--mut:#9aa3b2}}
*{{box-sizing:border-box;margin:0;padding:0}}
body{{background:var(--bg);color:var(--txt);font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;line-height:1.6;padding:0 0 4rem}}
header{{max-width:1100px;margin:0 auto;padding:3rem 1.25rem 2rem;text-align:center}}
header h1{{font-size:2rem;letter-spacing:.5px}}header h1 span{{color:var(--gold)}}
header p{{color:var(--mut);max-width:680px;margin:1rem auto 0}}
main{{max-width:1100px;margin:0 auto;padding:0 1.25rem}}
h2.sec{{margin:2.4rem 0 1rem;font-size:1.35rem;border-bottom:2px solid var(--gold);display:inline-block;padding-bottom:.25rem}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:1rem}}
.card{{background:var(--card);border:1px solid #232a36;border-radius:10px;padding:1.2rem;display:flex;flex-direction:column}}
.card .shot{{margin:-1.2rem -1.2rem 1.05rem;border-radius:10px 10px 0 0;overflow:hidden;background:#131820}}
.card .shot img{{display:block;width:100%;height:auto}}
.card h3{{font-size:1.05rem;margin-bottom:.4rem}}
.card p{{color:var(--mut);font-size:.92rem;flex:1}}
.price{{color:var(--gold);font-weight:700;font-size:1.1rem;margin:.7rem 0}}
.card a.go{{background:#232a36;color:var(--txt);text-align:center;padding:.65rem;border-radius:7px;text-decoration:none;font-weight:600}}
.card a.go:hover{{background:var(--gold);color:#111}}
.crumb{{max-width:1100px;margin:0 auto;padding:1.2rem 1.25rem 0;color:var(--mut);font-size:.9rem}}
.crumb a{{color:var(--gold);text-decoration:none}}
footer{{max-width:1100px;margin:3rem auto 0;padding:0 1.25rem;color:var(--mut);font-size:.85rem}}
footer a{{color:var(--gold);text-decoration:none}}
</style>
</head>
<body>
<nav class="crumb"><a href="./">Lee Brower Storefront</a> · Shirts &amp; Merch</nav>
<header><h1>Nutty Buddy <span>Merch</span></h1>
<div style="margin:1rem auto;max-width:760px;background:#171c24;border:2px solid var(--gold);border-radius:14px;padding:1.1rem">
<p style="font-size:1.25rem;font-weight:800">🐿️ Nutty Buddy Merch is live on NinjaPOD</p>
<p style="margin:.5rem 0">Help me buy my nuts — tees, hoodies, totes, caps and more, printed to order and shipped by NinjaPOD.</p>
<p><a href="https://stores.ninjapod.com/nutty-buddy-merch" style="display:inline-block;background:var(--gold);color:#111;font-weight:800;padding:.7rem 1.2rem;border-radius:8px;text-decoration:none">Shop the NinjaPOD store</a></p></div>
<p>{note}</p></header>
<main>
{"".join(sections)}
<p style="margin-top:2rem"><a href="./" style="color:var(--gold)">← Back to all products</a> · <a href="products/merch.html" style="color:var(--gold)">More merch &amp; physical goods</a></p>
</main>
<footer>Lee Brower Storefront — <a href="./">all products</a> · <a href="https://wadebrower.gumroad.com/">Gumroad store</a> · <a href="terms.html">House Terms</a></footer>
</body>
</html>
"""
    (ROOT / "shirts.html").write_text(page, encoding="utf-8")
    return total



def main() -> None:
    rows = [r for r in csv.DictReader(CSV_PATH.open(newline="", encoding="utf-8"))
            if r["status"] == "live"]
    featured = sorted([r for r in rows if r["featured"] == "true"],
                      key=lambda r: -price_num(r))
    # Category sections include featured rows too (rendered as dup cards);
    # the filter JS guarantees one visible copy per view.
    by_cat = {}
    for r in rows:
        by_cat.setdefault(r["category"], []).append(r)
    cats = [c for c in CATEGORY_ORDER if c in by_cat] + \
           [c for c in by_cat if c not in CATEGORY_ORDER]
    for c in cats:
        by_cat[c].sort(key=lambda r: int(r["sort_order"]))

    json_ld = store_jsonld(rows)
    for lang in i18n.LANGS:
        page = render_page(lang, rows, featured, by_cat, cats, json_ld)
        if lang == "en":
            out = ROOT / "index.html"
        else:
            out = ROOT / i18n.LANG_PATH[lang] / "index.html"
            out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(page, encoding="utf-8")
        print(f"generated {out.relative_to(ROOT)}: {len(page.encode('utf-8'))} bytes")

    n_shirts = write_shirts()
    print(f"generated shirts.html: {n_shirts} shirts")
    write_guides()
    write_blogs()
    n_urls = write_sitemap(rows)
    write_robots()
    print(f"generated sitemap.xml: {n_urls} URLs (canonical set + hreflang alternates)")
    print(f"generated robots.txt")
    print(f"cards per page: {len(rows) + len(featured)} rendered ({len(rows)} products, {len(featured)} also in categories, {len(cats)} categories)")


if __name__ == "__main__":
    main()
