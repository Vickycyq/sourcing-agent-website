#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Drip-feed publisher for the Offline Markets & Industrial Clusters series.

The 39 guides live in .queue/pristine/. A slug only goes live when it is
listed in .queue/state.json -> published with a date. Every sync rebuilds
the cluster pages from the pristine copies, so the whole set stays
deterministic no matter how many batches have run.

Usage:
  python3 scripts/publish_queue.py status
  python3 scripts/publish_queue.py sync            # rebuild indexes only
  python3 scripts/publish_queue.py publish 5       # publish next 5, push, ping IndexNow
  python3 scripts/publish_queue.py publish 5 --no-push
"""

import argparse
import datetime as dt
import html as htmllib
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QUEUE = os.path.join(ROOT, ".queue")
PRISTINE = os.path.join(QUEUE, "pristine")
STATE = os.path.join(QUEUE, "state.json")
MANIFEST = os.path.join(QUEUE, "manifest.json")

BASE = "https://fulfill-lab.cn"
REL = "resources/find-suppliers-in-china/offline-markets-industrial-clusters"
CDIR = os.path.join(ROOT, REL)
CURL = f"{BASE}/{REL}/"
CAT_NAME = "Offline Markets &amp; Industrial Clusters"
CAT_DESC = (
    "Field guides to buying in China in person: Yiwu, Guangzhou, Huaqiangbei and 10 more markets, "
    "plus 15 category cluster guides covering MOQs, negotiation, inspection and shipping."
)

GROUP_TITLES = {
    "start": ("Start Here", "Trip planning, negotiation and the buying playbook",
              "Trip planning & buying playbook"),
    "city": ("City &amp; Wholesale Market Guides", "One city, one route, the real booth map",
             "City & wholesale market guides"),
    "category": ("Category &amp; Cluster Guides", "Where each product is actually made",
                 "Category & cluster guides"),
}
GROUP_ORDER = ["start", "city", "category"]

MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]
MONTHS_SHORT = [m[:3] for m in MONTHS]


# ---------------------------------------------------------------- helpers
def load_json(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def save_json(path, obj):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2)
        fh.write("\n")


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def meta_of(html_text, slug):
    title = re.search(r'<meta property="og:title" content="([^"]+)"', html_text)
    desc = re.search(r'<meta name="description" content="([^"]+)"', html_text)
    mins = re.search(r"<span>(\d+) min read</span>", html_text)
    date = re.search(r'"datePublished": "([\d-]+)"', html_text)
    title_txt = re.sub(r"\s*\|\s*Fulfill Lab$", "", title.group(1)) if title else slug
    return {
        "slug": slug,
        "title": title_txt,
        "desc": desc.group(1) if desc else "",
        "mins": mins.group(1) if mins else "10",
        "date": date.group(1) if date else "",
        "faq": html_text.count('class="faq-item"'),
    }


def apply_date(html_text, ymd):
    y, m, d = (int(x) for x in ymd.split("-"))
    long_date = f"{d} {MONTHS[m - 1]} {y}"
    short_date = f"{d} {MONTHS_SHORT[m - 1]} {y}"
    html_text = re.sub(r'"datePublished": "[\d-]+"', f'"datePublished": "{ymd}"', html_text)
    html_text = re.sub(r'"dateModified": "[\d-]+"', f'"dateModified": "{ymd}"', html_text)
    html_text = re.sub(r'<time datetime="[\d-]+">\d{1,2} [A-Z][a-z]+ \d{4}</time>',
                       f'<time datetime="{ymd}">{long_date}</time>', html_text)
    html_text = re.sub(r'<time datetime="[\d-]+">\d{1,2} [A-Z][a-z]{2} \d{4}</time>',
                       f'<time datetime="{ymd}">{short_date}</time>', html_text)
    return html_text


def neutralize(html_text, unpublished):
    """Strip links that point at guides which are not live yet."""
    for slug in unpublished:
        href = f'href="./{slug}.html"'
        # drop a whole list item that exists only to link at one guide
        html_text = re.sub(
            r'[ \t]*<li>(?:(?!</li>).)*' + re.escape(href) + r'(?:(?!</li>).)*</li>\n?',
            "", html_text)
        # otherwise keep the wording, drop the anchor
        html_text = re.sub(
            r'<a [^>]*' + re.escape(href) + r'[^>]*>(.*?)</a>', r"\1", html_text, flags=re.S)
    return html_text


def slug_url(slug):
    return f"{CURL}{slug}.html"


# ---------------------------------------------------------------- cluster pages
def build_articles(state, manifest):
    """Return (meta list for live guides, set of unpublished slugs)."""
    published = state["published"]
    all_slugs = [s for s in state["order"]]
    unpublished = [s for s in all_slugs if s not in published]
    metas = []
    for slug in published:
        path = os.path.join(PRISTINE, slug + ".html")
        text = read(path)
        meta = meta_of(text, slug)
        text = apply_date(text, published[slug])
        text = neutralize(text, unpublished)
        write(os.path.join(CDIR, slug + ".html"), text)
        meta["group"] = manifest.get(slug, "category") if isinstance(manifest.get(slug), str) \
            else manifest.get(slug, {}).get("group", "category")
        meta["rank"] = all_slugs.index(slug)
        metas.append(meta)
    metas.sort(key=lambda m: (m["date"], -m["rank"]), reverse=True)
    return metas, set(unpublished)


def build_category_page(metas, today):
    tpl_path = os.path.join(ROOT, "resources/logistics-shipping-fulfillment/country-import-guides/index.html")
    tpl = read(tpl_path)
    style = re.search(r"<style>.*?</style>", tpl, re.S).group(0)
    header = re.search(r"<header>.*?</header>", tpl, re.S).group(0)
    footer = re.search(r"<footer>.*?</footer>", tpl, re.S).group(0)
    strip = re.search(r'<div class="strip">.*?</div>', tpl, re.S).group(0)
    script = re.search(r"<script>\s*document\.querySelector\('\.hamburger'\).*?</script>", tpl, re.S)
    script = script.group(0) if script else ""

    by_group = {g: [] for g in GROUP_ORDER}
    for m in sorted(metas, key=lambda x: x["rank"]):
        by_group[m["group"]].append(m)

    sections, cards_ld, num = [], [], 0
    for g in GROUP_ORDER:
        items = by_group[g]
        if not items:
            continue
        blocks = []
        for m in items:
            num += 1
            cards_ld.append((m["slug"], m["title"]))
            blocks.append(
                f"""        <a class="art-card" href="./{m['slug']}.html">
          <div class="num">{num:02d} / GUIDE</div>
          <h3>{m['title']}</h3>
          <p>{m['desc']}</p>
          <div class="meta"><span>{m['mins']} min read · {m['faq']} FAQ</span><span class="go">Read guide →</span></div>
        </a>""")
        name, sub, _ = GROUP_TITLES[g]
        sections.append(f"""  <div class="container">
    <div class="sec-head" style="text-align:left;margin-bottom:26px;">
      <h2 style="font-size:26px;">{name} <span style="color:var(--muted);font-size:15px;font-weight:600;">({len(items)} guides)</span></h2>
      <p style="color:var(--muted);font-size:15px;margin-top:8px;">{sub}</p>
    </div>
    <div class="art-grid">
{chr(10).join(blocks)}
    </div>
  </div>
