#!/usr/bin/env python3
"""ClearPath site auditor. Produces a findings JSON for report_gen.py.

Deliberately conservative: it only reports what it can verify with a real GET.
HEAD is never used for link checking - Amazon and others return 404 to HEAD,
which produced a wholly false "78 broken links" result the first time this
was run by hand.
"""
import json, re, html, sys, time, threading
from urllib.parse import urljoin, urlparse
import urllib.request, urllib.error, urllib.robotparser
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

# Identify the crawler honestly. A disguised client is scored as hostile by
# WAFs and IP-reputation systems; a named one with a contact address is
# tolerated, and reads very differently to an owner reading their own logs.
UA_TOKEN = 'ClearPathAudit'
UA = ('ClearPathAudit/1.0 (+https://clearpathautomation.io/bot; '
      'support@clearpathautomation.io)')
SKIP = re.compile(r'\.(css|js|png|jpe?g|webp|gif|svg|ico|woff2?|ttf|mp4|pdf|zip)(\?|$)', re.I)
# Hosts that block automated requests; a bad status from these means nothing.
UNVERIFIABLE = ('amazon.', 'cpsc.gov', 'facebook.com', 'instagram.com', 'linkedin.com',
                'tiktok.com', 'x.com', 'twitter.com', 'stripe.com', 'stripecdn', 'stripe.network',
                'youtube.com', 'youtu.be', 'hotjar.com', 'google.com', 'doubleclick',
                'reddit.com', 'pinterest.', 'apple.com', 'itunes.',
                # Review and directory sites put a bot check in front of every page.
                'yelp.', 'houzz.', 'nextdoor.com', 'bbb.org', 'angi.com', 'thumbtack.com',
                'tripadvisor.', 'glassdoor.', 'indeed.com', 'zillow.com', 'homeadvisor.com')
# Infrastructure that legitimately refuses a bare GET but is not broken. Reporting
# these to a site owner as "dead links" is how an audit loses its credibility.
INFRA = ('fonts.gstatic.com', 'fonts.googleapis.com', 'cdn-cgi', 'gravatar.com',
         'googletagmanager.com', 'google-analytics.com', 'cdnjs.cloudflare.com',
         'unpkg.com', 'jsdelivr.net', 'schema.org', 'w3.org', 'typekit.net',
         'use.fontawesome.com', 'xmlrpc.php', 'wp-json', '/feed/', 'oembed')
# A status like these means "you are a bot / not allowed", not "this page is gone".
BLOCKED_STATUS = {401, 403, 405, 406, 429, 451, 999}

def is_font_host(netloc):
    # Site builders (Webador, Wix, Squarespace...) serve fonts from their own hosts.
    return netloc.startswith(('fonts.', 'font.', 'webfonts.')) or '.fonts.' in netloc


# ---- politeness -------------------------------------------------------------
# One request per host at a time, spaced REQUEST_DELAY apart. The delay is
# per-host, so checking 400 links across many domains is not serialised; only
# repeated hits on the SAME host are slowed. robots.txt Crawl-delay wins if the
# site asks for more.
REQUEST_DELAY = 1.0
_locks_guard = threading.Lock()
_host_locks  = defaultdict(threading.Lock)
_last_hit    = {}
_host_delay  = {}

def _throttle(netloc):
    with _locks_guard:
        lk = _host_locks[netloc]
    lk.acquire()
    try:
        prev = _last_hit.get(netloc)
        wait = _host_delay.get(netloc, REQUEST_DELAY) - (time.monotonic() - prev) if prev else 0
        if wait > 0:
            time.sleep(wait)
    finally:
        _last_hit[netloc] = time.monotonic()
        lk.release()

_robots = {}
_robots_guard = threading.Lock()

def _robots_for(scheme, netloc):
    key = (scheme, netloc)
    with _robots_guard:
        if key in _robots:
            return _robots[key]
    rp = urllib.robotparser.RobotFileParser()
    url = f'{scheme}://{netloc}/robots.txt'
    rp.set_url(url)
    try:
        _throttle(netloc)
        req = urllib.request.Request(url, headers={'User-Agent': UA})
        with urllib.request.urlopen(req, timeout=10) as r:
            rp.parse(r.read().decode('utf-8', 'replace').splitlines())
        cd = rp.crawl_delay(UA_TOKEN)
        if cd:
            _host_delay[netloc] = max(float(cd), REQUEST_DELAY)
    except Exception:
        # No robots.txt, or it could not be read: nothing is disallowed.
        rp.allow_all = True
    with _robots_guard:
        _robots[key] = rp
    return rp

def allowed(u):
    """False only when a reachable robots.txt actually disallows this URL."""
    try:
        p = urlparse(u)
        if p.scheme not in ('http', 'https'):
            return True
        return _robots_for(p.scheme, p.netloc).can_fetch(UA_TOKEN, u)
    except Exception:
        return True

