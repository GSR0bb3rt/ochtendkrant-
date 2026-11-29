#!/usr/bin/env python3
"""Bouwt elke ochtend een EPUB-krantje + OPDS-catalogus voor de e-reader.

Alleen standaardbibliotheek, geen installaties nodig.
  python build.py          -> echte bronnen (GUARDIAN_KEY als omgevingsvariabele)
  python build.py --demo   -> voorbeeldinhoud zonder internet (om de opmaak te testen)
"""
import datetime as dt
import html
import json
import os
import re
import sys
import urllib.parse
import urllib.request
import zipfile
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Amsterdam")
UA = "Mozilla/5.0 (compatible; Ochtendkrant/1.0; persoonlijk gebruik)"
DAGEN = ["maandag", "dinsdag", "woensdag", "donderdag", "vrijdag", "zaterdag", "zondag"]
MAANDEN = ["januari", "februari", "maart", "april", "mei", "juni", "juli", "augustus",
           "september", "oktober", "november", "december"]
esc = html.escape


# ---------- hulpfuncties ----------
def fetch(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def plain(s):
    s = re.sub(r"<[^>]+>", " ", s or "")
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


ALLOWED = {"p", "h2", "h3", "h4", "em", "strong", "b", "i", "blockquote", "ul", "ol", "li", "br"}
SKIP = {"script", "style", "figure", "aside", "iframe", "svg", "noscript", "form", "button"}


class Clean(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in SKIP:
            self.skip += 1
        elif not self.skip and tag in ALLOWED:
            self.out.append("<br/>" if tag == "br" else f"<{tag}>")

    def handle_endtag(self, tag):
        if tag in SKIP:
            self.skip = max(0, self.skip - 1)
        elif not self.skip and tag in ALLOWED and tag != "br":
            self.out.append(f"</{tag}>")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(esc(data, quote=False))


def safe_html(s):
    """Maakt van bron-HTML net genoeg XHTML voor een e-reader; valt terug op platte tekst."""
    p = Clean()
    try:
        p.feed(s or "")
        p.close()
        cleaned = "".join(p.out)
        ET.fromstring(f"<div>{cleaned}</div>")
        return cleaned
    except Exception:
        alinea = re.split(r"\n\s*\n", html.unescape(re.sub(r"<[^>]+>", "\n\n", s or "")))
        return "".join(f"<p>{esc(a.strip())}</p>" for a in alinea if a.strip())


def parse_date(s):
    if not s:
        return None
    try:
        d = parsedate_to_datetime(s)
    except Exception:
        try:
            d = dt.datetime.fromisoformat(s.strip().replace("Z", "+00:00"))
        except Exception:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=dt.timezone.utc)
    return d


def nl_datum(d):
    return f"{DAGEN[d.weekday()]} {d.day} {MAANDEN[d.month - 1]} {d.year}"


# ---------- bronnen ----------
def lees_rss(src):
    root = ET.fromstring(fetch(src["url"]))
    atom = "{http://www.w3.org/2005/Atom}"
    items = []
    for it in root.iter("item"):
        items.append(dict(title=plain(it.findtext("title")), link=(it.findtext("link") or "").strip(),
                          intro=plain(it.findtext("description")), body=None, byline="",
                          date=parse_date(it.findtext("pubDate"))))
    for e in root.iter(atom + "entry"):
        link = e.find(atom + "link")
        items.append(dict(title=plain(e.findtext(atom + "title")),
                          link=(link.get("href") if link is not None else "") or "",
                          intro=plain(e.findtext(atom + "summary")), body=None, byline="",
                          date=parse_date(e.findtext(atom + "updated") or e.findtext(atom + "published"))))
    return items


def lees_guardian(src, key, nu, uren):
    params = {"section": src["sectie"], "order-by": "newest", "page-size": str(src.get("max", 5)),
              "show-fields": "trailText,body,byline", "api-key": key,
              "from-date": (nu - dt.timedelta(hours=uren)).date().isoformat()}
    data = json.loads(fetch("https://content.guardianapis.com/search?" + urllib.parse.urlencode(params)))
    items = []
    for r in data["response"]["results"]:
        f = r.get("fields", {})
        items.append(dict(title=r["webTitle"], link=r["webUrl"], intro=plain(f.get("trailText", "")),
                          body=f.get("body"), byline=f.get("byline", ""),
                          date=parse_date(r.get("webPublicationDate"))))
    return items


def kies(items, src, nu, uren):
    grens = nu - dt.timedelta(hours=uren)
    items = [i for i in items if i["title"] and (not i["date"] or i["date"] >= grens)]
    kw = [k.lower() for k in src.get("zoekwoorden", [])]

    def score(i):
        tekst = (i["title"] + " " + i["intro"]).lower()
        return sum(1 for k in kw if k in tekst)

    if kw and src.get("alleen_met_zoekwoord"):
        items = [i for i in items if score(i) > 0]
    items.sort(key=lambda i: (-score(i), -(i["date"].timestamp() if i["date"] else 0)))
    return items[: src.get("max", 5)]


def demo_items(sectie):
    nu = dt.datetime.now(dt.timezone.utc)
    return [dict(title=f"Voorbeeldartikel {n} in {sectie}", link=f"https://example.org/{abs(hash(sectie)) % 1000}/{n}",
                 intro="Dit is een korte intro, zoals die uit een RSS-feed komt.",
                 body="<p>Dit is een voorbeeldtekst met <em>nadruk</em> en een tweede zin.</p>"
                      "<h2>Tussenkopje</h2><p>Nog een alinea om de opmaak op het scherm te beoordelen.</p>" if n == 1 else None,
                 byline="Voorbeeld Auteur", date=nu) for n in (1, 2)]


# ---------- EPUB ----------
CSS = """body{line-height:1.45}h1{font-size:1.4em;margin:0 0 .3em}h2{font-size:1.15em}
.meta{font-size:.8em;color:#444;margin:0 0 1em}.kopje{margin:.2em 0}.noot{font-size:.85em;margin-top:1.2em}"""


def pagina(titel, body):
    return ('<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html>\n'
            '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" lang="nl" xml:lang="nl">'
            f'<head><meta charset="utf-8"/><title>{esc(titel)}</title>'
            '<link rel="stylesheet" type="text/css" href="style.css"/></head>'
            f'<body>{body}</body></html>')


def bouw_epub(pad, titel, nu, secties, fouten):
    uid = "ochtendkrant-" + nu.strftime("%Y%m%d")
    pagina_lijst = []  # (file, title, niveau)
    files = {}
    n = 0

    voor = (f'<h1>{esc(titel)}</h1><p class="meta">{esc(nl_datum(nu))}</p>'
            "<p>Inhoud staat in het menu van je reader.</p>")
    files["voorpagina.xhtml"] = pagina(titel, voor)
    pagina_lijst.append(("voorpagina.xhtml", titel, 0))

    for si, sec in enumerate(secties, 1):
        kop = "".join(f'<p class="kopje">• {esc(a["title"])}</p>' for a in sec["artikelen"])
        sf = f"sectie{si}.xhtml"
        files[sf] = pagina(sec["titel"], f'<h1>{esc(sec["titel"])}</h1>{kop}')
        pagina_lijst.append((sf, sec["titel"], 1))
        for a in sec["artikelen"]:
            n += 1
            af = f"a{n:03d}.xhtml"
            meta = " · ".join(x for x in [a["bron"], a["byline"],
                                          a["date"].astimezone(TZ).strftime("%H:%M") if a["date"] else ""] if x)
            if a["body"]:
                tekst = safe_html(a["body"])
                noot = f'<p class="noot"><a href="{esc(a["link"])}">{esc(a["link"])}</a></p>'
            else:
                tekst = f"<p>{esc(a['intro'])}</p>" if a["intro"] else ""
                extra = " Betaalmuur: lees het hele stuk in de app." if a["betaalmuur"] else ""
                noot = f'<p class="noot">Alleen kop en intro.{esc(extra)}<br/><a href="{esc(a["link"])}">{esc(a["link"])}</a></p>'
            files[af] = pagina(a["title"], f'<h1>{esc(a["title"])}</h1><p class="meta">{esc(meta)}</p>{tekst}{noot}')
            pagina_lijst.append((af, a["title"], 2))

    if fouten:
        regels = "".join(f"<li>{esc(f)}</li>" for f in fouten)
        files["bronnen.xhtml"] = pagina("Storingen", f"<h1>Niet gelukt vanochtend</h1><ul>{regels}</ul>")
        pagina_lijst.append(("bronnen.xhtml", "Storingen", 1))

    # nav (EPUB3)
    nav, diepte = [], 0
    for f, t, niv in pagina_lijst:
        if niv == 2 and diepte == 1:
            nav[-1] = nav[-1].replace("</li>", "<ol>")
            diepte = 2
        if niv < 2 and diepte == 2:
            nav.append("</ol></li>")
            diepte = 1
        nav.append(f'<li><a href="{f}">{esc(t)}</a></li>')
        if niv == 1:
            diepte = 1
    if diepte == 2:
        nav.append("</ol></li>")
    nav_xml = pagina("Inhoud", '<nav epub:type="toc" id="toc"><h1>Inhoud</h1><ol>' + "".join(nav) + "</ol></nav>")

    # ncx (EPUB2, voor oudere readers) - vlak, met sectie-prefix
    ncx_pts = "".join(
        f'<navPoint id="n{i}" playOrder="{i}"><navLabel><text>{esc(("   " if niv == 2 else "") + t)}</text></navLabel>'
        f'<content src="{f}"/></navPoint>' for i, (f, t, niv) in enumerate(pagina_lijst, 1))
    ncx = ('<?xml version="1.0" encoding="utf-8"?><ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">'
           f'<head><meta name="dtb:uid" content="{uid}"/></head><docTitle><text>{esc(titel)}</text></docTitle>'
           f"<navMap>{ncx_pts}</navMap></ncx>")

    manifest = "".join(f'<item id="{f[:-6]}" href="{f}" media-type="application/xhtml+xml"/>' for f, _, _ in pagina_lijst)
    spine = "".join(f'<itemref idref="{f[:-6]}"/>' for f, _, _ in pagina_lijst)
    opf = ('<?xml version="1.0" encoding="utf-8"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid">'
           '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
           f'<dc:identifier id="uid">{uid}</dc:identifier><dc:title>{esc(titel)} – {esc(nl_datum(nu))}</dc:title>'
           '<dc:language>nl</dc:language><dc:creator>Ochtendkrant</dc:creator>'
           f'<meta property="dcterms:modified">{nu.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}</meta></metadata>'
           '<manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
           '<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>'
           f'<item id="css" href="style.css" media-type="text/css"/>{manifest}</manifest>'
           f'<spine toc="ncx">{spine}</spine></package>')
    container = ('<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                 '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')

    with zipfile.ZipFile(pad, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip")  # eerst, ongecomprimeerd
        z.writestr("META-INF/container.xml", container, zipfile.ZIP_DEFLATED)
        z.writestr("OEBPS/content.opf", opf, zipfile.ZIP_DEFLATED)
        z.writestr("OEBPS/nav.xhtml", nav_xml, zipfile.ZIP_DEFLATED)
        z.writestr("OEBPS/toc.ncx", ncx, zipfile.ZIP_DEFLATED)
        z.writestr("OEBPS/style.css", CSS, zipfile.ZIP_DEFLATED)
        for f, x in files.items():
            z.writestr("OEBPS/" + f, x, zipfile.ZIP_DEFLATED)


def schrijf_site(uit, titel, nu, bestand):
    basis = os.environ.get("SITE_URL", "").rstrip("/")
    pre = basis + "/" if basis else ""
    t = f"{titel} – {nl_datum(nu)}"
    stamp = nu.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    opds = ('<?xml version="1.0" encoding="utf-8"?><feed xmlns="http://www.w3.org/2005/Atom" xmlns:dc="http://purl.org/dc/terms/">'
            f"<id>urn:ochtendkrant</id><title>{esc(titel)}</title><updated>{stamp}</updated><author><name>Ochtendkrant</name></author>"
            f'<link rel="self" href="{pre}opds.xml" type="application/atom+xml;profile=opds-catalog;kind=acquisition"/>'
            f'<link rel="start" href="{pre}opds.xml" type="application/atom+xml;profile=opds-catalog;kind=acquisition"/>'
            f"<entry><title>{esc(t)}</title><id>urn:ochtendkrant:{nu.strftime('%Y%m%d')}</id><updated>{stamp}</updated>"
            "<author><name>Ochtendkrant</name></author><dc:language>nl</dc:language>"
            f'<link rel="http://opds-spec.org/acquisition" href="{pre}{bestand}" type="application/epub+zip"/></entry></feed>')
    with open(os.path.join(uit, "opds.xml"), "w", encoding="utf-8") as f:
        f.write(opds)
    with open(os.path.join(uit, "index.html"), "w", encoding="utf-8") as f:
        f.write(f'<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
                f'<title>{esc(titel)}</title><body style="font-family:sans-serif;max-width:30em;margin:2em auto;padding:0 1em">'
                f'<h1>{esc(titel)}</h1><p><a href="{bestand}">{esc(t)}</a> (EPUB)</p>'
                '<p>OPDS-catalogus voor je e-reader: <code>opds.xml</code></p></body>')


# ---------- hoofdprogramma ----------
def main():
    demo = "--demo" in sys.argv
    cfg = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json"), encoding="utf-8"))
    uren = cfg.get("max_leeftijd_uren", 40)
    nu = dt.datetime.now(TZ)
    key = os.environ.get("GUARDIAN_KEY", "")
    uit = os.path.join(os.path.dirname(os.path.abspath(__file__)), "site")
    os.makedirs(uit, exist_ok=True)

    gezien, secties, fouten = set(), [], []
    for sec in cfg["secties"]:
        arts = []
        for src in sec["bronnen"]:
            try:
                if demo:
                    items = demo_items(sec["titel"])
                elif src["type"] == "guardian":
                    if not key:
                        raise RuntimeError("GUARDIAN_KEY ontbreekt")
                    items = lees_guardian(src, key, nu, uren)
                else:
                    items = lees_rss(src)
                for i in (items if demo else kies(items, src, nu, uren)):
                    if i["link"] in gezien:
                        continue
                    gezien.add(i["link"])
                    i.update(bron=src["naam"], betaalmuur=src.get("betaalmuur", False))
                    arts.append(i)
            except Exception as e:  # een kapotte bron mag het krantje niet breken
                fouten.append(f'{src["naam"]} ({sec["titel"]}): {type(e).__name__}: {e}')
        if arts:
            secties.append(dict(titel=sec["titel"], artikelen=arts))

    totaal = sum(len(s["artikelen"]) for s in secties)
    for f in fouten:
        print("WAARSCHUWING:", f, file=sys.stderr)
    if totaal == 0:
        sys.exit("Geen enkel artikel gevonden; geen krantje gemaakt.")

    bestand = f"ochtendkrant-{nu.strftime('%Y-%m-%d')}.epub"
    bouw_epub(os.path.join(uit, bestand), cfg["titel"], nu, secties, fouten)
    bouw_epub(os.path.join(uit, "krant.epub"), cfg["titel"], nu, secties, fouten)
    schrijf_site(uit, cfg["titel"], nu, bestand)
    print(f"Klaar: {totaal} artikelen in {bestand}")


if __name__ == "__main__":
    main()