""")

    faqs = [
        ("What counts as an offline market or industrial cluster?",
         "An offline market is a building or district where many sellers keep stock you can inspect on the spot, such as Yiwu or Huaqiangbei. A cluster is a region where one product family is made end to end, such as Guzhen for lighting or Yuyao for moulds. Markets suit small mixed orders; clusters suit OEM production."),
        ("Do I have to fly to China to use these guides?",
         "No. Each guide states what can be done remotely: quote requests, video factory tours, sample shipping and third-party inspection. Travel pays back when you need to compare many suppliers in one category or approve a sample in person."),
        ("Which city should I visit first?",
         "Pick by product, not by reputation. Yiwu fits small commodities and mixed orders, Guangzhou fits apparel, bags and beauty, Shenzhen fits electronics, and the Zhejiang and Guangdong clusters fit OEM work in one category. The cluster overview maps every category to its region."),
        ("Can Fulfill Lab visit a market or cluster for me?",
         "Yes. We run booth shortlists, price comparisons, sample collection, factory audits and consolidated shipping without you travelling. Tell us the product, the target quantity and the destination, and we will reply with a route and a cost plan within 24 hours."),
    ]
    faq_html = "\n".join(
        f'<details class="faq-item"><summary><span class="q-left"><span class="sign"></span>{q}</span><span class="chev">›</span></summary><div class="answer"><p>{a}</p></div></details>'
        for q, a in faqs)

    n_city = sum(1 for m in metas if m["group"] == "city")
    n_cat = sum(1 for m in metas if m["group"] == "category")
    counts = [f"{len(metas)} guides"]
    if n_city:
        counts.append(f"{n_city} cities")
    if n_cat:
        counts.append(f"{n_cat} categories")
    if not n_city and not n_cat:
        counts.append("new guides weekly")
    count_line = " · ".join(counts)

    jsonld = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "CollectionPage",
                "@id": CURL + "#page",
                "name": "Offline Markets & Industrial Clusters",
                "description": "Field guides to China's wholesale markets and industrial clusters.",
                "url": CURL,
                "isPartOf": {"@type": "WebSite", "name": "Fulfill Lab", "url": BASE + "/"},
                "publisher": {"@type": "Organization", "name": "Fulfill Lab", "url": BASE + "/"},
                "dateModified": today,
            },
            {
                "@type": "ItemList",
                "@id": CURL + "#list",
                "numberOfItems": len(cards_ld),
                "itemListElement": [
                    {"@type": "ListItem", "position": i + 1, "name": t, "url": CURL + s + ".html"}
                    for i, (s, t) in enumerate(cards_ld)
                ],
            },
            {
                "@type": "BreadcrumbList",
                "@id": CURL + "#breadcrumb",
                "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "Home", "item": BASE + "/"},
                    {"@type": "ListItem", "position": 2, "name": "Resources", "item": BASE + "/resources.html"},
                    {"@type": "ListItem", "position": 3, "name": "Find Suppliers in China", "item": BASE + "/resources.html#find-suppliers"},
                    {"@type": "ListItem", "position": 4, "name": "Offline Markets & Industrial Clusters", "item": CURL},
                ],
            },
            {
                "@type": "FAQPage",
                "@id": CURL + "#faq",
                "mainEntity": [
                    {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}}
                    for q, a in faqs
                ],
            },
        ],
    }

    d, mo, y = int(today[8:]), MONTHS[int(today[5:7]) - 1], today[:4]
    page = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Offline Markets &amp; Industrial Clusters — China Sourcing Guides | Fulfill Lab</title>
<meta name="description" content="{CAT_DESC}">
<link rel="canonical" href="{CURL}">
<link rel="icon" type="image/png" href="../../../logo.png">
<meta property="og:type" content="website">
<meta property="og:title" content="Offline Markets &amp; Industrial Clusters — China Sourcing Guides | Fulfill Lab">
<meta property="og:description" content="{CAT_DESC}">
<meta property="og:url" content="{CURL}">
<meta property="og:image" content="{BASE}/images/og-image.jpg">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:site_name" content="Fulfill Lab">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="Offline Markets &amp; Industrial Clusters — China Sourcing Guides | Fulfill Lab">
<meta name="twitter:description" content="{CAT_DESC}">
<meta name="twitter:image" content="{BASE}/images/og-image.jpg">
<link rel="alternate" type="application/rss+xml" title="Fulfill Lab — China Sourcing &amp; Import Guides" href="{BASE}/feed.xml">
<script type="application/ld+json">
{json.dumps(jsonld, ensure_ascii=False, indent=2)}
</script>
{style}
</head>
<body>

{header}

<section class="page-hero">
  <div class="container">
    <nav class="crumb"><a href="../../../index.html">Home</a> <span>/</span> <a href="../../../resources.html">Resources</a> <span>/</span> Find Suppliers in China <span>/</span> Offline Markets &amp; Industrial Clusters</nav>
    <span class="tag"><svg class="licon" viewBox="0 0 24 24"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/><path d="M8 11l2 2 4-4"/></svg>Find Suppliers in China</span>
    <h1>Offline Markets &amp; <em>Industrial Clusters</em></h1>
    <p>{CAT_DESC}</p>
    <div class="art-meta">
      <span>By <a href="../../../index.html">Fulfill Lab</a></span>
      <span>Updated <time datetime="{today}">{d} {mo} {y}</time></span>
      <span>{count_line}</span>
    </div>
  </div>
</section>

<section style="padding-top:44px;">
{chr(10).join(sections)}
</section>

<section style="padding-top:20px;">
  <div class="container">
    <div class="sec-head" style="text-align:left;margin-bottom:22px;">
      <h2 style="font-size:26px;">Questions Buyers Ask</h2>
    </div>
    <div class="faq-list" style="max-width:none;">
{faq_html}
    </div>
    <div style="text-align:center;margin-top:44px;"><a class="btn" href="../../../index.html#quote">Ask Us About Your Trip</a></div>
  </div>
</section>

{strip}

{footer}

{script}
</body>
</html>
"""
    write(os.path.join(CDIR, "index.html"), page)
    return len(cards_ld)


