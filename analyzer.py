"""
Módulo de análise técnica de sites.
Não usa nenhuma chamada de IA - apenas requests HTTP + parsing de HTML/regex.
"""
import os
import re
import requests
import time
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse

PAGESPEED_API = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"
GTM_JS_URL = "https://www.googletagmanager.com/gtm.js"
TIMEOUT_PAGESPEED = 120
TIMEOUT_HTTP = 25
UA_HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"),
    "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
}

# A chave vem de st.secrets / variável de ambiente PAGESPEED_API_KEY. Nunca deixe chave no código.
DEFAULT_PAGESPEED_API_KEY = ""

OPPORTUNITIES_MAP = {
    "Reduce unused JavaScript": "Reduzir JavaScript não utilizado",
    "Reduce unused CSS": "Reduzir CSS não utilizado",
    "Minify CSS": "Minificar CSS",
    "Minify JavaScript": "Minificar JavaScript",
    "Eliminate render-blocking resources": "Eliminar recursos que bloqueiam a renderização",
    "Efficiently encode images": "Codificar imagens de forma eficiente",
    "Enable text compression": "Ativar compressão de texto (Gzip/Brotli)",
    "Properly size images": "Dimensionar imagens adequadamente",
    "Serve images in next-gen formats": "Servir imagens em formatos de última geração (WebP/AVIF)",
    "Defer offscreen images": "Adiar o carregamento de imagens fora da tela (Lazy Loading)",
}


# Auditorias do Lighthouse que indicam problema de uso no celular (rodadas no PageSpeed mobile).
MOBILE_UX_AUDITS = {
    "viewport": "critico",            # viewport ausente ou sem width=device-width
    "meta-viewport": "critico",       # zoom bloqueado (user-scalable=no / maximum-scale baixo)
    "content-width": "critico",       # conteúdo mais largo que a tela (rolagem horizontal)
    "font-size": "aviso",             # textos pequenos demais para ler sem zoom
    "tap-targets": "aviso",           # botões e links pequenos ou colados
    "target-size": "aviso",           # idem (versão WCAG 2.5.8 nas versões novas do Lighthouse)
    "color-contrast": "aviso",        # contraste insuficiente, pior sob luz do sol
    "image-size-responsive": "sugestao",
    "label": "aviso",                 # campos de formulário sem rótulo
    "button-name": "aviso",
    "link-name": "sugestao",
    "paste-preventing-inputs": "aviso",
}

METRIC_AUDITS = {"first-contentful-paint", "largest-contentful-paint", "total-blocking-time",
                 "cumulative-layout-shift", "speed-index", "interactive", "max-potential-fid"}


