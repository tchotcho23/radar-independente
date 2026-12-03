#!/usr/bin/env python3
"""Radar Independente — panorama diário de mídia independente."""
import os, re, json, html, datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import feedparser, requests

ROOT = Path(__file__).resolve().parent
DOCS = ROOT / "docs"
HISTORY_FILE = ROOT / "historico.json"
SITE_URL = os.environ.get("SITE_URL", "").rstrip("/")
API_KEY = os.environ.get("DEEPSEEK_API_KEY", "")
TG_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TG_CHAT = os.environ.get("TELEGRAM_CHAT_ID", "")
UNSPLASH_KEY = os.environ.get("UNSPLASH_ACCESS_KEY", "")
MODEL = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")
API_URL = "https://api.deepseek.com/chat/completions"

NOW_UTC = datetime.datetime.now(datetime.timezone.utc)
TODAY = NOW_UTC.date().isoformat()
MAX_ITEMS, WINDOW_H = 6, 48 # Janela de 48h para dar tempo de fontes independentes publicarem

LANGS = {
    "pt": {"label": "Português", "dir": "",      "locale": "pt_BR", "target": "português do Brasil", "tz": "America/Sao_Paulo"},
    "en": {"label": "English",   "dir": "en",    "locale": "en_US", "target": "English", "tz": "Europe/London"},
    "es": {"label": "Español",   "dir": "es",    "locale": "es_ES", "target": "español", "tz": "Europe/Madrid"},
}

UI = {
    "pt": {"tagline": "Jornalismo independente, sem filtros.", "why": "Por que importa:",
           "archive": "Arquivo", "about": "Sobre", "feed": "Feed RSS", "edition": "Edição de",
           "back": "← Voltar para hoje", "empty": "Sem notícias relevantes hoje.",
           "ai": "Resumos gerados com apoio de IA. Fontes citadas em cada item.",
           "privacy": "Respeitamos o trabalho dos veículos originais: resumimos e linkamos para as fontes.",
           "explore": "Explore as Editorias", "yesterday": "Notícias de Ontem"},
    "en": {"tagline": "Independent journalism, unfiltered.", "why": "Why it matters:",
           "archive": "Archive", "about": "About", "feed": "RSS Feed", "edition": "Edition of",
           "back": "← Back to today", "empty": "No relevant news today.",
           "ai": "Summaries generated with AI support. Sources cited in every item.",
           "privacy": "We respect original outlets: we summarise and link to the sources.",
           "explore": "Explore Categories", "yesterday": "Yesterday's News"},
    "es": {"tagline": "Periodismo independiente, sin filtros.", "why": "Por qué importa:",
           "archive": "Archivo", "about": "Acerca de", "feed": "Feed RSS", "edition": "Edición del",
           "back": "← Volver a hoy", "empty": "Sin noticias relevantes hoy.",
           "ai": "Resúmenes generados con apoyo de IA. Fuentes citadas en cada ítem.",
           "privacy": "Respetamos el trabajo de los medios originales: resumimos y enlazamos a las fuentes.",
           "explore": "Explorar Categorías", "yesterday": "Noticias de Ayer"},
}

SYSTEM = """Eres el editor de Radar Independente, un portal de noticias focado em jornalismo investigativo, direitos humanos e meio ambiente. 
Tom: sério, analítico, independente e focado em fatos. NUNCA use humor em temas trágicos ou sensíveis.
Nunca inventes fatos: baseie-se apenas nas notícias fornecidas. Responda sempre em JSON válido."""

def norm(t):
    return re.sub(r"[^a-z0-9]", "", t.lower())

def rel(cur, target, page):
    if cur == target: return page
    if cur == "pt":   return f"{target}/{page}"
    if target == "pt": return f"../{page}"
    return f"../{target}/{page}"

def get_date_str(lang):
    tz = ZoneInfo(LANGS[lang]["tz"])
    dt = NOW_UTC.astimezone(tz)
    if lang == "pt": return dt.strftime("%d/%m/%Y às %H:%M (Horário de Brasília)")
    elif lang == "en": return dt.strftime("%d/%m/%Y at %H:%M (London Time)")
    else: return dt.strftime("%d/%m/%Y a las %H:%M (Hora de Madrid)")

