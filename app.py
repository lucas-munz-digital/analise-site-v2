"""
App web da ferramenta de análise técnica de sites da Mestre.

Fluxo em três etapas:
  1. Auditoria automática (PageSpeed, HTML, tags, formulários, IA).
  2. Revisão do analista: edita os pareceres, ajusta status, inclui notas e apontamentos
     e, se pedido, revisa as recomendações técnicas do documento Dev.
  3. Fechamento: gera o relatório do cliente e, opcionalmente, o plano técnico para o Dev.
"""
import base64
import io
import os
import re
from html import escape as html_escape
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from analyzer import (get_pagespeed, fetch_html, extract_page_context, check_broken_links,
                      fetch_gtm_containers_content, detect_tags, detect_forms, detect_usability_issues,
                      detect_mobile_issues)
from ai_analyst import generate_ai_insights, generate_visual_recommendations, VISUAL_AREAS
from brand import (GOOGLE_FONTS_URL, INK, PAPER, GREY, LINE, YELLOW, YELLOW_H, SURFACE, ERRO,
                   STATUS_LABELS, STATUS_OPTIONS, logo_data_uri)
from recommendations import build_dev_recommendations, AREAS, RESPONSAVEIS
from report_html import build_client_report, build_dev_report, SECOES


def _secret(name: str) -> str:
    try:
        val = st.secrets.get(name)
        if val:
            return val
    except Exception:
        pass
    return os.environ.get(name, "")


PAGESPEED_API_KEY = _secret("PAGESPEED_API_KEY")
GEMINI_API_KEY = _secret("GEMINI_API_KEY")
if _secret("GEMINI_MODELS"):
    os.environ["GEMINI_MODELS"] = _secret("GEMINI_MODELS")

st.set_page_config(page_title="Análise do site para mídia · Mestre",
                   page_icon=os.path.join(os.path.dirname(__file__), "marca", "mestre-insignia-preto.svg"),
                   layout="wide")

# ---------------------------------------------------------------------------
# Identidade visual (design-system.agenciamestre.com, seções 14 e 15)
# ---------------------------------------------------------------------------
st.markdown(f"""
<link href="{GOOGLE_FONTS_URL}" rel="stylesheet">
<style>
html, body, [class*="css"], .stApp, .stMarkdown, button, input, textarea, select, label {{
  font-family: "Outfit", system-ui, sans-serif !important;
}}
.stApp {{ background: {PAPER}; }}
[data-testid="stHeader"] {{ background: transparent; }}
.block-container {{ padding-top: 1.5rem; max-width: 1240px; }}
h1, h2, h3 {{ font-family: "Outfit", system-ui, sans-serif !important; color: {INK}; letter-spacing: 0; }}
h1 {{ font-weight: 900 !important; }} h2, h3 {{ font-weight: 700 !important; }}
* {{ border-radius: 0 !important; }}
.stButton > button, .stDownloadButton > button, .stFormSubmitButton > button {{
  border-radius: 0 !important; border: 1px solid {INK}; font-weight: 600; box-shadow: none;
}}
[data-testid^="stBaseButton-primary"], button[kind^="primary"] {{
  background: {YELLOW} !important; color: {INK} !important; border: 1px solid {YELLOW} !important;
}}
[data-testid^="stBaseButton-primary"]:hover, button[kind^="primary"]:hover {{
  background: {YELLOW_H} !important; border-color: {YELLOW_H} !important;
}}
[data-testid^="stBaseButton-primary"] p, button[kind^="primary"] p {{ color: {INK} !important; font-weight: 600; }}
[data-testid="stForm"], [data-testid="stExpander"] details {{ border: 1px solid {LINE} !important; background: {SURFACE}; }}
.m-hero {{ background: {INK}; color: {PAPER}; padding: 28px 32px 32px; margin-bottom: 24px; position: relative; overflow: hidden; }}
.m-hero .diag {{ position:absolute; top:-20%; bottom:-20%; width:9%; background:#151515; transform:skewX(-16deg); }}
.m-hero img {{ height: 26px; position: relative; }}
.m-hero h1 {{ color: {PAPER}; font-size: clamp(1.8rem, 1.2rem + 2vw, 2.8rem); line-height: 1.1; margin: 22px 0 6px; padding: 0; position: relative; }}
.m-hero p {{ color: #93908a; margin: 0; font-size: 1rem; position: relative; }}
.m-kicker {{ font-weight: 500; font-size: 12px; letter-spacing: .34em; text-transform: uppercase; color: {GREY}; margin: 8px 0 4px; }}
.m-step {{ display:flex; gap:10px; margin: 0 0 18px; flex-wrap: wrap; }}
.m-step span {{ border: 1px solid {INK}; padding: .45em .9em; font-size: 13px; font-weight: 500; letter-spacing: .08em; text-transform: uppercase; }}
.m-step span.on {{ background: {INK}; color: {PAPER}; }}
.m-step span.done {{ color: {GREY}; border-color: {LINE}; }}
.m-note {{ background: {INK}; color: {PAPER}; padding: 14px 18px; margin: 8px 0 18px; font-size: .95rem; }}
.m-note b {{ color: #fff; font-weight: 700; }}
.m-badge {{ display:inline-block; font-size:11px; font-weight:500; letter-spacing:.14em; text-transform:uppercase; padding:.35em .7em; }}
.m-badge.vermelho {{ background:{ERRO}; color:#fff; }} .m-badge.amarelo {{ background:{YELLOW}; color:{INK}; }}
.m-badge.verde {{ border:1px solid #1d6b32; color:#1d6b32; }}
.m-badge.sugestao {{ background:#e3e1db; color:#4a4740; border:1px solid #c9c5bb; }}
</style>
""", unsafe_allow_html=True)

