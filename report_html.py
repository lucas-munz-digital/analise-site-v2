"""
Gera os relatórios em HTML no padrão visual da Mestre (design-system.agenciamestre.com).

- build_client_report: visão do cliente, deck 16:9 (1600x900 de referência), exporta PDF pelo navegador.
- build_dev_report: visão do time técnico, documento A4 com passo a passo de implementação.

Os dois recebem:
  audit  = dados coletados (PageSpeed, tags, formulários, etc.)
  review = conteúdo revisado pelo analista (pareceres, status, notas, apontamentos, recomendações)
"""
import re
from datetime import datetime

from brand import (REPORT_CSS, GOOGLE_FONTS_URL, STATUS_ORDER, esc, logo_data_uri, normalize_status,
                   status_badge, toolbar_html)
from recommendations import visual_items

PILARES = [
    ("desempenho", "Performance"),
    ("tags", "Tracking"),
    ("conversao", "Conversão"),
    ("mobile", "Mobile"),
]

# Categorias que o analista pode remover da análise, e as áreas de recomendação ligadas a cada uma.
SECOES = {
    "desempenho": ("Performance", ["Performance"]),
    "tags": ("Tracking", ["Tracking"]),
    "conversao": ("Conversão", ["Conversão"]),
    "mobile": ("Mobile", ["Mobile"]),
    "usabilidade": ("Usabilidade e links", ["Usabilidade", "Links"]),
    "visuais": ("Oportunidades visuais", ["Visual / CRO"]),
    "ecommerce": ("E-commerce", ["E-commerce"]),
}


def filter_recs(recs: list, excluidas) -> list:
    """Remove recomendações das áreas cujas categorias o analista tirou da análise."""
    areas = {a for k in (excluidas or []) for a in SECOES.get(k, ("", []))[1]}
    return [r for r in recs if r.get("area") not in areas]


def _number(html: str) -> str:
    """Numera seções e páginas na ordem em que aparecem (a numeração se ajusta quando uma categoria sai)."""
    for tag in ("@@SEC@@", "@@PAGE@@"):
        count = iter(range(1, 1000))
        html = re.sub(re.escape(tag), lambda _m: f"{next(count):02d}", html)
    return html


def _prints_html(prints) -> str:
    imgs = [_safe_img(p) for p in (prints or [])]
    imgs = [i for i in imgs if i]
    if not imgs:
        return ""
    return '<div class="prints mt1">' + "".join(f'<a href="{i}" target="_blank"><img src="{i}" alt="Print do analista"></a>' for i in imgs) + "</div>"


SEV_LABEL = {"critico": "Atenção imediata", "aviso": "Médio prazo", "sugestao": "Sugestão"}
SEV_STATUS = {"critico": "vermelho", "aviso": "amarelo", "sugestao": "sugestao"}

EXTRA_CSS = """
.phone { width: 260px; border: 10px solid var(--ink); border-radius: 0; background: var(--ink); }
.phone img { display: block; width: 100%; height: auto; }
.shot-desk { border: 1px solid var(--ink); }
.shot-desk img { display: block; width: 100%; height: auto; }
.mob-grid { grid-template-columns: 280px 1fr; }
.prints { display: flex; flex-wrap: wrap; gap: 10px; }
.prints img { display: block; max-height: 300px; max-width: 100%; width: auto; border: 1px solid var(--ink); }
.inkbox .prints img { border-color: #3a3a3a; }
.item .prints img { max-height: 380px; }
.vis-list { display: grid; grid-template-columns: 1fr 1fr; gap: 14px 24px; }
.vis-list .box + .box { margin-top: 0; }
@media (max-width: 820px) { .vis-list, .mob-grid { grid-template-columns: 1fr; } .phone { width: 200px; } }
"""


def _safe_img(uri: str) -> str:
    """Só aceita data URI de imagem (vem do PageSpeed)."""
    uri = uri or ""
    return uri if uri.startswith("data:image/") and '"' not in uri else ""


def _ty_cell(v) -> str:
    if v is True:
        return "Sim"
    if v is False:
        return "<span class=miss>Não</span>"
    return "A confirmar"


def _head(title: str, extra_css: str = "") -> str:
    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="{GOOGLE_FONTS_URL}" rel="stylesheet">