def safe_json(text):
    text = text.strip()
    if text.startswith("```json"): text = text[7:]
    if text.startswith("```"): text = text[3:]
    if text.endswith("```"): text = text[:-3]
    return json.loads(text.strip())

def chat(messages, json_mode=True):
    body = {"model": MODEL, "messages": messages, "temperature": 0.3}
    if json_mode: body["response_format"] = {"type": "json_object"}
    r = requests.post(API_URL, timeout=180, json=body,
                      headers={"Authorization": f"Bearer {API_KEY}", "Content-Type": "application/json"})
    if r.status_code != 200:
        print("ERRO NA API DEEPSEEK:", r.text)
        r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]

def get_image(keyword):
    if not UNSPLASH_KEY: return ""
    try:
        headers = {"Authorization": f"Client-ID {UNSPLASH_KEY}"}
        url = f"https://api.unsplash.com/search/photos?query={keyword}&per_page=1&orientation=landscape"
        r = requests.get(url, headers=headers, timeout=10)
        data = r.json()
        if "results" in data and len(data["results"]) > 0:
            return data["results"][0].get("urls", {}).get("regular", "")
    except Exception as e:
        print("Erro Unsplash:", e)
    return ""

def send_telegram(sections):
    if not TG_TOKEN or not TG_CHAT: return
    target_slugs = ["investigacao", "brasil", "direitos-humanos"]
    first_img = ""
    text = f"<b>📡 Radar Independente — {TODAY}</b>\n\n"
    for s in sections:
        if s["slug"] not in target_slugs: continue
        if s.get("blocos"):
            b = s["blocos"][0]
            if not first_img and b.get("image"): first_img = b["image"]
            text += f"<b>{s['name']}</b>\n<i>{b['manchete']}</i>\n"
            resumo = b.get('resumo', '')
            if len(resumo) > 150: resumo = resumo[:147] + "..."
            text += f"{resumo}\n\n"
    text += f"<a href='{SITE_URL}'>Ver portal completo</a>"
    if len(text) > 1000: text = text[:1000] + "..."
    
    try:
        if first_img:
            r = requests.post(f"https://api.telegram.org/bot{TG_TOKEN}/sendPhoto",
                          json={"chat_id": TG_CHAT, "photo": first_img, "caption": text, "parse_mode": "HTML"}, timeout=30)
            if r.status_code != 200:
                requests.post(f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
                          json={"chat_id": TG_CHAT, "text": text, "parse_mode": "HTML"}, timeout=30)
        else:
            requests.post(f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
                          json={"chat_id": TG_CHAT, "text": text, "parse_mode": "HTML"}, timeout=30)
    except Exception as e:
        print("Erro no Telegram:", e)

def fetch_category(cat, seen):
    out = []
    for url in cat["feeds"]:
        if len(out) >= MAX_ITEMS: break
        try:
            feed = feedparser.parse(url, agent="RadarIndependenteBot/1.0")
        except Exception as e:
            print("  feed falhou:", url, e); continue
        src = feed.feed.get("title") or url.split("/")[2]
        for e in feed.entries[:5]:
            link = (getattr(e, "link", "") or "").strip()
            title = re.sub(r"\s+", " ", getattr(e, "title", "") or "").strip()
            if not link or not title: continue
            k = norm(title)[:80]
            if k in seen: continue
            pub = getattr(e, "published_parsed", None)
            if pub:
                dt = datetime.datetime(*pub[:6], tzinfo=datetime.timezone.utc)
                if (NOW_UTC - dt).total_seconds() > WINDOW_H * 3600: continue
            seen.add(k)
            out.append({"title": title, "link": link, "source": src[:40]})
            break
    return out