st.markdown(f"""
<div class="m-hero">
  <div class="diag" style="left:70%"></div><div class="diag" style="left:82%;opacity:.55"></div>
  <img src="{logo_data_uri('branco')}" alt="Mestre">
  <h1>Análise técnica do site para mídia</h1>
  <p>Performance, tracking, conversão e UX. Relatório para o cliente e plano técnico para o Dev.</p>
</div>
""", unsafe_allow_html=True)

ss = st.session_state
PILARES = [("desempenho", "Performance"), ("tags", "Tracking"), ("conversao", "Conversão"), ("mobile", "Mobile")]
REC_FIELDS = ["incluir", "area", "status", "responsavel", "titulo", "problema", "como_implementar", "codigo", "criterio_aceite"]


def _print_to_data_uri(upload) -> str:
    return _bytes_to_data_uri(upload.getvalue())


@st.cache_data(show_spinner=False, max_entries=200)
def _bytes_to_data_uri(raw: bytes) -> str:
    """Reduz o print (máx. 1600px, JPEG) para o HTML do relatório não ficar pesado."""
    try:
        from PIL import Image
        img = Image.open(io.BytesIO(raw))
        if img.mode in ("RGBA", "LA", "P"):
            img = img.convert("RGBA")
            bg = Image.new("RGB", img.size, (255, 255, 255))
            bg.paste(img, mask=img.split()[-1])
            img = bg
        else:
            img = img.convert("RGB")
        img.thumbnail((1600, 1600))
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=82, optimize=True)
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:
        return ""


def _prints(key) -> list:
    return [u for u in (_print_to_data_uri(f) for f in (ss.get(key) or [])) if u]


def _uploader(label, key, disabled=False):
    st.file_uploader(label, type=["png", "jpg", "jpeg", "webp"], accept_multiple_files=True,
                     key=key, disabled=disabled,
                     help="Prints de tela que ilustram o ponto. Aparecem no relatório (e no plano Dev, quando enviado).")


def _add_apont():
    i = (max(ss.ap_ids) + 1) if ss.get("ap_ids") else 0
    ss.ap_ids = ss.get("ap_ids", []) + [i]
    ss[f"ap_{i}_titulo"], ss[f"ap_{i}_descricao"] = "", ""
    ss[f"ap_{i}_status"], ss[f"ap_{i}_enviar_dev"] = "amarelo", False