def get_pagespeed(url: str, strategy: str = "mobile", api_key: str = None) -> dict:
    api_key = api_key or os.environ.get("PAGESPEED_API_KEY") or None
    # No mobile, o Lighthouse abre a página num celular emulado: aproveitamos a mesma execução
    # para colher acessibilidade/boas práticas (alvos de toque, contraste, zoom) e o print da tela.
    categories = (["performance", "accessibility", "best-practices", "seo"] if strategy == "mobile"
                  else ["performance", "seo"])

    params = {
        "url": url, 
        "strategy": strategy, 
        "category": categories,
        "locale": "pt_BR"
    }
    if api_key:
        params["key"] = api_key

    data = None
    last_error = ""

    for attempt in range(2):
        try:
            current_params = params.copy()
            if attempt == 1:
                current_params.pop("locale", None)

            resp = requests.get(PAGESPEED_API, params=current_params, timeout=TIMEOUT_PAGESPEED)
            try:
                res_json = resp.json()
            except ValueError:
                res_json = {}

            if resp.ok and "error" not in res_json and "lighthouseResult" in res_json:
                data = res_json
                break
            # Nunca usar str(exception) aqui: a mensagem do requests traz a URL com a chave de API.
            api_msg = (res_json.get("error") or {}).get("message", "") if isinstance(res_json, dict) else ""
            if resp.status_code == 429:
                last_error = "HTTP 429: cota do PageSpeed esgotada (configure PAGESPEED_API_KEY)"
            else:
                last_error = f"HTTP {resp.status_code}: {api_msg or 'erro na API do Google'}"
        except requests.Timeout:
            last_error = "tempo esgotado ao consultar o PageSpeed"
        except requests.RequestException as e:
            last_error = f"falha de conexão com o PageSpeed ({type(e).__name__})"

        time.sleep(1)

    if not data:
        return {"error": last_error or "Não foi possível obter dados do Google PageSpeed."}

    lh = data.get("lighthouseResult", {})
    cats = lh.get("categories", {})
    audits = lh.get("audits", {})

    def score(cat):
        try:
            return round(cats[cat]["score"] * 100)
        except (KeyError, TypeError):
            return None

    def metric(key):
        try:
            return audits[key]["displayValue"]
        except KeyError:
            return "-"

    perf_score = score("performance")
    
    if perf_score is not None:
        if perf_score < 80:
            interpretation = {"level": "red", "text": "Melhorias no desempenho necessárias para campanhas."}
        elif 80 <= perf_score <= 90:
            interpretation = {"level": "orange", "text": "Pontuação positiva, com oportunidades de melhoria."}
        else:
            interpretation = {"level": "none", "text": "Boa pontuação!"}
    else:
        interpretation = {"level": "none", "text": "Pontuação indisponível."}

    # Lighthouse antigo marca oportunidades com details.type == "opportunity";
    # a partir do Lighthouse 12/13 elas viram "insights" (id terminado em -insight) com metricSavings.
    opportunities = []
    for key, audit in audits.items():
        sc = audit.get("score")
        if key in METRIC_AUDITS or sc is None or sc >= 0.9:
            continue
        details = audit.get("details") or {}
        metric_savings = audit.get("metricSavings") or {}
        savings = details.get("overallSavingsMs") or max(
            [v for k, v in metric_savings.items() if k in ("LCP", "FCP") and isinstance(v, (int, float))] or [0])
        is_opp = details.get("type") == "opportunity" or key.endswith("-insight") or savings > 0
        if not is_opp:
            continue
        raw_title = audit.get("title", key)
        opportunities.append({
            "id": key,
            "title": OPPORTUNITIES_MAP.get(raw_title, raw_title),
            "description": re.sub(r"\[(.*?)\]\(.*?\)", r"\1", audit.get("description", "")),
            "savings_ms": savings or 0,
            "display_value": audit.get("displayValue", ""),
        })
    opportunities.sort(key=lambda x: -x["savings_ms"])

    ux_audits = []
    if strategy == "mobile":
        for key in MOBILE_UX_AUDITS:
            audit = audits.get(key)
            if not audit or audit.get("score") is None or audit.get("score") >= 0.9:
                continue
            items = (audit.get("details") or {}).get("items") or []
            ux_audits.append({
                "id": key,
                "title": audit.get("title", key),
                "description": re.sub(r"\[(.*?)\]\(.*?\)", r"\1", audit.get("description", "")),
                "count": len(items),
            })

    final_shot = ((audits.get("final-screenshot") or {}).get("details") or {}).get("data", "")
    full_shot = ((lh.get("fullPageScreenshot") or {}).get("screenshot") or {})

    return {
        "strategy": strategy,
        "interpretation": interpretation,
        "scores": {
            "performance": perf_score,
            "accessibility": score("accessibility"),
            "best_practices": score("best-practices"),
            "seo": score("seo"),
        },
        "vitals": {
            "fcp": metric("first-contentful-paint"),
            "lcp": metric("largest-contentful-paint"),
            "tbt": metric("total-blocking-time"),
            "cls": metric("cumulative-layout-shift"),
            "speed_index": metric("speed-index"),
        },
        "opportunities": opportunities[:6],
        "ux_audits": ux_audits,
        # Prints da renderização do Lighthouse (data URI). Usados no relatório e na análise visual da IA.
        "screenshot": final_shot if final_shot.startswith("data:image") else "",
        "full_page_screenshot": full_shot.get("data", "") if str(full_shot.get("data", "")).startswith("data:image") else "",
    }


def fetch_html(url: str) -> str:
    headers = {**UA_HEADERS, "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"}
    resp = requests.get(url, headers=headers, timeout=TIMEOUT_HTTP, allow_redirects=True)
    resp.raise_for_status()
    return resp.text