<link rel="icon" href="{logo_data_uri('preto', 'insignia')}">
<style>{REPORT_CSS}{EXTRA_CSS}{extra_css}</style>
</head>
<body>
{toolbar_html()}
"""


def _top(dark: bool, kicker: str) -> str:
    logo = logo_data_uri("branco" if dark else "preto")
    img = f'<img class="logo" src="{logo}" alt="Mestre">' if logo else "<b>Mestre</b>"
    return f'<div class="slide-top"><div class="kicker">{esc(kicker)}</div>{img}</div>'


def _foot(cliente: str, n: int, dark: bool = False) -> str:
    return f'<div class="slide-foot"><span>Mestre · Análise do site para mídia · {esc(cliente)}</span><span>@@PAGE@@</span></div>'


def _nota_analista(texto: str, analista: str, prints=None) -> str:
    pr = _prints_html(prints)
    if not (texto or "").strip() and not pr:
        return ""
    quem = f" · {esc(analista)}" if analista else ""
    txt = f"<p>{esc(texto)}</p>" if (texto or "").strip() else ""
    return f'<div class="inkbox mt2"><div class="lbl">Nota do analista{quem}</div>{txt}{pr}</div>'


def _score_str(v):
    return "-" if v is None else str(v)


# ---------------------------------------------------------------------------
# VISÃO CLIENTE
# ---------------------------------------------------------------------------
def build_client_report(audit: dict, review: dict) -> str:
    cliente = audit.get("cliente", "")
    url = audit.get("url", "")
    ps_m = audit.get("pagespeed_mobile") or {}
    ps_d = audit.get("pagespeed_desktop") or {}
    tags = audit.get("tags") or {}
    forms = (audit.get("forms_data") or {}).get("forms", [])
    usab = audit.get("usability_issues") or []
    broken = audit.get("broken_links") or []
    analista = review.get("analista", "")
    pil = review.get("pilares", {})
    data_str = audit.get("data") or datetime.now().strftime("%d/%m/%Y")

    slides = []
    n = 0
    excl = set(review.get("secoes_excluidas") or [])

    def _add(key, html):
        if key not in excl:
            slides.append(html)

    # 1. CAPA
    n += 1
    analista_html = f"<br/><b>Analista:</b> {esc(analista)}" if analista else ""
    slides.append(f"""
<section class="slide dark">
  <div class="diag" style="left:66%"></div><div class="diag" style="left:78%;opacity:.55"></div>
  {_top(True, "Mestre · Auditoria técnica")}
  <div class="slide-body">
    <h1 class="t-big">Análise do site<br/>para mídia.</h1>
    <p class="t-body mt2" style="font-size:18px"><b>Projeto:</b> {esc(cliente)}<br/><b>URL:</b> {esc(url)}{analista_html}<br/><b>Data:</b> {esc(data_str)}</p>
  </div>
  {_foot(cliente, n, True)}
</section>""")

    # 2. PARECER EXECUTIVO
    n += 1
    cards = ""
    pil_on = [(k, lbl) for k, lbl in PILARES if k not in excl]
    for key, label in pil_on:
        st = normalize_status(pil.get(key, {}).get("status"), "amarelo")
        cards += f'<div class="card"><div class="card-title">{label}</div>{status_badge(st)}</div>'
    resumo = review.get("resumo_executivo") or "Parecer executivo não preenchido."
    slides.append(f"""
<section class="slide">
  {_top(False, "@@SEC@@ · Parecer executivo")}
  <div class="slide-body">
    <h2 class="t-lg">Diagnóstico geral e <span class="bk">prontidão para mídia.</span></h2>
    <div class="box mt2"><p class="t-md" style="margin:0;color:var(--text)">{esc(resumo)}</p></div>
    <div class="cols c{max(len(pil_on), 1)} mt3">{cards}</div>
    <p class="t-small mt2"><b>Legenda.</b> Atenção imediata: impacta veiculação, rastreamento ou custo dos anúncios. Médio prazo: oportunidade de otimização sem bloqueio. Sugestão: melhoria opcional, sem impacto direto nos anúncios. Ok: sem ação necessária.</p>
  </div>
  {_foot(cliente, n)}
</section>""")

    # 3. PERFORMANCE
    n += 1
    p = pil.get("desempenho", {})
    st = normalize_status(p.get("status"), "vermelho")
    vm, vd = ps_m.get("vitals", {}), ps_d.get("vitals", {})
    vit_rows = "".join(
        f'<tr><td class="b">{lbl}</td><td>{esc(vm.get(k, "-"))}</td><td>{esc(vd.get(k, "-"))}</td></tr>'
        for k, lbl in [("fcp", "FCP · primeira pintura"), ("lcp", "LCP · maior elemento"),
                       ("tbt", "TBT · bloqueio total"), ("cls", "CLS · estabilidade"), ("speed_index", "Speed Index")])
    opps = ps_m.get("opportunities", [])[:5]
    opp_html = "".join(f'<span class="chip">{esc(o.get("title"))}</span>' for o in opps) or '<span class="t-small">Sem oportunidades relevantes apontadas.</span>'
    erro_ps = ""
    if ps_m.get("error") or ps_d.get("error"):
        erro_ps = f'<p class="t-small mt1"><b>Aviso:</b> o PageSpeed não respondeu para uma das versões ({esc(ps_m.get("error") or ps_d.get("error"))}). Conferir manualmente em pagespeed.web.dev.</p>'
    _add("desempenho", f"""