def _secoes_disponiveis(audit) -> list:
    """Categorias que existem nesta análise (e que o analista pode remover)."""
    keys = ["desempenho", "tags", "conversao", "mobile"]
    if audit.get("usability_issues") or audit.get("broken_links"):
        keys.append("usabilidade")
    keys.append("visuais")
    if audit.get("is_ecommerce"):
        keys.append("ecommerce")
    return keys


def _status_fmt(s):
    return STATUS_LABELS.get(s, s)


def _steps(current: int):
    labels = ["1 · Auditoria", "2 · Revisão do analista", "3 · Relatórios"]
    html = "".join(
        f'<span class="{"on" if i == current else ("done" if i < current else "")}">{lbl}</span>'
        for i, lbl in enumerate(labels, 1))
    st.markdown(f'<div class="m-step">{html}</div>', unsafe_allow_html=True)


def _reset():
    for k in list(ss.keys()):
        del ss[k]


# ---------------------------------------------------------------------------
# Etapa 1: auditoria
# ---------------------------------------------------------------------------
def run_audit(url, cliente, analista, is_ecommerce, gerar_dev):
    progress = st.progress(0, text="Iniciando auditoria...")

    progress.progress(10, text="Rodando PageSpeed (mobile e desktop) e baixando o HTML...")
    with ThreadPoolExecutor(max_workers=3) as pool:
        f_m = pool.submit(get_pagespeed, url, "mobile", PAGESPEED_API_KEY or None)
        f_d = pool.submit(get_pagespeed, url, "desktop", PAGESPEED_API_KEY or None)
        f_h = pool.submit(fetch_html, url)
        try:
            html = f_h.result()
            html_ok = True
        except Exception as e:
            html, html_ok, html_err = "", False, str(e)

        progress.progress(30, text="Mapeando estrutura, links, tags e formulários...")
        if html_ok:
            page_context = extract_page_context(html)
            broken_links = check_broken_links(html, url)
            gtm_js_content = fetch_gtm_containers_content(html)
            tags = detect_tags(html, gtm_js_content)
            forms_data = detect_forms(html, url)
            usability_issues = detect_usability_issues(html, url)
        else:
            page_context, broken_links = {}, []
            tags = {"gtm_containers": [], "ga4_properties": [], "google_ads_ids": [], "meta_pixel_ids": [],
                    "issues": [f"Não foi possível baixar o HTML da página ({html_err[:120]})."]}
            forms_data = {"forms": []}
            usability_issues = []

        progress.progress(50, text="Aguardando o PageSpeed (abre o site num celular emulado, pode levar até 2 minutos)...")
        ps_mobile = f_m.result()
        ps_desktop = f_d.result()

    progress.progress(65, text="Verificando a usabilidade na versão mobile...")
    mobile_issues = detect_mobile_issues(html if html_ok else "", ps_mobile, forms_data.get("forms", []))

    progress.progress(75, text="Gemini formulando os pareceres...")
    ai = generate_ai_insights(
        cliente=cliente, url=url, pagespeed_mobile=ps_mobile, pagespeed_desktop=ps_desktop,
        tags=tags, forms_data=forms_data, usability_issues=usability_issues,
        broken_links=broken_links, page_context=page_context, is_ecommerce=is_ecommerce,
        api_key=GEMINI_API_KEY or None, mobile_issues=mobile_issues)

    progress.progress(88, text="Olhar geral da página: oportunidades visuais para a conversão...")
    visual = generate_visual_recommendations(
        cliente, url, ps_mobile, ps_desktop, page_context, forms_data, mobile_issues,
        api_key=GEMINI_API_KEY or None)

    recs = build_dev_recommendations(ps_mobile, ps_desktop, tags, forms_data, usability_issues,
                                     broken_links, page_context, is_ecommerce, mobile_issues)
    progress.progress(100, text="Auditoria concluída. Revise antes de fechar.")

    ss.audit = {
        "cliente": cliente, "url": url, "analista": analista, "is_ecommerce": is_ecommerce,
        "gerar_dev": gerar_dev, "data": datetime.now().strftime("%d/%m/%Y"),
        "pagespeed_mobile": ps_mobile, "pagespeed_desktop": ps_desktop, "tags": tags,
        "forms_data": forms_data, "usability_issues": usability_issues, "broken_links": broken_links,
        "page_context": page_context, "html_ok": html_ok, "ai": ai,
        "mobile_issues": mobile_issues, "visual": visual,
    }
    # Estado inicial dos campos editáveis (o analista sobrescreve na etapa 2)
    ss.rv_analista = analista
    ss.rv_resumo = ai.get("resumo_executivo", "")
    for key, _ in PILARES:
        ss[f"rv_{key}_texto"] = ai.get(f"consideracoes_{key}", "")
        ss[f"rv_{key}_status"] = ai.get(f"status_{key}") if ai.get(f"status_{key}") in STATUS_OPTIONS else "amarelo"
        ss[f"rv_{key}_nota"] = ""
    ss.rv_nota_final = ""
    ss.rv_resumo_dev = ai.get("resumo_tecnico_dev", "")
    ss.ap_ids = []
    for k in SECOES:
        ss[f"inc_{k}"] = True
    ss.rv_visuais = pd.DataFrame({
        "titulo": pd.Series([v.get("titulo", "") for v in visual.get("itens", [])], dtype="str"),
        "descricao": pd.Series([v.get("descricao", "") for v in visual.get("itens", [])], dtype="str"),
        "area": pd.Series([v.get("area", "") if v.get("area") in VISUAL_AREAS else VISUAL_AREAS[4]
                           for v in visual.get("itens", [])], dtype="str"),
        "enviar_dev": pd.Series([False] * len(visual.get("itens", [])), dtype="bool")})
    ss.rec_ids = []
    for r in recs:
        _add_rec(r)
    ss.outputs = None
    ss.fechada = False


