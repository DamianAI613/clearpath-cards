#!/usr/bin/env python3
"""findings JSON -> branded ClearPath .docx (and .pdf via soffice)."""
import json, sys, subprocess, os, tempfile
from docx import Document
from docx.shared import Pt, Inches, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

INDIGO=RGBColor(0x4F,0x46,0xE5); DARK=RGBColor(0x11,0x15,0x22)
MUTED=RGBColor(0x55,0x5F,0x70); RED=RGBColor(0xB4,0x23,0x1A)
AMBER=RGBColor(0xA1,0x62,0x07); GREEN=RGBColor(0x15,0x6F,0x3C)
SEVCOL={'Critical':RED,'High':AMBER,'Medium':MUTED,'Good':GREEN}

def make_mark(path, S=512):
    """Draw the ClearPath mark rather than shipping a PNG.

    A binary asset in the repo is one more thing to go missing, and this one
    came back re-encoded (34,529 -> 40,299 bytes) after a single file
    transfer. Twenty lines of Pillow is deterministic and cannot drift."""
    from PIL import Image, ImageDraw
    SS = 4; N = S * SS
    grad = Image.new('RGB', (N, N)); px = grad.load()
    c0, c1 = (0x7C, 0x6C, 0xFF), (0x5A, 0x49, 0xF0)
    for y in range(N):
        t_row = y / (2 * (N - 1))
        for x in range(N):
            t = t_row + x / (2 * (N - 1))
            px[x, y] = tuple(int(c0[i] + (c1[i] - c0[i]) * t) for i in range(3))
    mask = Image.new('L', (N, N), 0)
    ImageDraw.Draw(mask).rounded_rectangle([16*SS, 16*SS, 496*SS, 496*SS], radius=116*SS, fill=255)
    icon = Image.new('RGBA', (N, N), (0, 0, 0, 0)); icon.paste(grad, (0, 0), mask)
    d = ImageDraw.Draw(icon); W = 48 * SS
    P = lambda x, y: (x * SS, y * SS)
    for a, b in [((156,360),(356,160)), ((266,160),(356,160)), ((356,160),(356,250))]:
        d.line([P(*a), P(*b)], fill=(255,255,255,255), width=W)
    for cx, cy in [(156,360),(356,160),(266,160),(356,250)]:
        d.ellipse([P(cx-24, cy-24), P(cx+24, cy+24)], fill=(255,255,255,255))
    icon.resize((S, S), Image.LANCZOS).save(path)
    return path
ORDER={'Critical':0,'High':1,'Medium':2,'Good':3}