<section class="slide">
  {_top(False, "@@SEC@@ · Performance e Core Web Vitals")}
  <div class="slide-body">
    <h2 class="t-lg">Velocidade do site e <span class="bk">impacto no custo por clique.</span></h2>
    <div class="cols mt2" style="grid-template-columns: .9fr 1.6fr; align-items:start">
      <div>
        <div class="cols c2" style="gap:24px">
          <div class="card"><div class="num">{_score_str(ps_m.get("scores", {}).get("performance"))}</div><div class="num-lbl">Nota mobile</div></div>
          <div class="card"><div class="num">{_score_str(ps_d.get("scores", {}).get("performance"))}</div><div class="num-lbl">Nota desktop</div></div>
        </div>
        <table class="mt mt2"><thead><tr><th>Métrica</th><th>Mobile</th><th>Desktop</th></tr></thead><tbody>{vit_rows}</tbody></table>
      </div>
      <div>
        <div class="box box-{st}">
          <div class="card-title">Impacto na mídia paga {status_badge(st)}</div>
          <p class="t-body" style="color:var(--text)">{esc(p.get("texto") or "Consulte os números ao lado.")}</p>
        </div>
        <div class="kicker mt2" style="margin-bottom:10px">Principais gargalos no mobile</div>
        <div>{opp_html}</div>
        {erro_ps}
        {_nota_analista(p.get("nota"), analista, p.get("prints"))}
      </div>
    </div>
  </div>
  {_foot(cliente, n)}
</section>""")

    # 4. TRACKING
    n += 1
    p = pil.get("tags", {})
    st = normalize_status(p.get("status"), "amarelo")

    def _ids(k):
        v = tags.get(k, [])
        return esc(", ".join(v)) if v else '<span class="miss">Não encontrado</span>'
    tag_issues = "".join(f'<p class="t-small mt1"><b>Alerta:</b> {esc(i)}</p>' for i in tags.get("issues", []))
    _add("tags", f"""
<section class="slide">
  {_top(False, "@@SEC@@ · Mensuração e tracking")}
  <div class="slide-body">
    <h2 class="t-lg">Ecossistema de <span class="bk">rastreamento.</span></h2>
    <div class="cols c2 mt2" style="align-items:start">
      <div>
        <table class="mt"><thead><tr><th>Ferramenta</th><th>IDs detectados</th></tr></thead><tbody>
          <tr><td class="b">Google Tag Manager</td><td>{_ids("gtm_containers")}</td></tr>
          <tr><td class="b">Google Analytics 4</td><td>{_ids("ga4_properties")}</td></tr>
          <tr><td class="b">Google Ads</td><td>{_ids("google_ads_ids")}</td></tr>
          <tr><td class="b">Pixel da Meta</td><td>{_ids("meta_pixel_ids")}</td></tr>
        </tbody></table>
        {tag_issues}
        <p class="t-small mt2">Leitura do HTML e do contêiner GTM publicado. Tags carregadas por outros gerenciadores pedem conferência com o Tag Assistant.</p>
      </div>
      <div>
        <div class="box box-{st}">
          <div class="card-title">Diagnóstico de tracking {status_badge(st)}</div>
          <p class="t-body" style="color:var(--text)">{esc(p.get("texto") or "Consulte a tabela ao lado.")}</p>
        </div>
        {_nota_analista(p.get("nota"), analista, p.get("prints"))}
      </div>
    </div>
  </div>
  {_foot(cliente, n)}