# ---------------------------------------------------------------- blog index
def sync_blog(metas, today):
    path = os.path.join(ROOT, "blog/index.html")
    text = read(path)

    block_re = re.compile(r'[ \t]*<article class="post-item">.*?</article>\n', re.S)
    matches = list(block_re.finditer(text))
    keep = [m.group(0) for m in matches if REL not in m.group(0)]
    drop = len(matches) - len(keep)

    clusters = []
    for m in metas:
        d, mo, y = int(m["date"][8:]), MONTHS_SHORT[int(m["date"][5:7]) - 1], m["date"][:4]
        clusters.append(f"""      <article class="post-item">
        <div class="post-date"><time datetime="{m['date']}">{d} {mo} {y}</time></div>
        <div>
          <h2><a href="../{REL}/{m['slug']}.html">{m['title']}</a></h2>
          <p>{m['desc']}</p>
          <div class="post-meta"><span class="cat">{CAT_NAME}</span><span>{m['mins']} min read</span></div>
        </div>
      </article>
""")

    start, end = matches[0].start(), matches[-1].end()
    text = text[:start] + "".join(clusters) + "".join(keep) + text[end:]

    total = len(clusters) + len(keep)
    text = re.sub(r"<span>\d+ guides published", f"<span>{total} guides published", text)

    # rebuild the ItemList array: series entries first, older guides after
    arr = re.search(r'("itemListElement":\s*\[)(.*?)(\n[ \t]*\])', text, re.S)
    if arr:
        old = [u for u in re.findall(r'"url":"([^"]+)"', arr.group(2)) if REL not in u]
        lines, pos = [], 0
        for m in metas:
            pos += 1
            lines.append(f'      {{"@type":"ListItem","position":{pos},"url":"{slug_url(m["slug"])}"}}')
        for u in old:
            pos += 1
            lines.append(f'      {{"@type":"ListItem","position":{pos},"url":"{u}"}}')
        text = text[:arr.start(2)] + "\n" + ",\n".join(lines) + text[arr.end(2):]

    write(path, text)
    return total, drop