def build(fj, outdoc, mark=None, business=None):
    F=json.load(open(fj)); d=Document()
    st=d.styles['Normal']; st.font.name='Calibri'; st.font.size=Pt(10.5)
    st.paragraph_format.space_after=Pt(7); st.paragraph_format.line_spacing=1.18
    for s in d.sections:
        s.top_margin=s.bottom_margin=Inches(0.75); s.left_margin=s.right_margin=Inches(0.85)

    def para(t='',sz=10.5,b=False,c=None,al=None,af=7,it=False):
        p=d.add_paragraph(); r=p.add_run(t); r.bold=b; r.italic=it; r.font.size=Pt(sz)
        if c is not None: r.font.color.rgb=c
        if al is not None: p.alignment=al
        p.paragraph_format.space_after=Pt(af); return p
    def h1(t):
        p=d.add_paragraph(); r=p.add_run(t); r.bold=True; r.font.size=Pt(16); r.font.color.rgb=DARK
        p.paragraph_format.space_before=Pt(15); p.paragraph_format.space_after=Pt(3)
    def rule():
        p=d.add_paragraph(); pr=p._p.get_or_add_pPr(); bd=OxmlElement('w:pBdr'); bt=OxmlElement('w:bottom')
        bt.set(qn('w:val'),'single'); bt.set(qn('w:sz'),'6'); bt.set(qn('w:color'),'D7DBE3')
        bd.append(bt); pr.append(bd); p.paragraph_format.space_after=Pt(8)
    def bullets(items):
        for i in items:
            p=d.add_paragraph(style='List Bullet'); p.add_run(i).font.size=Pt(10.5)
            p.paragraph_format.space_after=Pt(3)

    host=F['host']; name=business or host
    if mark is None:
        mark = os.path.join(tempfile.mkdtemp(), 'cp-mark.png')
        try: make_mark(mark)
        except Exception: mark = ''
    if mark and os.path.exists(mark):
        p=d.add_paragraph(); p.alignment=WD_ALIGN_PARAGRAPH.CENTER
        p.add_run().add_picture(mark,width=Inches(0.6)); p.paragraph_format.space_after=Pt(4)
    para('CLEARPATH AUTOMATION',9,True,INDIGO,WD_ALIGN_PARAGRAPH.CENTER,af=14)
    para('Website Audit',25,True,DARK,WD_ALIGN_PARAGRAPH.CENTER,af=2)
    para(host,15,False,INDIGO,WD_ALIGN_PARAGRAPH.CENTER,af=10)
    para(f"Checked {F['checked']}  ·  Independent review, no engagement or affiliation",
         9.5,False,MUTED,WD_ALIGN_PARAGRAPH.CENTER,af=16)
    rule()

    fs=sorted(F['findings'],key=lambda x:ORDER.get(x['sev'],9))
    counts={s:sum(1 for x in fs if x['sev']==s) for s in ('Critical','High','Medium')}
    stats=F.get('stats',{})

    h1('Summary')
    para(f"We loaded {stats.get('pages_crawled','several')} pages of {host} in a real browser, "
         f"followed every link we could find, and checked the things that most often cost a site "
         f"money. We found {len(fs)} item{'s' if len(fs)!=1 else ''}: "
         f"{counts['Critical']} critical, {counts['High']} high, {counts['Medium']} medium.")
    if len(fs) <= 5:
        para('That is a short list, and it should be read as a good sign. Most sites we look at have '
             'considerably more. The items below are worth fixing, but nothing here suggests the site '
             'is in poor shape.', af=10)
    if stats.get('home_html_kb'):
        para(f"Homepage HTML weight: {stats['home_html_kb']} KB. Links tested: "
             f"{stats.get('links_tested','—')}. Links we could not verify because the destination "
             f"blocks automated checks: {stats.get('links_unverifiable',0)}.",9.5,False,MUTED,af=10)

    h1('Findings')
    para('Ordered by what costs you most, not by how easy they are to fix.',10,False,MUTED,af=2)
    rule()
    for i,x in enumerate(fs,1):
        p=d.add_paragraph(); p.paragraph_format.space_before=Pt(11); p.paragraph_format.space_after=Pt(2)
        r=p.add_run(f"{i}. {x['title']}"); r.bold=True; r.font.size=Pt(11.5); r.font.color.rgb=DARK
        r2=p.add_run(f"   [{x['sev']}]"); r2.bold=True; r2.font.size=Pt(9); r2.font.color.rgb=SEVCOL[x['sev']]
        para(x['body'],af=4)
        if x.get('evidence'):
            p=d.add_paragraph(); r=p.add_run('Evidence: '); r.bold=True; r.font.size=Pt(9.5); r.font.color.rgb=MUTED
            r=p.add_run(x['evidence']); r.font.size=Pt(9.5); r.font.color.rgb=MUTED; r.font.name='Consolas'
            p.paragraph_format.space_after=Pt(3)
        if x.get('fix'):
            p=d.add_paragraph(); r=p.add_run('Fix: '); r.bold=True; r.font.size=Pt(9.5); r.font.color.rgb=INDIGO
            r=p.add_run(x['fix']); r.font.size=Pt(9.5); p.paragraph_format.space_after=Pt(6)

    h1('How this was checked')
    bullets([
      'Every page was fetched with a normal GET request, never a HEAD request — some large '
      'sites return a false 404 to HEAD, which produces imaginary broken links.',
      'The crawler identifies itself as ClearPathAudit, respects robots.txt, and requests one '
      'page at a time per site, about a second apart.',
      'Anything flagged as broken was requested twice before being reported, so a single timeout '
      'is not mistaken for a dead link.',
      'Destinations that block automated checks — Amazon, YouTube, social networks, some government '
      'sites — are reported as unverified rather than counted as broken.',
      'App deep links and font or CDN endpoints are excluded; they are not web pages and refusing '
      'a bare request is normal for them.',
    ])
    para('In other words, we would rather under-report than hand you a list of problems that are not '
         'real. If something here looks wrong to you, say so and we will re-check it.',af=12)

    h1('Happy to help')
    rule()
    para('We fix this kind of thing for a living, and we are glad to talk through the list — including '
         'which items genuinely need someone and which you can handle yourself. If there is nothing '
         'here worth paying for, we will tell you that.')
    para('ClearPath Automation',12,True,DARK,af=1)
    para('AI systems · Machine-learning pipelines · Workflow automation',9.5,False,MUTED,af=5)
    para('(224) 628-0264   ·   support@clearpathautomation.io   ·   clearpathautomation.io',
         10,False,INDIGO,af=10)
    para('This review was carried out independently on publicly accessible pages. We have no '
         'affiliation with this business and were not engaged by anyone to produce it. Nothing here '
         'is legal advice.',8.5,False,MUTED,it=True)
    d.save(outdoc)
    subprocess.run(['soffice','--headless','--convert-to','pdf','--outdir',
                    os.path.dirname(os.path.abspath(outdoc)) or '.', outdoc],
                   capture_output=True, timeout=180)
    return outdoc

if __name__=='__main__':
    print(build(sys.argv[1], sys.argv[2], business=sys.argv[3] if len(sys.argv)>3 else None))