def get(u, timeout=25):
    try:
        _throttle(urlparse(u).netloc)
        r = urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': UA}), timeout=timeout)
        return r.status, r.geturl(), r.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        return e.code, u, ''
    except Exception as e:
        return 0, u, f'{type(e).__name__}'

def text_of(h):
    h = re.sub(r'<(script|style)[\s\S]*?</\1>', ' ', h)
    return html.unescape(re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', h)))

def links_of(h, base):
    # Strip scripts, styles and comments FIRST. A regex over raw HTML happily
    # matches href="..." inside a JS template literal, which produced two
    # phantom 404s on the first real run.
    h = re.sub(r'<(script|style)[\s\S]*?</\1>', ' ', h)
    h = re.sub(r'<!--[\s\S]*?-->', ' ', h)
    out = set()
    # Only <a> and <area> are links a visitor can click. <link href> in the head
    # (preconnect, dns-prefetch, stylesheet, pingback, EditURI, alternate) is
    # browser plumbing: it is how a Webador font server (DC Building Inspections,
    # Dec 20) and WordPress xmlrpc.php (NHC, Dec 21) got reported as dead links.
    for m in re.finditer(r'<(?:a|area)\b[^>]*?\shref\s*=\s*["\']([^"\']+)["\']', h, re.I):
        u = html.unescape(m.group(1)).strip()
        if not u or u.startswith('#'):
            continue
        # Skip non-web schemes outright: app deep links (intent://, instagram://,
        # fb://, whatsapp://), tel: and mailto: are not broken links.
        if ':' in u.split('/')[0] and not u.lower().startswith(('http://', 'https://', '/')):
            continue
        full = urljoin(base, u).split('#')[0]
        if urlparse(full).scheme in ('http', 'https'):
            out.add(full)
    return out

def audit(start, max_pages=30):
    host = urlparse(start).netloc
    root = f'{urlparse(start).scheme}://{host}/'
    F = {'site': start, 'host': host, 'checked': time.strftime('%Y-%m-%d'),
         'findings': [], 'stats': {}}

    # ---- crawl ----
    pages, seen, queue = {}, set(), [root]
    while queue and len(pages) < max_pages:
        u = queue.pop(0)
        if u in seen: continue
        seen.add(u)
        if not allowed(u): continue
        st, fin, body = get(u)
        if st == 200 and body and not SKIP.search(u):
            pages[u] = {'links': links_of(body, u), 'html': body}
            for l in pages[u]['links']:
                if urlparse(l).netloc == host and l not in seen and not SKIP.search(l):
                    queue.append(l)
    F['stats']['pages_crawled'] = len(pages)
    if not pages:
        F['findings'].append(dict(sev='Critical', title='The site did not respond',
            body=f'We could not load {start} at all. Either it is down, or it is blocking '
                 'automated requests entirely.', evidence=None, fix='Check hosting and uptime monitoring.'))
        return F

    home = pages.get(root) or next(iter(pages.values()))
    hh = home['html']; ht = text_of(hh)

    # ---- link check (GET only) ----
    targets = {}
    for src, p in pages.items():
        for l in p['links']:
            targets.setdefault(l, set()).add(src)
    def check(l):
        netloc = urlparse(l).netloc
        if (any(d in netloc for d in UNVERIFIABLE) or any(d in l for d in INFRA)
                or is_font_host(netloc)):
            return (l, None, 'unverifiable')
        # robots.txt disallows it: do not fetch, and never call it broken.
        if not allowed(l):
            return (l, None, 'unverifiable')
        st, fin, _ = get(l, 20)
        # Re-test once before calling anything broken: a single timeout or a
        # rate-limited response is not a dead link.
        if st == 0 or st >= 400:
            time.sleep(1.0)
            st, fin, _ = get(l, 25)
        # 403/429/999 and friends mean the server refused us, not that the page
        # is gone. Report them as "could not verify", never as broken.
        if st in BLOCKED_STATUS:
            return (l, None, 'unverifiable')
        return (l, st, fin)
    with ThreadPoolExecutor(max_workers=2) as ex:
        res = list(ex.map(check, list(targets)[:400]))
    broken = [(l, st) for l, st, _ in res if st is not None and (st == 0 or st >= 400)]
    unver  = [l for l, st, _ in res if st is None]
    F['stats'].update(links_tested=len([r for r in res if r[1] is not None]),
                      links_broken=len(broken), links_unverifiable=len(unver))

    internal_broken = [(l, s) for l, s in broken if urlparse(l).netloc == host]
    if internal_broken:
        ev = ' · '.join(f'{urlparse(l).path or "/"} → {s}' for l, s in internal_broken[:5])
        F['findings'].append(dict(sev='Critical' if len(internal_broken) > 2 else 'High',
            title=(f'{len(internal_broken)} links on your own site lead nowhere' if len(internal_broken) != 1
                   else '1 link on your own site leads nowhere'),
            body='Visitors clicking these reach an error page. Search engines treat them as dead ends '
                 'and stop passing ranking value through them.',
            evidence=ev, fix='Repair or remove each broken link.'))
    ext_broken = [(l, s) for l, s in broken if urlparse(l).netloc != host]
    if ext_broken:
        F['findings'].append(dict(sev='Medium',
            title=(f'{len(ext_broken)} outbound links are dead' if len(ext_broken) != 1
                   else '1 outbound link is dead'),
            body='Links to other sites that no longer resolve. They make a site feel unmaintained.',
            evidence=' · '.join(l[:70] for l, _ in ext_broken[:4]),
            fix='Update or remove them.'))

    # ---- placeholder links ----
    ph = len(re.findall(r'href=["\']#["\']', hh))
    if ph >= 1:
        F['findings'].append(dict(sev='High', title=('%d placeholder link%s on the homepage' % (ph, 's' if ph!=1 else '')),
            body='These use href="#", so clicking them reloads the page and does nothing. '
                 'Usually social icons or nav items that were never wired up.',
            evidence='href="#" appears %d times on the homepage' % ph,
            fix='Point each at its real destination, or remove it.'))

    # ---- policies ----
    alltxt = ' '.join(text_of(p['html']) for p in pages.values()).lower()
    # Every URL we saw: crawled pages AND every link target. A footer link to
    # /privacy on a page past the crawl limit still counts as a privacy page.
    allurls = ' '.join(set(pages) | set(targets)).lower()
    # Shop detection reads what a visitor can see and click, never raw HTML.
    # Platform boilerplate (Webador's built-in shop module, a WooCommerce plugin
    # left installed, "price" inside JSON-LD) made a home inspector and a builder
    # look like stores, and the report then talked about chargebacks.
    own = [l.lower() for l in targets if urlparse(l).netloc == host]
    shop_paths = [l for l in own if re.search(r'/(cart|basket|checkout|shop|store|products?)(/|$|\?)', l)]
    buy_text = bool(re.search(r'\b(add to (cart|basket|bag)|buy now)\b', alltxt))
    prices = len(re.findall(r'(?:\$|usd\s?)\d[\d,]*(?:\.\d{2})?', alltxt))
    # Two independent signals, so an empty cart icon in a template or one stray
    # "buy now" is not enough to call a home inspector a store.
    is_shop = (buy_text and (prices >= 1 or bool(shop_paths))) or (bool(shop_paths) and prices >= 3)
    F['stats']['ecommerce'] = is_shop
    collects = bool(re.search(r'<form\b', ' '.join(p['html'] for p in pages.values()), re.I))
    tracks = bool(re.search(r'googletagmanager|google-analytics|gtag\(|fbq\(|hotjar|clarity\.ms', hh, re.I))
    has_privacy = bool(re.search(r'privacy', allurls))
    has_terms = bool(re.search(r'terms|conditions|/tos\b', allurls))
    if is_shop:
        missing = [n for n, ok in [('returns or refunds', bool(re.search(r'return|refund', allurls))),
                                   ('terms of service', has_terms),
                                   ('a privacy policy', has_privacy)] if not ok]
        if missing:
            F['findings'].append(dict(sev='Critical' if len(missing) > 1 else 'High',
                title='Missing policy pages: ' + ', '.join(missing),
                body='Customers look for these before buying, card processors expect them, and their '
                     'absence is one of the fastest ways to lose a chargeback dispute.',
                evidence='No matching link found across %d crawled pages' % len(pages),
                fix='Publish each and link them from the footer.'))
    elif not has_privacy:
        # Not a store: only the privacy policy matters, and only as strongly as
        # the site actually collects data.
        why = []
        if collects: why.append('a contact or quote form')
        if tracks: why.append('analytics or ad tracking')
        F['findings'].append(dict(sev='High' if (collects and tracks) else 'Medium',
            title='No privacy policy page',
            body=('The site uses ' + ' and '.join(why) + ', so visitors\' details are being collected. '
                  'A short privacy page saying how that information is used builds trust, and '
                  'Google Ads and analytics terms expect one.') if why else
                 ('Visitors and ad platforms expect a short page saying how any details they share '
                  'are used.'),
            evidence='No privacy link found across %d crawled pages' % len(pages),
            fix='Publish a short privacy policy and link it from the footer.'))

    # ---- business identity ----
    has_addr  = bool(re.search(r'\d{1,5}\s+\w+\s+(st|street|ave|avenue|rd|road|blvd|dr|drive|ln|lane|suite|ste)\b', alltxt, re.I))
    has_phone = bool(re.search(r'\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}', alltxt))
    has_ent   = bool(re.search(r'\b(llc|l\.l\.c|inc\.|incorporated|corporation|ltd\b)', alltxt, re.I))
    gaps = [n for n, ok in [('a business entity name', has_ent), ('a street address', has_addr),
                            ('a phone number', has_phone)] if not ok]
    if gaps:
        F['findings'].append(dict(sev='High' if len(gaps) > 2 else 'Medium',
            title='No ' + ', no '.join(g.replace('a ', '') for g in gaps) + ' published',
            body=('Shoppers checking whether a business is real look for these first, and payment '
                  'processors expect a verifiable identity on file.') if is_shop else
                 ('Visitors checking out a local business look for these, and Google\'s local results '
                  'lean on a clear business name and location or service area that match your '
                  'Google Business Profile.'),
            evidence='Searched all %d crawled pages' % len(pages),
            fix='Publish a business name and contact address in the footer.'))

    # ---- meta ----
    descs = re.findall(r'<meta[^>]+name=["\']description["\'][^>]*>', hh, re.I)
    if len(descs) > 1:
        F['findings'].append(dict(sev='Medium', title='The homepage has %d meta descriptions' % len(descs),
            body='Google picks one unpredictably, so you do not control your own search snippet.',
            evidence='%d description tags in the page head' % len(descs),
            fix='Remove the duplicate, usually a theme setting clashing with an SEO plugin.'))
    if not descs:
        F['findings'].append(dict(sev='Medium', title='The homepage has no meta description',
            body='Google writes your search snippet for you, usually badly.',
            evidence=None, fix='Add a 150-character description.'))
    title = (re.search(r'<title[^>]*>([^<]*)', hh) or [None, ''])[1].strip()
    if title and len(title) > 60:
        F['findings'].append(dict(sev='Medium', title='The homepage title is too long for search results',
            body='Titles over about 60 characters get cut off in Google, often mid-word.',
            evidence=f'{len(title)} characters: "{title[:70]}…"', fix='Shorten to under 60 characters.'))

    # ---- page weight ----
    kb = len(hh) / 1024
    F['stats']['home_html_kb'] = round(kb)
    if kb > 400:
        F['findings'].append(dict(sev='High' if kb > 1000 else 'Medium',
            title='The homepage HTML alone is %d KB' % kb,
            body='That is before images, fonts or scripts. On a phone connection this is the '
                 'difference between a page that feels instant and one people abandon.',
            evidence='%d KB of HTML' % kb,
            fix='Trim inline styles and scripts, and lazy-load below-the-fold content.'))

    # ---- affiliate hygiene ----
    aff = re.findall(r'href="(https?://[^"]*(?:tag=|/dp/|affiliate|partner)[^"]*)"', hh, re.I)
    if aff:
        nos = len(re.findall(r'rel="[^"]*sponsored', hh, re.I))
        F['stats']['affiliate_links'] = len(aff)
        if nos < len(aff):
            F['findings'].append(dict(sev='Medium', title='Affiliate links are missing the sponsored attribute',
                body='Google asks for rel="sponsored" on paid or affiliate links. Without it the links '
                     'can be read as attempts to pass ranking value.',
                evidence=f'{len(aff)} affiliate-style links, {nos} tagged sponsored',
                fix='Add rel="nofollow sponsored noopener" to every affiliate link.'))
        if not re.search(r'amazon associate|affiliate|earn from qualifying|commission', ht, re.I):
            F['findings'].append(dict(sev='High', title='Affiliate links with no disclosure on the homepage',
                body='FTC guidance asks for a clear disclosure near affiliate links. We found none on '
                     'the homepage, although affiliate links are present there.',
                evidence=f'{len(aff)} affiliate links, no disclosure text found',
                fix='Add a visible disclosure near the links.'))

    # ---- https / mixed content ----
    mixed = len(re.findall(r'(src|href)="http://', hh))
    if mixed:
        F['findings'].append(dict(sev='High', title='The page loads %d resources over plain HTTP' % mixed,
            body='Browsers block or warn on insecure resources inside a secure page.',
            evidence='%d http:// references' % mixed, fix='Switch them to https://.'))
    F['stats']['title'] = title
    return F

if __name__ == '__main__':
    out = audit(sys.argv[1])
    json.dump(out, open(sys.argv[2], 'w'), indent=1, default=list)
    print(f"{out['host']}: {len(out['findings'])} findings, {out['stats'].get('pages_crawled')} pages")
    for f in out['findings']:
        print(f"  [{f['sev']:<8}] {f['title']}")