def extract_page_context(html: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    title = soup.find("title")
    title_text = title.text.strip() if title else ""

    meta_desc = soup.find("meta", attrs={"name": "description"})
    desc_text = meta_desc.get("content", "").strip() if meta_desc else ""

    h1_list = [h.get_text().strip() for h in soup.find_all("h1") if h.get_text().strip()]
    h2_list = [h.get_text().strip() for h in soup.find_all("h2") if h.get_text().strip()][:5]

    cta_buttons = []
    for elem in soup.find_all(["a", "button"]):
        txt = elem.get_text().strip()
        if txt and len(txt) < 50 and any(w in txt.lower() for w in ["comprar", "contratar", "solicitar", "falar", "whatsapp", "orçamento", "saiba mais"]):
            cta_buttons.append(txt)

    whatsapp_links = [a.get("href") for a in soup.find_all("a", href=True)
                      if re.search(r"(wa\.me|api\.whatsapp\.com|whatsapp:)", a.get("href", ""), re.I)]
    tel_links = [a.get("href") for a in soup.find_all("a", href=True) if a.get("href", "").startswith("tel:")]

    return {
        "title": title_text,
        "whatsapp_links": len(whatsapp_links),
        "tel_links": len(tel_links),
        "meta_description": desc_text,
        "h1": h1_list,
        "h2_exemplos": h2_list,
        "ctas_encontrados": list(set(cta_buttons))[:6]
    }


def check_broken_links(html: str, base_url: str) -> list:
    soup = BeautifulSoup(html, "html.parser")
    parsed_base = urlparse(base_url)
    broken_links = []
    
    links = set()
    for a in soup.find_all("a", href=True):
        href = a.get("href", "").strip()
        if href and not href.startswith(("#", "javascript:", "mailto:", "tel:", "wa.me", "whatsapp:")):
            abs_url = urljoin(base_url, href)
            if urlparse(abs_url).netloc == parsed_base.netloc:
                links.add(abs_url)

    for link in list(links)[:15]:
        try:
            resp = requests.head(link, headers=UA_HEADERS, timeout=5, allow_redirects=True)
            if resp.status_code in (404, 500, 502, 503):
                broken_links.append({"url": link, "status": resp.status_code})
        except Exception:
            continue

    return broken_links


def fetch_gtm_containers_content(html: str) -> str:
    gtm_ids = sorted(set(re.findall(r"GTM-[A-Z0-9]+", html)))
    chunks = []
    for gtm_id in gtm_ids:
        try:
            resp = requests.get(GTM_JS_URL, params={"id": gtm_id}, headers=UA_HEADERS, timeout=TIMEOUT_HTTP)
            if resp.ok:
                chunks.append(resp.text)
        except Exception:
            continue
    return "\n".join(chunks)


def detect_tags(html: str, gtm_js_content: str = "") -> dict:
    combined = html + "\n" + gtm_js_content
    pixel_matches = re.findall(r"fbq\(\\?['\"]init\\?['\"],\s*\\?['\"](\d{13,16})\\?['\"]", combined)
    pixel_matches += re.findall(r"id=(\d{13,16})", combined)

    findings = {
        "gtm_containers": sorted(set(re.findall(r"GTM-[A-Z0-9]+", html))),
        "ga4_properties": sorted(set(re.findall(r"\bG-[A-Z0-9]{6,}\b", combined))),
        "google_ads_ids": sorted(set(re.findall(r"\bAW-[0-9]{5,}\b", combined))),
        "meta_pixel_ids": sorted(set(pixel_matches)),
    }

    issues = []
    if len(findings["gtm_containers"]) > 1:
        issues.append(f"Mais de um contêiner GTM encontrado ({', '.join(findings['gtm_containers'])})")
    if not findings["gtm_containers"] and not findings["ga4_properties"] and not findings["google_ads_ids"] and not findings["meta_pixel_ids"]:
        issues.append("Nenhuma tag de rastreamento foi detectada.")
    findings["issues"] = issues
    return findings


TY_WORDS = r"(obrigad|thank|sucesso|success|agradec|confirmacao|confirmação|thanks)"
# Chaves que costumam guardar a URL de redirecionamento pós-envio (inputs ocultos, data-*, JSON de construtores).
REDIRECT_KEYS = r"(redirect|redirect_to|redirect_url|_next|_redirect|return_url|returnurl|success_url|url_retorno|thank_you_url|thankyou)"

# Formulários carregados por script/iframe: (nome, regex no HTML, regex de redirecionamento conhecido)
SCRIPT_FORM_PROVIDERS = [
    ("RD Station", r"(d335luupugsy2\.cloudfront\.net|rdstation|RDStationForms|data-rd-form-id|rd-form)",
     r"(redirect_to|url_retorno)"),
    ("HubSpot", r"(js\.hsforms\.net|hbspt\.forms\.create|hs-form)", r"(redirectUrl|inlineMessage)"),
    ("Typeform", r"(embed\.typeform\.com|data-tf-widget|form\.typeform\.com)", r"(redirect-target|data-tf-redirect)"),
    ("Google Forms", r"docs\.google\.com/forms", None),
    ("JotForm", r"(jotform\.com|jotfor\.ms)", None),
    ("Pipedrive Web Forms", r"webforms\.pipedrive\.com", None),
    ("ActiveCampaign", r"(activehosted\.com/f/embed|_form_\d+_)", None),
    ("Mailchimp", r"list-manage\.com/subscribe", None),
    ("Leadster", r"leadster", None),
]

# Construtores que enviam por AJAX e ficam na mesma página (sem obrigado) a menos que configurem redirect.
AJAX_BUILDERS = [
    ("Elementor", lambda f: "elementor-form" in " ".join(f.get("class", []))),
    ("Contact Form 7", lambda f: "wpcf7-form" in " ".join(f.get("class", []))),
    ("WPForms", lambda f: (f.get("id") or "").startswith("wpforms-form")),
    ("Gravity Forms", lambda f: (f.get("id") or "").startswith("gform_")),
    ("Ninja Forms", lambda f: "nf-form" in " ".join(f.get("class", []))),
    ("Formidable", lambda f: "frm-show-form" in " ".join(f.get("class", []))),
]


def _is_non_lead_form(form) -> bool:
    """Busca, login, carrinho, filtros: não são formulários de captura."""
    role = (form.get("role") or "").lower()
    cls = " ".join(form.get("class", [])).lower()
    fid = (form.get("id") or "").lower()
    action = (form.get("action") or "").lower()
    if role == "search" or "search" in cls or "search" in fid or "busca" in cls or "busca" in fid:
        return True
    if form.find("input", attrs={"type": "password"}):
        return True
    if re.search(r"(/cart|/carrinho|/checkout|add-to-cart|/login|/wp-login|[?&]s=$|/search|/busca)", action):
        return True
    visible = [f for f in form.find_all(["input", "textarea", "select"])
               if (f.get("type") or "").lower() not in ("hidden", "submit", "button", "image", "reset")]
    names = {(f.get("name") or "").lower() for f in visible}
    if len(visible) == 1 and (names & {"s", "q", "search", "busca", "query", "term"}
                              or (visible[0].get("type") or "").lower() == "search"):
        return True
    if not visible:
        return True
    return False


def _form_thank_you(form, action_abs: str):
    """True = redireciona para obrigado; False = fica na mesma página; None = não dá para afirmar."""
    if re.search(TY_WORDS, action_abs or "", re.I):
        return True
    for inp in form.find_all("input"):
        name = (inp.get("name") or inp.get("id") or "")
        if re.search(REDIRECT_KEYS, name, re.I) and (inp.get("value") or "").strip():
            return True
    for el in [form] + form.find_all(True):
        for attr, val in el.attrs.items():
            val = " ".join(val) if isinstance(val, list) else str(val)
            if attr.startswith("data-") and re.search(REDIRECT_KEYS, attr + " " + val, re.I) and re.search(r"(https?:|/)", val):
                return True
    return False


def detect_forms(html: str, base_url: str) -> dict:
    """
    Encontra formulários de captura de qualquer origem (HTML nativo, construtores WordPress,
    RD Station, HubSpot, Typeform, iframes etc.) e indica se cada um leva a uma página de obrigado.
    has_thank_you_page: True (sim), False (não) ou None (não foi possível confirmar pelo código).
    """
    soup = BeautifulSoup(html, "html.parser")
    forms = []
    page_scripts = " ".join(s.get_text(" ") for s in soup.find_all("script"))

    for form in soup.find_all("form"):
        if _is_non_lead_form(form):
            continue
        raw_action = (form.get("action") or "").strip()
        action_abs = urljoin(base_url, raw_action) if raw_action and not raw_action.startswith("#") else "(mesma página)"
        fields = [f.get("name") or f.get("id") or "campo" for f in form.find_all(["input", "textarea", "select"])
                  if (f.get("type") or "").lower() not in ("hidden", "submit", "button", "image", "reset")]

        builder = next((name for name, test in AJAX_BUILDERS if test(form)), None)
        low = action_abs.lower()
        if "wa.me" in low or "whatsapp" in low:
            destino = "WhatsApp"
        elif "rdstation" in low or "rd.services" in low:
            destino = "RD Station"
        elif builder:
            destino = f"envio por AJAX ({builder})"
        elif action_abs == "(mesma página)" or urlparse(action_abs).path in ("", urlparse(base_url).path):
            destino = "mesma página"
        elif urlparse(action_abs).netloc == urlparse(base_url).netloc:
            destino = "endpoint do próprio site"
        else:
            destino = "endpoint externo"

        ty = _form_thank_you(form, action_abs)
        if not ty and builder == "Contact Form 7" and re.search(r"wpcf7mailsent[\s\S]{0,400}location", page_scripts):
            ty = True
        if not ty and (builder or destino in ("endpoint do próprio site", "endpoint externo")):
            # Construtores (Elementor, Gravity, CF7...) guardam o redirecionamento no servidor, e envios para
            # outra URL podem redirecionar na resposta: o HTML não prova a ausência. Só o envio de teste confirma.
            ty = None

        forms.append({
            "id": len(forms) + 1,
            "tipo": f"Formulário {builder}" if builder else "Formulário HTML",
            "fields": fields,
            "action": action_abs,
            "destino": destino,
            "num_campos": len(fields),
            "has_thank_you_page": ty,
        })

    # Formulários embutidos por script ou iframe (não aparecem como <form> no HTML estático)
    iframe_srcs = " ".join(i.get("src", "") or i.get("data-src", "") for i in soup.find_all("iframe"))
    for name, pattern, redirect_pattern in SCRIPT_FORM_PROVIDERS:
        if any(f["tipo"].endswith(name) for f in forms):
            continue
        if not re.search(pattern, html + " " + iframe_srcs, re.I):
            continue
        ids = ""
        if name == "RD Station":
            rd_ids = sorted(set(re.findall(r'data-rd-form-id=["\']([\w-]+)["\']', html, re.I)))
            ids = f" (ID: {', '.join(rd_ids)})" if rd_ids else ""
        ty = None
        if redirect_pattern and re.search(redirect_pattern + r"[\s\S]{0,200}" + TY_WORDS, html, re.I):
            ty = True
        forms.append({
            "id": len(forms) + 1,
            "tipo": f"Embed {name}",
            "fields": [f"Formulário carregado por script{ids}"],
            "action": f"Plataforma {name}",
            "destino": name,
            "num_campos": None,
            "has_thank_you_page": ty,
        })

    return {"forms": forms}


def detect_usability_issues(html: str, base_url: str) -> list:
    """Lista de tuplas (gravidade, mensagem). Gravidade: 'critico', 'aviso' ou 'sugestao'."""
    soup = BeautifulSoup(html, "html.parser")
    issues = []

    # Viewport e demais pontos de celular ficam em detect_mobile_issues.
    if not soup.find("title") or not soup.find("title").get_text(strip=True):
        issues.append(("critico", "Página sem tag <title>."))
    if not urlparse(base_url).scheme == "https":
        issues.append(("critico", "Página sem HTTPS."))
    meta_desc = soup.find("meta", attrs={"name": "description"})
    if not meta_desc or not meta_desc.get("content", "").strip():
        issues.append(("aviso", "Página sem meta description."))
    h1s = [h for h in soup.find_all("h1") if h.get_text(strip=True)]
    if not h1s:
        issues.append(("aviso", "Página sem H1."))
    elif len(h1s) > 1:
        issues.append(("sugestao", f"Página com {len(h1s)} H1 (o ideal é um só)."))
    imgs_no_alt = [i for i in soup.find_all("img") if not (i.get("alt") or "").strip()]
    if imgs_no_alt:
        issues.append(("sugestao", f"{len(imgs_no_alt)} imagem(ns) sem atributo alt."))
    if not soup.find("link", rel=lambda v: v and "icon" in " ".join(v if isinstance(v, list) else [v]).lower()):
        issues.append(("sugestao", "Página sem favicon declarado."))

    return issues


def detect_mobile_issues(html: str, pagespeed_mobile: dict = None, forms: list = None) -> list:
    """
    Usabilidade na versão mobile. Junta duas fontes:
      - a renderização do Lighthouse num celular emulado (PageSpeed mobile): zoom, largura,
        alvos de toque, contraste, rótulos;
      - leitura do HTML: teclado certo nos campos, clique para ligar/WhatsApp, larguras fixas.
    Lista de tuplas (gravidade, mensagem). Gravidade: 'critico', 'aviso' ou 'sugestao'.
    """
    issues = []
    ps = pagespeed_mobile or {}
    for a in ps.get("ux_audits", []):
        sev = MOBILE_UX_AUDITS.get(a.get("id"), "aviso")
        qtd = f" ({a['count']} elemento(s))" if a.get("count") else ""
        issues.append((sev, f"{a.get('title')}{qtd}."))

    if not html:
        return issues
    soup = BeautifulSoup(html, "html.parser")
    seen = {a.get("id") for a in ps.get("ux_audits", [])}

    vp = soup.find("meta", attrs={"name": "viewport"})
    vp_content = (vp.get("content") or "").lower().replace(" ", "") if vp else ""
    if not vp and "viewport" not in seen:
        issues.append(("critico", "Sem meta viewport: no celular a página abre como no computador, miniaturizada."))
    elif vp and ("user-scalable=no" in vp_content or "user-scalable=0" in vp_content
                 or re.search(r"maximum-scale=(1(\.0)?|0\.\d+)(,|$)", vp_content)) and "meta-viewport" not in seen:
        issues.append(("aviso", "O viewport bloqueia o zoom (user-scalable=no ou maximum-scale=1): quem precisa ampliar o texto não consegue."))
    elif vp and "width=device-width" not in vp_content and "viewport" not in seen:
        issues.append(("critico", "Meta viewport sem width=device-width: o layout não se ajusta à largura do celular."))

    # Larguras fixas grandes em estilos inline ou atributos (causam rolagem lateral)
    wide = 0
    for el in soup.find_all(style=True):
        m = re.search(r"(?<![-\w])(?:min-)?width\s*:\s*(\d{3,4})px", el.get("style", ""), re.I)
        if m and int(m.group(1)) > 480:
            wide += 1
    for el in soup.find_all(["table", "img", "iframe"], width=True):
        try:
            if int(str(el.get("width")).replace("px", "")) > 480 and el.name != "img":
                wide += 1
        except ValueError:
            pass
    if wide:
        issues.append(("aviso", f"{wide} elemento(s) com largura fixa acima de 480px: podem gerar rolagem horizontal no celular."))

    # Teclado adequado nos campos (e-mail e telefone)
    bad_kb = []
    for inp in soup.find_all("input"):
        t = (inp.get("type") or "text").lower()
        ident = " ".join(str(inp.get(k) or "") for k in ("name", "id", "placeholder", "autocomplete")).lower()
        if t == "text" and re.search(r"(e-?mail)", ident):
            bad_kb.append("e-mail")
        elif t == "text" and re.search(r"(telefone|phone|celular|whats|fone|\btel\b)", ident) and not inp.get("inputmode"):
            bad_kb.append("telefone")
    if bad_kb:
        issues.append(("aviso", f"{len(bad_kb)} campo(s) de {', '.join(sorted(set(bad_kb)))} com type=\"text\": "
                                "o celular abre o teclado comum em vez do teclado de e-mail ou numérico."))

    # Contato com um toque
    has_tel = bool(soup.find("a", href=re.compile(r"^tel:", re.I)))
    has_wa = bool(soup.find("a", href=re.compile(r"(wa\.me|api\.whatsapp\.com|whatsapp:)", re.I)))
    phone_text = re.search(r"\(?\b\d{2}\)?\s?9?\d{4}[-\s]?\d{4}\b", soup.get_text(" "))
    if phone_text and not has_tel and not has_wa:
        issues.append(("aviso", "Há telefone escrito na página, mas sem link tel: ou WhatsApp: no celular o usuário precisa copiar o número."))
    elif not has_tel and not has_wa:
        issues.append(("sugestao", "Sem botão de WhatsApp ou clique para ligar: no celular é o canal de contato mais rápido."))

    # Formulários longos pesam mais no celular
    long_forms = [f for f in (forms or []) if (f.get("num_campos") or 0) > 5]
    if long_forms:
        issues.append(("sugestao", f"{len(long_forms)} formulário(s) com mais de 5 campos: no celular, cada campo a mais aumenta o abandono."))

    # Autocomplete ajuda a preencher com um toque
    lead_inputs = [i for i in soup.find_all("input") if (i.get("type") or "text").lower() in ("text", "email", "tel")]
    if lead_inputs and not any(i.get("autocomplete") for i in lead_inputs):
        issues.append(("sugestao", "Campos sem atributo autocomplete: o celular não sugere nome, e-mail e telefone salvos."))

    # Pop-up/intersticial ocupando a tela
    if re.search(r"(elementor-popup|pum-overlay|popup-overlay|modal-overlay|exit-intent|optinmonster|om-holder)", html, re.I):
        issues.append(("sugestao", "Página carrega pop-up ou intersticial: confira se ele não cobre o conteúdo ao abrir no celular (o Google penaliza)."))

    return issues