def _add_rec(r: dict):
    idx = (max(ss.rec_ids) + 1) if ss.get("rec_ids") else 0
    ss.rec_ids = ss.get("rec_ids", []) + [idx]
    ss[f"rec_{idx}_origem"] = r.get("origem", "analista")
    for f in REC_FIELDS:
        ss[f"rec_{idx}_{f}"] = r.get(f, True if f == "incluir" else "")


if "audit" not in ss:
    _steps(1)
    with st.form("audit_form"):
        c1, c2 = st.columns([2, 1])
        with c1:
            url_input = st.text_input("URL do site", placeholder="https://www.sitedocliente.com.br")
        with c2:
            cliente = st.text_input("Nome do cliente ou projeto", placeholder="Ex: TP-Link | Vigi")
        c3, c4 = st.columns([2, 1])
        with c3:
            analista = st.text_input("Analista responsável", placeholder="Seu nome (aparece nos relatórios)")
        with c4:
            st.write("")
            is_ecommerce = st.checkbox("Este projeto é um e-commerce")
        gerar_dev = st.checkbox("Gerar também o documento técnico para o time de Dev (passo a passo de implementação)", value=True)
        submitted = st.form_submit_button("Rodar auditoria", type="primary", use_container_width=True)

    if not PAGESPEED_API_KEY:
        st.caption("Sem PAGESPEED_API_KEY configurada: o PageSpeed usa a cota pública e pode falhar com erro 429.")
    if not GEMINI_API_KEY:
        st.caption("Sem GEMINI_API_KEY configurada: os pareceres virão em branco para o analista escrever.")

    if submitted:
        if not url_input or not cliente:
            st.error("Preencha a URL e o nome do cliente antes de continuar.")
            st.stop()
        url = url_input.strip()
        url = url if url.startswith("http") else f"https://{url}"
        run_audit(url, cliente.strip(), analista.strip(), is_ecommerce, gerar_dev)
        st.rerun()
    st.stop()