</section>""")

    # 5. CONVERSÃO
    n += 1
    p = pil.get("conversao", {})
    st = normalize_status(p.get("status"), "vermelho")
    if forms:
        rows = "".join(
            f'<tr><td class="b">#{f["id"]}</td><td>{esc(f.get("tipo"))}</td><td>{esc(f.get("destino"))}</td>'
            f'<td>{esc(f.get("num_campos") if f.get("num_campos") is not None else "-")}</td><td>{_ty_cell(f.get("has_thank_you_page"))}</td></tr>'
            for f in forms[:6])
        forms_html = f'<table class="mt"><thead><tr><th>Form</th><th>Tipo</th><th>Destino</th><th>Campos</th><th>Pág. de obrigado</th></tr></thead><tbody>{rows}</tbody></table>'
    else:
        forms_html = ('<div class="box box-sugestao"><div class="card-title">Nenhum formulário no código ' + status_badge("sugestao")
                      + '</div><p class="t-body">Nenhum formulário apareceu no HTML da página. A conversão pode acontecer por WhatsApp ou telefone, '
                      'ou o formulário é carregado por JavaScript: o analista confere navegando.</p></div>')
    ctx = audit.get("page_context") or {}
    extra = []
    if ctx.get("whatsapp_links"):
        extra.append(f'{ctx["whatsapp_links"]} link(s) de WhatsApp')
    if ctx.get("tel_links"):
        extra.append(f'{ctx["tel_links"]} link(s) de telefone')
    if ctx.get("ctas_encontrados"):
        extra.append("CTAs: " + ", ".join(ctx["ctas_encontrados"]))
    extra_html = f'<p class="t-small mt2"><b>Outros pontos de contato:</b> {esc(" · ".join(extra))}</p>' if extra else ""
    _add("conversao", f"""
<section class="slide">
  {_top(False, "@@SEC@@ · Conversão e CRO")}
  <div class="slide-body">
    <h2 class="t-lg">Captura de leads e <span class="bk">páginas de obrigado.</span></h2>
    <p class="t-small mt1">Qualquer formulário serve (HTML, WordPress, RD Station, HubSpot e outros). O ponto de atenção é o envio levar a uma página de obrigado, que garante a contagem da conversão.</p>
    <div class="cols c2 mt2" style="align-items:start">
      <div>{forms_html}{extra_html}</div>
      <div>
        <div class="box box-{st}">
          <div class="card-title">Parecer de conversão e UX {status_badge(st)}</div>
          <p class="t-body" style="color:var(--text)">{esc(p.get("texto") or "Consulte os formulários ao lado.")}</p>
        </div>
        {_nota_analista(p.get("nota"), analista, p.get("prints"))}
      </div>
    </div>
  </div>
  {_foot(cliente, n)}
</section>""")

    # 6. MOBILE
    n += 1
    p = pil.get("mobile", {})
    st = normalize_status(p.get("status"), "amarelo")
    mob = audit.get("mobile_issues") or []
    shot = _safe_img(ps_m.get("screenshot"))
    shot_html = (f'<div class="phone"><img src="{shot}" alt="Primeira tela no celular"></div>'
                 '<p class="t-small mt1">Primeira tela renderizada no celular (Lighthouse, Moto G emulado).</p>') if shot else \
        '<p class="t-small">Print do celular indisponível nesta execução do PageSpeed.</p>'
    mob_rows = "".join(f'<tr><td style="width:30%">{status_badge(SEV_STATUS.get(sev, "amarelo"))}</td><td>{esc(msg)}</td></tr>'
                       for sev, msg in sorted(mob, key=lambda x: STATUS_ORDER.get(SEV_STATUS.get(x[0]), 9))[:8])
    mob_table = (f'<table class="mt mt2"><thead><tr><th>Prioridade</th><th>Achado no celular</th></tr></thead><tbody>{mob_rows}</tbody></table>'
                 if mob_rows else '<p class="t-body mt2">Nenhum problema de usabilidade mobile detectado automaticamente.</p>')
    _add("mobile", f"""
<section class="slide">
  {_top(False, "@@SEC@@ · Experiência mobile")}
  <div class="slide-body">
    <h2 class="t-lg">O site <span class="bk">no celular.</span> <span class="muted">Onde está a maior parte do tráfego pago.</span></h2>
    <div class="cols mob-grid mt2" style="align-items:start">
      <div>{shot_html}</div>
      <div>
        <div class="box box-{st}">
          <div class="card-title">Usabilidade mobile {status_badge(st)}</div>
          <p class="t-body" style="color:var(--text)">{esc(p.get("texto") or "Consulte os achados abaixo.")}</p>
        </div>
        {mob_table}
        {_nota_analista(p.get("nota"), analista, p.get("prints"))}
      </div>
    </div>
  </div>
  {_foot(cliente, n)}
