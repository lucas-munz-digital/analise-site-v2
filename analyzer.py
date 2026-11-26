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


METRIC_AUDITS = {"first-contentful-paint", "largest-contentful-paint", "total-blocking-time",
                 "cumulative-layout-shift", "speed-index", "interactive", "max-potential-fid"}


def get_pagespeed(url: str, strategy: str = "mobile", api_key: str = None) -> dict:
    api_key = api_key or os.environ.get("PAGESPEED_API_KEY") or None
    categories = ["performance"] if strategy == "mobile" else ["performance", "seo"]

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


def detect_forms(html: str, base_url: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    forms = []
    form_id_counter = 1

    for form in soup.find_all("form"):
        action = form.get("action", "") or "(mesma página)"
        action_abs = urljoin(base_url, action) if action != "(mesma página)" else action
        fields = [f.get("name") or f.get("id") or "campo" for f in form.find_all(["input", "textarea", "select"]) if f.get("type") not in ("hidden", "submit", "button")]

        destino = "desconhecido"
        low = action_abs.lower()
        has_thank_you_page = any(w in low for w in ["obrigad", "thank", "sucesso", "agradec"])

        if "wa.me" in low or "whatsapp" in low:
            destino = "WhatsApp"
        elif "rdstation" in low or "rd.services" in low:
            destino = "RD Station CRM"
        elif action_abs == "(mesma página)":
            destino = "mesma página"
        else:
            destino = "endpoint externo"

        forms.append({
            "id": form_id_counter,
            "tipo": "Formulário HTML Nativo",
            "fields": fields,
            "action": action_abs,
            "destino": destino,
            "num_campos": len(fields),
            "has_thank_you_page": has_thank_you_page
        })
        form_id_counter += 1

    html_low = html.lower()
    has_rd_script = bool(re.search(r'(d335luupugsy2\.cloudfront\.net|rdstation|RDStationForms|rd-form)', html, re.I))
    has_rd_attributes = bool(soup.find_all(attrs={"data-rd-form-id": True})) or ("rd-form" in html_low) or ("rdstation" in html_low)

    if has_rd_script or has_rd_attributes:
        rd_ids = re.findall(r'data-rd-form-id=["\']([a-f0-9-]+)["\']', html, re.I)
        rd_ids_str = f" (ID: {', '.join(set(rd_ids))})" if rd_ids else ""

        forms.append({
            "id": form_id_counter,
            "tipo": "RD Station Marketing / Popup Embed",
            "fields": [f"Script de Captura Integrado{rd_ids_str}"],
            "action": "Endpoint Seguro RD Station",
            "destino": "RD Station CRM",
            "num_campos": 1,
            "has_thank_you_page": bool(re.search(r'(redirect_to|url_retorno|obrigad|thank)', html, re.I))
        })

    return {"forms": forms}


def detect_usability_issues(html: str, base_url: str) -> list:
    """Lista de tuplas (gravidade, mensagem). Gravidade: 'critico' ou 'aviso'."""
    soup = BeautifulSoup(html, "html.parser")
    issues = []

    if not soup.find("meta", attrs={"name": "viewport"}):
        issues.append(("critico", "Página sem meta tag viewport."))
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
        issues.append(("aviso", f"Página com {len(h1s)} H1 (o ideal é um só)."))
    imgs_no_alt = [i for i in soup.find_all("img") if not (i.get("alt") or "").strip()]
    if imgs_no_alt:
        issues.append(("aviso", f"{len(imgs_no_alt)} imagem(ns) sem atributo alt."))
    if not soup.find("link", rel=lambda v: v and "icon" in " ".join(v if isinstance(v, list) else [v]).lower()):
        issues.append(("aviso", "Página sem favicon declarado."))

    return issues