# ---------------------------------------------------------------------------
# Etapa 2: revisão do analista
# ---------------------------------------------------------------------------
audit = ss.audit
_steps(3 if ss.get("outputs") else 2)

top_l, top_r = st.columns([4, 1])
with top_l:
    st.markdown(f'<div class="m-kicker">Revisão do analista</div>', unsafe_allow_html=True)
    st.markdown(f'<h3 style="margin:0 0 4px;font-weight:700">{html_escape(audit["cliente"])}</h3>'
                f'<div style="color:#6b6760">{html_escape(audit["url"])}</div>', unsafe_allow_html=True)
with top_r:
    st.write("")
    if st.button("Nova análise", use_container_width=True):
        _reset()
        st.rerun()

ai = audit["ai"]
if ai.get("_erro"):
    st.warning(f"A IA não respondeu ({ai['_erro'][:200]}). Os pareceres estão em branco: escreva-os abaixo.")
if not audit["html_ok"]:
    st.warning("Não foi possível baixar o HTML do site (proteção anti-bot ou erro). Tags e formulários precisam de conferência manual.")

ps_m, ps_d = audit["pagespeed_mobile"], audit["pagespeed_desktop"]
m1, m2, m3, m4, m5, m6 = st.columns(6)
m1.metric("Nota mobile", ps_m.get("scores", {}).get("performance") if not ps_m.get("error") else "erro")
m2.metric("Nota desktop", ps_d.get("scores", {}).get("performance") if not ps_d.get("error") else "erro")
m3.metric("LCP mobile", ps_m.get("vitals", {}).get("lcp", "-"))
m4.metric("Tags encontradas", sum(len(audit["tags"].get(k, [])) for k in ["gtm_containers", "ga4_properties", "google_ads_ids", "meta_pixel_ids"]))
_forms = audit["forms_data"].get("forms", [])
m5.metric("Formulários", len(_forms),
          delta=f'{sum(1 for f in _forms if f.get("has_thank_you_page") is False)} sem obrigado' if _forms else None,
          delta_color="inverse")
m6.metric("Achados mobile", len(audit.get("mobile_issues", [])))

for _ps, _lbl in ((ps_m, "mobile"), (ps_d, "desktop")):
    if _ps.get("error"):
        st.warning(f"PageSpeed {_lbl} falhou ({str(_ps['error'])[:160]}). Confira em pagespeed.web.dev e registre na nota de performance.")

st.markdown('<div class="m-note">Tudo abaixo é editável. A IA entrega um rascunho: corrija, complemente e inclua o que a ferramenta '
            'não conseguiu mapear. Nada vai para o relatório até você clicar em <b>Fechar análise e gerar relatórios</b>.</div>',
            unsafe_allow_html=True)

tab_names = ["Visão do cliente"] + (["Visão Dev"] if audit["gerar_dev"] else []) + ["Dados coletados"]
tabs = st.tabs(tab_names)