</section>""")

    # 7. USABILIDADE E LINKS (só se houver achados)
    if usab or broken:
        n += 1
        rows = "".join(
            f'<tr><td>{SEV_LABEL.get(sev, "Médio prazo")}</td><td>{esc(msg)}</td></tr>' for sev, msg in usab)
        rows += "".join(f'<tr><td>Link quebrado ({esc(b.get("status"))})</td><td>{esc(b.get("url"))}</td></tr>' for b in broken)
        _add("usabilidade", f"""
<section class="slide">
  {_top(False, "@@SEC@@ · Usabilidade e links")}
  <div class="slide-body">
    <h2 class="t-lg">Pontos técnicos <span class="bk">da página de destino.</span></h2>
    <table class="mt mt2"><thead><tr><th style="width:28%">Tipo</th><th>Achado</th></tr></thead><tbody>{rows}</tbody></table>
  </div>
  {_foot(cliente, n)}
</section>""")

    # 8. OPORTUNIDADES VISUAIS (análise geral, por último; sem semáforo)
    vis = [] if "visuais" in excl else [v for v in review.get("visuais", []) if (v.get("titulo") or "").strip()]
    if vis:
        n += 1
        vboxes = "".join(
            f'<div class="box box-sugestao"><div class="card-title">{esc(v.get("titulo"))} {status_badge("sugestao")}</div>'
            f'{("<div class=kicker style=margin-bottom:6px>" + esc(v.get("area")) + "</div>") if v.get("area") else ""}'
            f'<p class="t-body" style="color:var(--text)">{esc(v.get("descricao"))}</p></div>'
            for v in vis[:8])
        desk = _safe_img(ps_d.get("screenshot"))
        desk_html = (f'<div class="shot-desk mt2" style="max-width:420px"><img src="{desk}" alt="Primeira tela no desktop"></div>'
                     if desk and len(vis) <= 4 else "")
        _add("visuais", f"""
<section class="slide">
  {_top(False, "Recomendações · Clareza para converter")}
  <div class="slide-body">
    <h2 class="t-lg">Oportunidades visuais <span class="bk">para a conversão ficar óbvia.</span></h2>
    <p class="t-small mt1">Olhar geral sobre a página, feito por último. São sugestões de melhoria, fora da classificação de urgência.</p>
    <div class="vis-list mt2">{vboxes}</div>
    {desk_html}
  </div>
  {_foot(cliente, n)}
</section>""")

    # 9. APONTAMENTOS DO ANALISTA
    apont = [a for a in review.get("apontamentos", []) if (a.get("titulo") or a.get("descricao") or a.get("prints"))]
    if apont:
        n += 1
        boxes = "".join(
            f'<div class="box box-{normalize_status(a.get("status"))}"><div class="card-title">{esc(a.get("titulo") or "Apontamento")} '
            f'{status_badge(normalize_status(a.get("status")))}</div><p class="t-body" style="color:var(--text)">{esc(a.get("descricao"))}</p>'
            f'{_prints_html(a.get("prints"))}</div>'
            for a in apont)
        quem = f" por {esc(analista)}" if analista else ""
        slides.append(f"""
<section class="slide">
  {_top(False, "Análise do especialista · Apontamentos")}
  <div class="slide-body">
    <h2 class="t-lg">O que a navegação <span class="bk">mostrou além da ferramenta.</span></h2>
    <p class="t-small mt1">Pontos levantados na revisão manual{quem}.</p>
    <div class="mt2">{boxes}</div>
  </div>
  {_foot(cliente, n)}
</section>""")

    # 8. E-COMMERCE
    if audit.get("is_ecommerce"):
        n += 1
        checks = ["view_item ao abrir produto", "add_to_cart com valor e itens", "begin_checkout no início do checkout",
                  "add_payment_info na escolha de pagamento", "purchase com transaction_id único e valor",
                  "Pixel da Meta: ViewContent, AddToCart, InitiateCheckout, Purchase", "Feed do Merchant Center sem reprovações"]
        rows = "".join(f'<tr><td>{esc(c)}</td><td style="width:22%">[ ] Ok &nbsp; [ ] Falha</td></tr>' for c in checks)
        _add("ecommerce", f"""
<section class="slide">
  {_top(False, "E-commerce · Checklist de validação")}
  <div class="slide-body">
    <h2 class="t-lg">Funil de compra <span class="bk">rastreado de ponta a ponta.</span></h2>
    <p class="t-small mt1">Validação manual no carrinho e checkout com o Tag Assistant e o Gerenciador de Eventos da Meta.</p>
    <table class="mt mt2"><thead><tr><th>Evento ou ponto</th><th>Status</th></tr></thead><tbody>{rows}</tbody></table>
  </div>
  {_foot(cliente, n)}