# ---------------------------------------------------------------- feed, sitemap, llms, resources
def sync_feed(metas, today):
    path = os.path.join(ROOT, "feed.xml")
    text = read(path)
    item_re = re.compile(r"[ \t]*<item>.*?</item>\n", re.S)
    matches = list(item_re.finditer(text))
    keep = [m.group(0) for m in matches if REL not in m.group(0)]

    new = []
    for m in metas:
        d = dt.date.fromisoformat(m["date"])
        pub = d.strftime("%a, %d %b %Y 09:00:00 +0800")
        new.append(f"""    <item>
      <title>{m['title']}</title>
      <link>{slug_url(m['slug'])}</link>
      <guid isPermaLink="true">{slug_url(m['slug'])}</guid>
      <pubDate>{pub}</pubDate>
      <description>{m['desc']}</description>
      <category>{CAT_NAME}</category>
    </item>
""")

    start, end = matches[0].start(), matches[-1].end()
    text = text[:start] + "".join(new) + "".join(keep) + text[end:]

    d = dt.date.fromisoformat(today)
    text = re.sub(r"<lastBuildDate>.*?</lastBuildDate>",
                  f"<lastBuildDate>{d.strftime('%a, %d %b %Y')} 09:00:00 +0800</lastBuildDate>", text)
    write(path, text)
    return len(new) + len(keep)