def summarize(cat, items):
    listing = "\n".join(f"[{i}] {it['title']} — {it['source']}" for i, it in enumerate(items))
    user = f"""Categoria: {cat['name']}
Data: {TODAY}
Notícias: {listing}
Crie DOIS blocos de resumo com 3 itens cada (JSON: "blocos").
Cada bloco precisa de: "manchete", "resumo" (3 frases), "por_que_importa" (1 frase), "keyword" (1-3 palavras em INGLÊS para foto) e "itens" (lista com "idx", "titulo", "comentario")."""
    try:
        data = safe_json(chat([{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]))
    except Exception:
        data = {"blocos": [{"manchete": items[0]["title"], "resumo": "Resumo indisponível.", "por_que_importa": "", "keyword": cat["slug"], "itens": [{"idx": i, "titulo": it["title"], "comentario": ""} for i, it in enumerate(items[:3])]}]}
    
    blocos_render = []
    for b in (data.get("blocos") or []):
        final_itens = []
        for it in (b.get("itens") or []):
            i = it.get("idx")
            if isinstance(i, int) and 0 <= i < len(items):
                final_itens.append({"titulo": it.get("titulo", items[i]["title"]), "comentario": it.get("comentario", ""), "link": items[i]["link"], "source": items[i]["source"]})
        if final_itens:
            kw = b.get("keyword", cat["name"])
            img_url = get_image(kw)
            blocos_render.append({
                "manchete": b.get("manchete", items[0]["title"]), "resumo": b.get("resumo", ""),
                "por_que_importa": b.get("por_que_importa", ""), "itens": final_itens, "image": img_url 
            })
    return {"slug": cat["slug"], "name": cat["name"], "color": cat["color"], "blocos": blocos_render}

def translate(block, lang):
    user = (f"Traduza para {LANGS[lang]['target']}. Mantenha chaves e estrutura. Não altere links, cores ou 'image'. Retorne APENAS o JSON.\n\n" + json.dumps(block, ensure_ascii=False))
    return safe_json(chat([{"role": "system", "content": "Você é um tradutor jornalístico preciso."}, {"role": "user", "content": user}], json_mode=True))

def get_header(lang):
    u = UI[lang]
    date_str = get_date_str(lang)
    svg_logo = '<svg width="32" height="32" viewBox="0 0 100 100" xmlns="http://www.w3.org/2000/svg"><rect x="10" y="10" width="80" height="80" fill="none" stroke="#FF4500" stroke-width="6"/><circle cx="50" cy="50" r="15" fill="#FF4500"/></svg>'
    langs = "".join(f'<a class="{"on" if c == lang else ""}" href="{rel(lang, c, "index.html")}">{LANGS[c]["label"]}</a>' for c in LANGS)
    return f"""
    <header class="site"><div class="wrap">
    <div class="brand">{svg_logo}<h1>Radar Independente</h1></div>
    <p class="tagline">{u['tagline']}</p>
    <div class="meta"><span>{u['edition']} {date_str}</span>
    <span class="langs">{langs}</span></div>
    </div></header>"""

def get_nav(lang, sections):
    links = f'<a href="{rel(lang, lang, "index.html")}">Home</a>'
    links += "".join(f'<a href="{rel(lang, lang, s["slug"] + ".html")}">{s["name"]}</a>' for s in sections)
    return f'<nav class="top-nav"><div class="nav-scroll">{links}</div></nav>'

def render_home(lang, sections_today, sections_yesterday, updated):
    u = UI[lang]
    highlights = ""
    for s in sections_today:
        if s.get("blocos"):
            b = s["blocos"][0] 
            img_tag = f'<img src="{b["image"]}" alt="{s["name"]}">' if b.get("image") else ""
            highlights += f'''
            <a href="{rel(lang, lang, s["slug"] + ".html")}" class="hl-card" style="--cat:{s["color"]}">
                {img_tag}
                <div class="hl-content">
                    <span class="hl-tag">{s["name"]}</span>
                    <h3>{b["manchete"]}</h3>
                    <p>{b["por_que_importa"]}</p>
                </div>
            </a>'''
    
    explore_cards = []
    for s in sections_today:
        explore_cards.append(
            f'<a href="{rel(lang, lang, s["slug"] + ".html")}" class="explore-btn" style="--cat:{s["color"]}">{s["name"]}</a>'
        )

    yesterday_html = ""
    if sections_yesterday:
        y_cards = ""
        for s in sections_yesterday:
            if s.get("blocos"):
                b = s["blocos"][0]
                img_tag = f'<img src="{b["image"]}" alt="{s["name"]}" style="height:120px">' if b.get("image") else ""
                y_cards += f'''
                <article class="card" style="--cat:{s["color"]}">
                    {img_tag}
                    <div class="card-content">
                        <span class="tag">{s["name"]}</span>
                        <h2 style="font-size:18px">{b["manchete"]}</h2>
                        <p class="lead" style="font-size:13px">{b["resumo"][:100]}...</p>
                    </div>
                </article>'''
        yesterday_html = f'''
        <div style="margin-top: 50px; border-top: 2px dashed var(--line); padding-top: 20px;">
            <h2 style="font-family:Georgia,serif;font-size:22px;margin-bottom:20px;color:var(--muted)">{u['yesterday']}</h2>
            <div class="grid">{y_cards}</div>
        </div>'''

    return f"""<!doctype html><html lang="{lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Radar Independente — {TODAY}</title><link rel="stylesheet" href="{'' if lang == 'pt' else '../'}style.css"></head><body>
    {get_header(lang)}
    {get_nav(lang, sections_today)}
    <section class="highlights"><div class="wrap">{highlights}</div></section>
    <main><div class="wrap">
        <h2 style="font-family:Georgia,serif;font-size:24px;margin:20px 0 20px 0;text-align:center">{u['explore']}</h2>
        <div class="explore-grid">{''.join(explore_cards)}</div>
        {yesterday_html}
    </div></main>
    <footer class="site"><div class="wrap"><p>{u['ai']}<br>{u['privacy']}</p>
    <p><a href="{rel(lang, lang, 'archive.html')}">{u['archive']}</a> · <a href="{rel(lang, lang, 'about.html')}">{u['about']}</a></p></div></footer></body></html>"""

def render_category(lang, section):
    u = UI[lang]
    cards_html = ""
    for b in section.get("blocos", []):
        lis = "".join(
            f'<li><a href="{html.escape(i["link"])}" target="_blank" rel="noopener">{html.escape(i["titulo"])}</a><span class="src">{html.escape(i["source"])}</span>' + (f'<p class="cm">{html.escape(i["comentario"])}</p>' if i.get("comentario") else "") + "</li>" for i in b["itens"])
        img_tag = f'<img src="{b["image"]}" alt="{section["name"]}">' if b.get("image") else ""
        cards_html += f"""
        <article class="card" style="--cat:{section['color']};margin-bottom:22px">
            {img_tag}
            <div class="card-content">
                <span class="tag">{section['name']}</span>
                <h2>{html.escape(b['manchete'])}</h2>
                <p class="lead">{html.escape(b['resumo'])}</p>
                <p class="why"><strong>{u['why']}</strong> {html.escape(b['por_que_importa'])}</p>
                <ul class="items">{lis}</ul>
            </div>
        </article>"""
    return f"""<!doctype html><html lang="{lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>{section['name']} — Radar Independente</title><link rel="stylesheet" href="{'' if lang == 'pt' else '../'}style.css"></head><body>
    {get_header(lang)}
    {get_nav(lang, [section])}
    <main><div class="wrap" style="max-width:800px">
    {cards_html}
    <p style="margin-top:20px"><a href="{rel(lang, lang, 'index.html')}">{u['back']}</a></p>
    </div></main>
    <footer class="site"><div class="wrap"><p>{u['ai']}</p></div></footer></body></html>"""

def render_static(lang, page):
    u = UI[lang]
    if page == "about":
        title, body = u["about"], f"<p>{u['ai']}</p><p>{u['privacy']}</p>"
    else:
        folder = DOCS if lang == "pt" else DOCS / lang
        dates = sorted([p.stem for p in folder.glob("[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9].html")], reverse=True)
        links = "".join(f'<li><a href="{d}.html">{u["edition"]} {d}</a></li>' for d in dates)
        title, body = u["archive"], f"<ul>{links}</ul>"
    return f"""<!doctype html><html lang="{lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>{title} — Radar Independente</title><link rel="stylesheet" href="{'' if lang == 'pt' else '../'}style.css"></head><body>
    {get_header(lang)}
    <main><div class="wrap" style="max-width:760px"><h2 style="font-family:Georgia,serif">{title}</h2>{body}
    <p><a href="{rel(lang, lang, 'index.html')}">{u['back']}</a></p></div></main></body></html>"""

def write_feed(lang, sections):
    u = UI[lang]
    items = ""
    for s in sections:
        for b in s.get("blocos", []):
            items += f"<item><title>{html.escape(b['manchete'])}</title><link>{SITE_URL}/{rel(lang, lang, TODAY + '.html')}</link>"
            items += f"<guid isPermaLink=\"false\">{lang}-{TODAY}-{s['slug']}-{norm(b['manchete'])[:10]}</guid><description>{html.escape(b['resumo'])}</description><category>{html.escape(s['name'])}</category></item>"
    xml = (f'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>Radar Independente ({lang})</title>'
           f'<link>{SITE_URL}/{rel(lang, lang, "index.html")}</link><description>{html.escape(u["tagline"])}</description>'
           f'<language>{LANGS[lang]["locale"]}</language>{items}</channel></rss>')
    (DOCS / ("" if lang == "pt" else lang) / "feed.xml").write_text(xml, encoding="utf-8")

def main():
    if not API_KEY: raise SystemExit("DEEPSEEK_API_KEY não configurada.")
    DOCS.mkdir(exist_ok=True)
    (DOCS / ".nojekyll").touch()
    (DOCS / "style.css").write_text((ROOT / "style.css").read_text(encoding="utf-8"), encoding="utf-8")
    for code, L in LANGS.items():
        if L["dir"]: (DOCS / L["dir"]).mkdir(exist_ok=True)

    cats = json.loads((ROOT / "feeds.json").read_text(encoding="utf-8"))["categories"]
    seen, pt_sections = set(), []
    
    print("--- INICIANDO COLETA ---")
    for cat in cats:
        print(f"Coletando {cat['name']}...")
        items = fetch_category(cat, seen)
        if not items: continue
        pt_sections.append(summarize(cat, items))

    yesterday_sections = []
    if HISTORY_FILE.exists():
        try:
            hist_data = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
            if hist_data.get("date") != TODAY:
                yesterday_sections = hist_data.get("sections", [])
        except Exception as e:
            print("Erro ao ler histórico:", e)

    HISTORY_FILE.write_text(json.dumps({"date": TODAY, "sections": pt_sections}, ensure_ascii=False, indent=2), encoding="utf-8")

    print("--- ENVIANDO TELEGRAM ---")
    send_telegram(pt_sections)

    print("--- TRADUZINDO E PUBLICANDO ---")
    updated = NOW_UTC.strftime("%H:%M")
    for lang in LANGS:
        sections_lang = []
        for s in pt_sections:
            if lang == "pt": sections_lang.append(s)
            else:
                try: sections_lang.append(translate(s, lang))
                except: sections_lang.append(s)

        yesterday_lang = []
        for s in yesterday_sections:
            if lang == "pt": yesterday_lang.append(s)
            else:
                try: yesterday_lang.append(translate(s, lang))
                except: yesterday_lang.append(s)

        folder = DOCS if lang == "pt" else DOCS / lang
        
        home_page = render_home(lang, sections_lang, yesterday_lang, updated)
        (folder / "index.html").write_text(home_page, encoding="utf-8")
        (folder / f"{TODAY}.html").write_text(home_page, encoding="utf-8")
        
        for s in sections_lang:
            cat_page = render_category(lang, s)
            (folder / f"{s['slug']}.html").write_text(cat_page, encoding="utf-8")
            
        (folder / "about.html").write_text(render_static(lang, "about"), encoding="utf-8")
        (folder / "archive.html").write_text(render_static(lang, "archive"), encoding="utf-8")
        write_feed(lang, sections_lang)
        print(f"  {lang}: publicado")

if __name__ == "__main__":
    main()