</section>""")

    # 9. PRÓXIMOS PASSOS
    n += 1
    recs = filter_recs([r for r in review.get("recomendacoes", []) if r.get("incluir")], excl)
    urg = [r for r in recs if normalize_status(r.get("status")) == "vermelho"]
    med = [r for r in recs if normalize_status(r.get("status")) == "amarelo"]
    sug = [r for r in recs if normalize_status(r.get("status")) == "sugestao"]
    top = "".join(f'<span class="chip">{esc(r.get("titulo"))}</span>' for r in urg[:6])
    top_html = f'<div class="kicker mt3" style="margin-bottom:10px">Prioridades imediatas</div><div>{top}</div>' if top else ""
    nota_final = review.get("nota_final", "")
    nota_html = f'<div class="inkbox mt2" style="border:1px solid #2e2e2e"><div class="lbl">Considerações finais{(" · " + esc(analista)) if analista else ""}</div><p>{esc(nota_final)}</p></div>' if nota_final.strip() else ""
    slides.append(f"""
<section class="slide dark">
  <div class="diag" style="left:72%"></div>
  {_top(True, "Próximos passos")}
  <div class="slide-body">
    <h2 class="t-lg">Plano de ação <span class="bk">para escalar a mídia.</span></h2>
    <div class="cols c4 mt3" style="gap:24px">
      <div><div class="num">{len(urg)}</div><div class="num-lbl">Ações imediatas</div></div>
      <div><div class="num">{len(med)}</div><div class="num-lbl">Ações de médio prazo</div></div>
      <div><div class="num">{len(sug) + len(vis)}</div><div class="num-lbl">Sugestões</div></div>
      <div><div class="num">{len(recs)}</div><div class="num-lbl">Itens no plano técnico</div></div>
    </div>
    {top_html}
    {nota_html}
  </div>
  {_foot(cliente, n, True)}