def sync_sitemap(metas, today):
    path = os.path.join(ROOT, "sitemap.xml")
    text = read(path)

    art_re = re.compile(r"[ \t]*<url>\s*<loc>" + re.escape(CURL) + r"[^<]+\.html</loc>.*?</url>\n", re.S)
    text, removed = art_re.subn("", text)

    text = re.sub(r"(<loc>" + re.escape(CURL) + r"</loc>\s*<lastmod>)[\d-]+(</lastmod>)",
                  rf"\g<1>{today}\g<2>", text, count=1)

    idx_re = re.compile(r"[ \t]*<url>\s*<loc>" + re.escape(CURL) + r"</loc>.*?</url>\n", re.S)
    idx = idx_re.search(text)
    if not idx:
        raise SystemExit("sitemap: category index entry not found")

    new = []
    for m in metas:
        new.append(f"""  <url>
    <loc>{slug_url(m['slug'])}</loc>
    <lastmod>{m['date']}</lastmod>
    <changefreq>monthly</changefreq>
    <priority>0.7</priority>
  </url>
""")
    text = text[:idx.end()] + "".join(new) + text[idx.end():]
    write(path, text)
    return len(re.findall(r"<loc>", text)), removed


def sync_llms(metas, manifest):
    path = os.path.join(ROOT, "llms.txt")
    text = read(path)
    start = text.find("## Offline markets & industrial clusters")
    if start < 0:
        raise SystemExit("llms.txt: cluster section not found")
    end = text.find("\n## ", start + 5)
    tail = text[end:] if end > 0 else ""

    by_group = {g: [] for g in GROUP_ORDER}
    for m in sorted(metas, key=lambda x: x["rank"]):
        by_group[m["group"]].append(m)

    lines = [f"## Offline markets & industrial clusters ({len(metas)} articles)", "",
             f"Index: [Offline Markets & Industrial Clusters]({CURL}) — field guides to visiting Chinese "
             "wholesale markets and sourcing inside industrial clusters: what to buy where, MOQs, "
             "negotiation, inspection and export.", ""]
    for g in GROUP_ORDER:
        if not by_group[g]:
            continue
        lines.append(f"### {GROUP_TITLES[g][2]}")
        for m in by_group[g]:
            desc = re.sub(r"<[^>]+>", "", m["desc"])
            if len(desc) > 200:
                desc = desc[:197].rstrip() + "…"
            lines.append(f"- [{m['title']}]({slug_url(m['slug'])}): {desc}")
        lines.append("")
    write(path, text[:start] + "\n".join(lines).rstrip("\n") + "\n" + tail)
    return len(metas)


