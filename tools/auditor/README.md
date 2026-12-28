# ClearPath site auditor

    python3 audit_engine.py https://example.com/ findings.json
    python3 report_gen.py findings.json "Audit-Example.docx" "Example Inc"

`report_gen.py` also writes a PDF beside the .docx via LibreOffice, and draws the
ClearPath mark itself — there is no image asset to keep in sync or lose.

## Why the engine is cautious

Five false-positive classes cost real credibility and are all handled:

1. **Never HEAD.** Amazon and others return 404 to HEAD requests. A HEAD-based
   check reported 78 broken affiliate links on the first real run. All were fine.
2. **Scripts stripped before link extraction.** A regex over raw HTML matches
   `href="…"` inside JS template literals and invents 404s that no visitor can
   reach.
3. **Known blockers are "unverified", not "broken."** Amazon, YouTube, social
   networks, font CDNs, Cloudflare email protection and app deep links
   (`intent://`, `instagram://`) all refuse bare automated requests normally.

4. **Only clickable links are links.** Only `<a>` and `<area>` hrefs are checked.
   `<link>` tags in the head (preconnect, stylesheet, pingback, EditURI) are
   browser plumbing: they made a Webador font server and WordPress's
   `xmlrpc.php` show up as dead links (Dec 20 and 21). A 401/403/429/999 is
   "could not verify", never "broken" (Yelp, Houzz and others bot-block).
5. **A store needs two visible signals.** "Add to cart"/"Buy now" text with
   prices or shop URLs, or shop URLs with several prices. Platform boilerplate
   in raw HTML (a site builder's shop module, an idle WooCommerce plugin) no
   longer counts, so a contractor's report doesn't talk about chargebacks. On a
   non-store site only a missing privacy policy is flagged, at High when the
   site has both a form and analytics, Medium otherwise.

Anything flagged broken is requested twice before it is reported.

## Deploying the cards endpoint

`route.ts` goes in the clearpath-cards repo at
`app/api/admin/cards/route.ts`. Set `CARDS_ADMIN_KEY` in Vercel (Secret,
Preview + Production) and redeploy. Fix the `listCards` import to match
whatever your admin page actually calls.