</section>""")

    return _number(_head(f"Análise do site para mídia · {cliente}") + "\n".join(slides) + "\n</body>\n</html>")


# ---------------------------------------------------------------------------
# VISÃO DEV
# ---------------------------------------------------------------------------
DEV_CSS = """
@page { size: A4; margin: 14mm 0; }
body { background: var(--paper); padding: 0; }
.doc { max-width: 1040px; margin: 0 auto; padding: 0 clamp(1rem, .4rem + 3vw, 3rem) 64px; }
.doc-hero { background: var(--ink); color: var(--paper); position: relative; isolation: isolate; overflow: hidden; }
.doc-hero .doc { padding-top: 40px; padding-bottom: 56px; }
.doc-hero .t-big { font-size: 60px; }
.sec { margin-top: 56px; }
.sec > .kicker { margin-bottom: 10px; }
.item { border-top: 2px solid var(--ink); padding: 18px 0 26px 0; break-inside: avoid; page-break-inside: avoid; }
.item + .item { margin-top: 12px; }
.item-head { display: flex; gap: 16px; justify-content: space-between; align-items: flex-start; }
.item-n { font-weight: 900; font-size: 40px; line-height: 1; color: var(--tone); min-width: 64px; }
.item h3 { font-size: 22px; font-weight: 700; line-height: 1.25; }
.meta { margin-top: 8px; }
.meta .chip { font-size: 12px; padding: .35em .7em; }
.lbl2 { font-weight: 500; font-size: 11.5px; letter-spacing: .26em; text-transform: uppercase; color: var(--grey); margin: 16px 0 4px 0; }
.item p { margin: 0; font-size: 15px; line-height: 1.55; color: var(--text); }
.toolbar { padding: 16px 16px 0 16px; }
@media print {
  .doc-hero { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
  .sec { break-before: auto; }
}
@media (max-width: 820px) { .doc-hero .t-big { font-size: 38px; } .item-n { font-size: 28px; min-width: 40px; } }
"""


def build_dev_report(audit: dict, review: dict) -> str:
    cliente = audit.get("cliente", "")
    url = audit.get("url", "")
    analista = review.get("analista", "")
    data_str = audit.get("data") or datetime.now().strftime("%d/%m/%Y")
    tags = audit.get("tags") or {}
    forms = (audit.get("forms_data") or {}).get("forms", [])
    ps_m = audit.get("pagespeed_mobile") or {}
    ps_d = audit.get("pagespeed_desktop") or {}

    excl = set(review.get("secoes_excluidas") or [])
    recs = [r for r in review.get("recomendacoes", []) if r.get("incluir")]
    # Apontamentos do analista marcados para o Dev viram itens do plano (com os prints)
    for a in review.get("apontamentos", []):
        if a.get("enviar_dev") and (a.get("titulo") or a.get("descricao") or a.get("prints")):
            recs.append({
                "area": "Outros", "status": normalize_status(a.get("status")), "titulo": a.get("titulo") or "Apontamento do analista",
                "problema": a.get("descricao", ""), "como_implementar": "", "codigo": "", "criterio_aceite": "",
                "responsavel": "Dev", "origem": "analista", "prints": a.get("prints") or [],
            })
    # Sugestões visuais marcadas para o Dev
    recs += visual_items([v for v in review.get("visuais", []) if v.get("enviar_dev")])
    recs = filter_recs(recs, excl)
    recs.sort(key=lambda r: STATUS_ORDER.get(normalize_status(r.get("status")), 9))

    n_urg = sum(1 for r in recs if normalize_status(r.get("status")) == "vermelho")
    n_med = sum(1 for r in recs if normalize_status(r.get("status")) == "amarelo")
    n_sug = sum(1 for r in recs if normalize_status(r.get("status")) == "sugestao")

    logo_b = logo_data_uri("branco")
    hero = f"""
<header class="doc-hero dark">
  <div class="diag" style="left:70%"></div><div class="diag" style="left:82%;opacity:.55"></div>
  <div class="doc">
    <div class="slide-top" style="margin-bottom:40px"><div class="kicker">Mestre · Documento para o time técnico</div><img class="logo" src="{logo_b}" alt="Mestre"></div>
    <h1 class="t-big">Plano de implementação técnica.</h1>
    <p class="t-body mt2" style="font-size:17px"><b>Projeto:</b> {esc(cliente)}<br/><b>URL auditada:</b> {esc(url)}<br/>
    <b>Data:</b> {esc(data_str)}{("<br/><b>Analista responsável:</b> " + esc(analista)) if analista else ""}</p>
    <div class="cols c4 mt3" style="gap:24px;max-width:900px">
      <div><div class="num" style="font-size:64px">{n_urg}</div><div class="num-lbl">Atenção imediata</div></div>
      <div><div class="num" style="font-size:64px">{n_med}</div><div class="num-lbl">Médio prazo</div></div>
      <div><div class="num" style="font-size:64px">{n_sug}</div><div class="num-lbl">Sugestões</div></div>
      <div><div class="num" style="font-size:64px">{len(recs)}</div><div class="num-lbl">Itens no total</div></div>
    </div>
  </div>
</header>"""

    resumo = review.get("resumo_dev", "").strip()
    resumo_html = f'<div class="box mt1"><p class="t-md" style="margin:0;color:var(--text)">{esc(resumo)}</p></div>' if resumo else ""
    intro = f"""
<section class="sec">
  <div class="kicker">01 · Contexto</div>
  <h2 class="t-lg">O que precisa ser feito <span class="bk">e em que ordem.</span></h2>
  {resumo_html}
  <p class="t-body mt2">Os itens estão ordenados por prioridade. <b>Atenção imediata</b> impede ou prejudica a veiculação e a mensuração dos anúncios e deve entrar na próxima entrega. <b>Médio prazo</b> melhora resultado sem bloquear a campanha. <b>Sugestão</b> é melhoria opcional, para quando houver espaço na agenda. Cada item traz o critério de aceite usado pela Mestre para validar a entrega.</p>
</section>"""

    index_rows = "".join(
        f'<tr><td class="b">{i:02d}</td><td>{esc(r.get("titulo"))}</td><td>{esc(r.get("area"))}</td>'
        f'<td>{esc(r.get("responsavel"))}</td><td>{status_badge(r.get("status"))}</td></tr>'
        for i, r in enumerate(recs, 1))
    index = f"""
<section class="sec">
  <div class="kicker">02 · Resumo das ações</div>
  <table class="mt"><thead><tr><th>#</th><th>Ação</th><th>Área</th><th>Responsável</th><th>Prioridade</th></tr></thead><tbody>{index_rows or '<tr><td colspan=5>Nenhum item selecionado.</td></tr>'}</tbody></table>
</section>"""

    items_html = ""
    for i, r in enumerate(recs, 1):
        passos = [s.strip() for s in (r.get("como_implementar") or "").split("\n") if s.strip()]
        passos_html = ('<div class="lbl2">Como implementar</div><ol class="steps">' +
                       "".join(f"<li>{esc(s)}</li>" for s in passos) + "</ol>") if passos else ""
        codigo = (r.get("codigo") or "").strip()
        codigo_html = f'<div class="lbl2">Código de referência</div><pre><code>{esc(codigo).replace("<br/>", chr(10))}</code></pre>' if codigo else ""
        crit = (r.get("criterio_aceite") or "").strip()
        crit_html = f'<div class="lbl2">Critério de aceite</div><p>{esc(crit)}</p>' if crit else ""
        origem = '<span class="chip">Apontado pelo analista</span>' if r.get("origem") == "analista" else ""
        items_html += f"""
<article class="item">
  <div class="item-head">
    <div style="display:flex;gap:16px"><div class="item-n">{i:02d}</div>
      <div><h3>{esc(r.get("titulo"))}</h3>
      <div class="meta"><span class="chip">{esc(r.get("area"))}</span><span class="chip">Responsável: {esc(r.get("responsavel") or "Dev")}</span>{origem}</div></div>
    </div>
    {status_badge(r.get("status"))}
  </div>
  <div style="padding-left:80px">
    <div class="lbl2">Problema</div><p>{esc(r.get("problema"))}</p>
    {passos_html}{codigo_html}{crit_html}{(chr(10) + '<div class="lbl2">Prints</div>' + _prints_html(r.get("prints"))) if r.get("prints") else ""}
  </div>
</article>"""
    detail = f"""
<section class="sec">
  <div class="kicker">03 · Detalhamento</div>
  <h2 class="t-lg">Passo a passo <span class="bk">por item.</span></h2>
  <div class="mt2">{items_html}</div>
</section>"""

    def _ids(k):
        v = tags.get(k, [])
        return esc(", ".join(v)) if v else '<span class="miss">Não encontrado</span>'
    form_rows = "".join(
        f'<tr><td class="b">#{f["id"]}</td><td>{esc(f.get("tipo"))}</td><td>{esc(f.get("action"))}</td>'
        f'<td>{esc(", ".join(map(str, f.get("fields", []))))}</td><td>{_ty_cell(f.get("has_thank_you_page"))}</td></tr>'
        for f in forms) or '<tr><td colspan=5>Nenhum formulário no HTML estático.</td></tr>'
    vm, vd = ps_m.get("vitals", {}), ps_d.get("vitals", {})
    ref = f"""
<section class="sec">
  <div class="kicker">04 · Dados de referência</div>
  <h2 class="t-lg">O que a auditoria <span class="bk">encontrou.</span></h2>
  <div class="cols c2 mt2" style="align-items:start">
    <table class="mt"><thead><tr><th>Tag</th><th>IDs</th></tr></thead><tbody>
      <tr><td class="b">GTM</td><td>{_ids("gtm_containers")}</td></tr>
      <tr><td class="b">GA4</td><td>{_ids("ga4_properties")}</td></tr>
      <tr><td class="b">Google Ads</td><td>{_ids("google_ads_ids")}</td></tr>
      <tr><td class="b">Pixel da Meta</td><td>{_ids("meta_pixel_ids")}</td></tr>
    </tbody></table>
    <table class="mt"><thead><tr><th>PageSpeed</th><th>Mobile</th><th>Desktop</th></tr></thead><tbody>
      <tr><td class="b">Nota</td><td>{_score_str(ps_m.get("scores", {}).get("performance"))}</td><td>{_score_str(ps_d.get("scores", {}).get("performance"))}</td></tr>
      <tr><td class="b">LCP</td><td>{esc(vm.get("lcp", "-"))}</td><td>{esc(vd.get("lcp", "-"))}</td></tr>
      <tr><td class="b">FCP</td><td>{esc(vm.get("fcp", "-"))}</td><td>{esc(vd.get("fcp", "-"))}</td></tr>
      <tr><td class="b">TBT</td><td>{esc(vm.get("tbt", "-"))}</td><td>{esc(vd.get("tbt", "-"))}</td></tr>
      <tr><td class="b">CLS</td><td>{esc(vm.get("cls", "-"))}</td><td>{esc(vd.get("cls", "-"))}</td></tr>
    </tbody></table>
  </div>
  {"" if "conversao" in excl else f'<table class="mt mt2"><thead><tr><th>Form</th><th>Tipo</th><th>Action</th><th>Campos</th><th>Obrigado</th></tr></thead><tbody>{form_rows}</tbody></table>'}
  <p class="t-small mt2">Dúvidas sobre este documento: falar com {esc(analista) if analista else "o analista responsável"} na Mestre.</p>
</section>"""

    return (_head(f"Plano de implementação técnica · {cliente}", DEV_CSS)
            + hero + '<main class="doc">' + intro + index + detail + ref + "</main>\n</body>\n</html>")