with tabs[0]:
    st.text_input("Analista responsável", key="rv_analista")
    st.markdown('<div class="m-note">Cada categoria tem a chave <b>Incluir no relatório</b>. Desligue a que não faz sentido '
                'para este site: o slide e o card do resumo saem do relatório do cliente e as recomendações dela saem do plano Dev.</div>',
                unsafe_allow_html=True)

    st.markdown('<div class="m-kicker">01 · Parecer executivo</div>', unsafe_allow_html=True)
    st.text_area("Resumo executivo (abre o relatório)", key="rv_resumo", height=140)

    for i, (key, label) in enumerate(PILARES, 2):
        st.divider()
        h1, h2 = st.columns([3, 1])
        h2.toggle("Incluir no relatório", key=f"inc_{key}")
        off = not ss.get(f"inc_{key}", True)
        h1.markdown(f'<div class="m-kicker">{i:02d} · {label}{" · fora do relatório" if off else ""}</div>',
                    unsafe_allow_html=True)
        c1, c2 = st.columns([3, 1])
        with c1:
            st.text_area(f"Parecer de {label.lower()}", key=f"rv_{key}_texto", height=130, disabled=off)
        with c2:
            st.selectbox("Status", STATUS_OPTIONS, key=f"rv_{key}_status", format_func=_status_fmt, disabled=off)
        st.text_area(f"Nota do analista sobre {label.lower()} (opcional, aparece em destaque no slide)",
                     key=f"rv_{key}_nota", height=80, disabled=off,
                     placeholder="Ex.: o formulário do rodapé envia para um e-mail sem integração com o CRM.")
        _uploader(f"Prints para a nota de {label.lower()} (opcional)", f"rv_{key}_prints", disabled=off)

    st.divider()
    st.markdown('<div class="m-kicker">Apontamentos adicionais do analista</div>', unsafe_allow_html=True)
    st.caption("Pontos que a ferramenta não mapeou. Cada apontamento vira um card no relatório do cliente, com os prints anexados. "
               "Marque 'Enviar ao Dev' para incluir também no plano técnico.")
    for _i in list(ss.ap_ids):
        with st.container(border=True):
            a1, a2, a3, a4 = st.columns([3, 1.3, 0.9, 0.5])
            a1.text_input("Título", key=f"ap_{_i}_titulo", placeholder="Ex.: Botão de WhatsApp some no celular")
            a2.selectbox("Status", STATUS_OPTIONS, key=f"ap_{_i}_status", format_func=_status_fmt)
            a3.write("")
            a3.checkbox("Enviar ao Dev", key=f"ap_{_i}_enviar_dev")
            a4.write("")
            if a4.button("✕", key=f"ap_{_i}_del", help="Remover este apontamento"):
                ss.ap_ids = [x for x in ss.ap_ids if x != _i]
                st.rerun()
            st.text_area("Descrição", key=f"ap_{_i}_descricao", height=90)
            _uploader("Prints (opcional)", f"ap_{_i}_prints")
    if st.button("Adicionar apontamento"):
        _add_apont()
        st.rerun()

    if audit.get("mobile_issues") or ps_m.get("screenshot"):
        with st.expander("Ver o que foi encontrado no celular"):
            mc1, mc2 = st.columns([1, 2])
            if ps_m.get("screenshot"):
                mc1.image(ps_m["screenshot"], caption="Primeira tela no celular (Lighthouse)", use_container_width=True)
            for sev, msg in audit.get("mobile_issues", []):
                mc2.markdown(f'<span class="m-badge {({"critico": "vermelho", "aviso": "amarelo"}).get(sev, "sugestao")}">'
                             f'{({"critico": "imediata", "aviso": "médio prazo"}).get(sev, "sugestão")}</span> {html_escape(msg)}',
                             unsafe_allow_html=True)

    st.divider()
    h1, h2 = st.columns([3, 1])
    h2.toggle("Incluir no relatório", key="inc_visuais")
    h1.markdown('<div class="m-kicker">Oportunidades visuais para a conversão · sugestões'
                + ("" if ss.get("inc_visuais", True) else " · fora do relatório") + '</div>', unsafe_allow_html=True)
    _vis = audit.get("visual") or {}
    if _vis.get("_erro"):
        st.caption(f"A IA não fez a análise visual ({str(_vis['_erro'])[:150]}). Abaixo, sugestões básicas pela estrutura da página: "
                   "olhe o site e complemente.")
    elif not _vis.get("_com_imagens"):
        st.caption("Análise feita sem prints (o PageSpeed não devolveu imagens). Confira olhando o site.")
    st.caption("Olhar geral feito por último, a partir dos prints mobile e desktop. Saem no relatório como sugestão (cinza), "
               "fora do vermelho/amarelo. Marque 'Enviar ao Dev' para incluir no plano técnico.")
    visuais_df = st.data_editor(
        ss.rv_visuais, num_rows="dynamic", use_container_width=True, key="ed_visuais",
        column_config={
            "titulo": st.column_config.TextColumn("Sugestão", width="medium", required=True),
            "descricao": st.column_config.TextColumn("O que mudar", width="large"),
            "area": st.column_config.SelectboxColumn("Área", options=VISUAL_AREAS, default=VISUAL_AREAS[4]),
            "enviar_dev": st.column_config.CheckboxColumn("Enviar ao Dev", default=False),
        })

    _outras = [k for k in _secoes_disponiveis(audit) if k in ("usabilidade", "ecommerce")]
    if _outras:
        st.divider()
        st.markdown('<div class="m-kicker">Outras seções do relatório</div>', unsafe_allow_html=True)
        for _c, _k in zip(st.columns(len(_outras) + 1), _outras):
            _c.toggle(f"Incluir {SECOES[_k][0].lower()}", key=f"inc_{_k}")
    ss._excluidas = [k for k in _secoes_disponiveis(audit) if not ss.get(f"inc_{k}", True)]

    st.divider()
    st.markdown('<div class="m-kicker">Considerações finais</div>', unsafe_allow_html=True)
    st.text_area("Fecha o relatório do cliente (opcional)", key="rv_nota_final", height=100)