def sync_resources(metas, today):
    path = os.path.join(ROOT, "resources.html")
    text = read(path)
    n = len(metas)
    total = 26 + n
    text = re.sub(r"(<strong style=\"color:#fff;\">)\d+( articles published</strong>)", rf"\g<1>{total}\g<2>", text)
    text = re.sub(r"(<meta property=\"og:description\" content=\")\d+( practical guides)", rf"\g<1>{total}\g<2>", text)
    text = re.sub(r"(<h3>Find Suppliers in China <span class=\"count\">\()\d+(\)</span>)", rf"\g<1>{n}\g<2>", text)
    text = re.sub(r"(Offline Markets &amp; Industrial Clusters <span class=\"n\">\()\d+(\)</span>)", rf"\g<1>{n}\g<2>", text)
    write(path, text)
    return total


# ---------------------------------------------------------------- commands
def sync(today=None):
    state = load_json(STATE)
    manifest = load_json(MANIFEST, {})
    today = today or dt.date.today().isoformat()
    metas, _ = build_articles(state, manifest)
    cards = build_category_page(metas, today)
    total_blog, _ = sync_blog(metas, today)
    feed_n = sync_feed(metas, today)
    sitemap_n, _ = sync_sitemap(metas, today)
    llms_n = sync_llms(metas, manifest)
    res_total = sync_resources(metas, today)
    print(f"live guides: {len(metas)} | cards: {cards} | blog items: {total_blog} | "
          f"feed items: {feed_n} | sitemap article urls: {sitemap_n} | llms: {llms_n} | resources total: {res_total}")
    return metas


def cmd_status():
    state = load_json(STATE)
    pub = state["published"]
    order = state["order"]
    print(f"published: {len(pub)} / {len(order)}")
    for slug in order:
        print(("  [x] " if slug in pub else "  [ ] ") + slug + (f"  {pub[slug]}" if slug in pub else ""))


def cmd_publish(count, push=True):
    state = load_json(STATE)
    manifest = load_json(MANIFEST, {})
    order = state["order"]
    pending = [s for s in order if s not in state["published"]]
    if not pending:
        print("queue empty, nothing to publish")
        return
    batch = pending[:count]
    today = dt.date.today().isoformat()
    for slug in batch:
        state["published"][slug] = today
    save_json(STATE, state)

    try:
        metas = sync(today)
    except Exception:
        for slug in batch:
            state["published"].pop(slug, None)
        save_json(STATE, state)
        raise

    new_urls = [slug_url(s) for s in batch]
    msg = f"Publish {len(batch)} sourcing guide{'s' if len(batch) > 1 else ''} ({today})"
    if push:
        try:
            subprocess.run(["git", "add", "-A"], cwd=ROOT, check=True)
            subprocess.run(["git", "commit", "-m", msg], cwd=ROOT, check=True)
            subprocess.run(["git", "push", "origin", "HEAD"], cwd=ROOT, check=True)
        except subprocess.CalledProcessError:
            # keep the queue honest: roll the batch back so the next run retries it
            for slug in batch:
                state["published"].pop(slug, None)
            save_json(STATE, state)
            sync(dt.date.today().isoformat())
            raise SystemExit("git step failed — batch rolled back to the queue")
        subprocess.run(["bash", os.path.join(ROOT, "scripts/indexnow.sh")] + new_urls,
                       cwd=ROOT, check=False)
    print("published today:", ", ".join(batch))
    print("remaining:", len([s for s in order if s not in state["published"]]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["sync", "publish", "status"])
    ap.add_argument("count", nargs="?", type=int, default=5)
    ap.add_argument("--no-push", action="store_true")
    ap.add_argument("--date", default=None)
    args = ap.parse_args()

    if args.command == "status":
        cmd_status()
    elif args.command == "sync":
        sync(args.date)
    else:
        cmd_publish(args.count, push=not args.no_push)


if __name__ == "__main__":
    main()