if audit["gerar_dev"]:
    with tabs[1]:
        st.markdown('<div class="m-kicker">Resumo para o time técnico</div>', unsafe_allow_html=True)
        st.text_area("Contexto que abre o documento Dev", key="rv_resumo_dev", height=120)

        st.markdown('<div class="m-kicker">Recomendações de implementação</div>', unsafe_allow_html=True)
        st.caption("Geradas a partir dos achados. Desmarque o que não se aplica, ajuste o texto ou adicione itens. "
                   "Em 'Como implementar', use uma linha por passo.")
        for idx in ss.rec_ids:
            status = ss[f"rec_{idx}_status"]
            _area_off = any(ss[f"rec_{idx}_area"] in SECOES[k][1] for k in ss.get("_excluidas", []))
            incl = (" · categoria removida" if _area_off else
                    ("" if ss[f"rec_{idx}_incluir"] else " · fora do documento"))
            tag = {"vermelho": "Imediata", "amarelo": "Médio prazo", "sugestao": "Sugestão", "verde": "Ok"}.get(status, status)
            with st.expander(f"[{tag}] {ss[f'rec_{idx}_area']} · {ss[f'rec_{idx}_titulo'] or 'Nova recomendação'}{incl}"):
                c0, c1, c2, c3 = st.columns([1, 1.2, 1.2, 1.2])
                c0.checkbox("Incluir", key=f"rec_{idx}_incluir")
                c1.selectbox("Área", AREAS, key=f"rec_{idx}_area")
                c2.selectbox("Prioridade", STATUS_OPTIONS, key=f"rec_{idx}_status", format_func=_status_fmt)
                c3.selectbox("Responsável", RESPONSAVEIS, key=f"rec_{idx}_responsavel")
                st.text_input("Título", key=f"rec_{idx}_titulo")
                st.text_area("Problema", key=f"rec_{idx}_problema", height=90)
                st.text_area("Como implementar (um passo por linha)", key=f"rec_{idx}_como_implementar", height=130)
                st.text_area("Código de referência (opcional)", key=f"rec_{idx}_codigo", height=110)
                st.text_input("Critério de aceite", key=f"rec_{idx}_criterio_aceite")

        if st.button("Adicionar recomendação manual"):
            _add_rec({"area": "Outros", "status": "amarelo", "responsavel": "Dev", "titulo": "",
                      "origem": "analista", "incluir": True})
            st.rerun()

with tabs[-1]:
    st.caption("Dados brutos da auditoria, para conferência.")
    st.json({k: audit.get(k) for k in ["tags", "forms_data", "mobile_issues", "usability_issues", "broken_links", "page_context"]},
            expanded=False)
    _no_img = lambda d: {k: v for k, v in d.items() if k not in ("screenshot", "full_page_screenshot")}
    st.json({"pagespeed_mobile": _no_img(ps_m), "pagespeed_desktop": _no_img(ps_d)}, expanded=False)

# ---------------------------------------------------------------------------
# Etapa 3: fechamento
# ---------------------------------------------------------------------------
st.divider()
if st.button("Fechar análise e gerar relatórios", type="primary", use_container_width=True):
    ss.fechada = True


def _build_outputs():
    apont = []
    for _i in ss.ap_ids:
        titulo = (ss.get(f"ap_{_i}_titulo") or "").strip()
        desc = (ss.get(f"ap_{_i}_descricao") or "").strip()
        prints = _prints(f"ap_{_i}_prints")
        if titulo or desc or prints:
            apont.append({"titulo": titulo, "descricao": desc, "status": ss.get(f"ap_{_i}_status") or "amarelo",
                          "enviar_dev": bool(ss.get(f"ap_{_i}_enviar_dev")), "prints": prints})
    visuais = []
    for row in visuais_df.to_dict("records"):
        _t = "" if pd.isna(row.get("titulo")) else str(row.get("titulo") or "").strip()
        if _t:
            visuais.append({"titulo": _t,
                            "descricao": "" if pd.isna(row.get("descricao")) else str(row.get("descricao") or "").strip(),
                            "area": "" if pd.isna(row.get("area")) else str(row.get("area") or ""),
                            "enviar_dev": bool(row.get("enviar_dev")) if not pd.isna(row.get("enviar_dev")) else False})
    recs = []
    for idx in ss.rec_ids:
        r = {f: ss[f"rec_{idx}_{f}"] for f in REC_FIELDS}
        r["origem"] = ss.get(f"rec_{idx}_origem", "automático")
        if r["titulo"].strip():
            recs.append(r)
    review = {
        "analista": ss.rv_analista.strip(),
        "resumo_executivo": ss.rv_resumo,
        "pilares": {k: {"texto": ss[f"rv_{k}_texto"], "status": ss[f"rv_{k}_status"], "nota": ss[f"rv_{k}_nota"],
                        "prints": _prints(f"rv_{k}_prints")}
                    for k, _ in PILARES},
        "secoes_excluidas": list(ss.get("_excluidas", [])),
        "apontamentos": apont,
        "visuais": visuais,
        "nota_final": ss.rv_nota_final,
        "resumo_dev": ss.get("rv_resumo_dev", ""),
        "recomendacoes": recs,
    }
    return {
        "cliente": build_client_report(audit, review),
        "dev": build_dev_report(audit, review) if audit["gerar_dev"] else None,
    }


# Depois de fechada, a análise é refeita a cada edição: o relatório e a prévia acompanham o que o analista muda
# (desligar uma categoria, trocar um texto, anexar um print) sem precisar clicar de novo.
if ss.get("fechada"):
    ss.outputs = _build_outputs()

if ss.get("outputs"):
    out = ss.outputs
    slug = re.sub(r"[^\w\s-]", "", audit["cliente"]).strip().lower()
    slug = re.sub(r"[\s]+", "-", slug) or "cliente"
    st.success("Relatórios gerados. Eles se atualizam sozinhos quando você edita algo acima.")
    d1, d2 = st.columns(2)
    d1.download_button("Baixar relatório do cliente (HTML)", data=out["cliente"],
                       file_name=f"analise-site-midia-{slug}.html", mime="text/html",
                       type="primary", use_container_width=True)
    if out.get("dev"):
        d2.download_button("Baixar plano técnico para o Dev (HTML)", data=out["dev"],
                           file_name=f"plano-tecnico-dev-{slug}.html", mime="text/html",
                           type="primary", use_container_width=True)
    st.caption("Para PDF: abra o HTML no navegador e use o botão Exportar PDF (ou Ctrl/Cmd + P, sem margens, com gráficos de fundo).")

    prev_tabs = st.tabs(["Prévia · cliente"] + (["Prévia · Dev"] if out.get("dev") else []))
    with prev_tabs[0]:
        components.html(out["cliente"], height=820, scrolling=True)
    if out.get("dev"):
        with prev_tabs[1]:
            components.html(out["dev"], height=820, scrolling=True)
