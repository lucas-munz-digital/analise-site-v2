"""
Tokens e utilitários de marca da Mestre.
Fonte: https://design-system.agenciamestre.com (seções 02, 03, 13, 14 e 19).

Regras aplicadas nos relatórios:
- Outfit como família única, hierarquia por peso (300 a 900).
- Tinta e papel; raio zero; sem sombra; bordas de 1px e régua de 2px abrindo cartões.
- Logo preto no claro, branco no escuro, sempre pelo SVG oficial em /marca.
- Amarelo só como fundo com texto em tinta (aqui: selo de prioridade "médio prazo").
- Cinza para "sugestão": melhoria opcional, sem impacto direto nos anúncios.
- No texto: "Mestre" sem "Agência" e sem travessão.
"""
import base64
import html
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MARCA_DIR = os.path.join(BASE_DIR, "marca")

INK = "#0a0a0a"
PAPER = "#f4f2ed"
TEXT = "#2b2925"
SURFACE = "#faf9f6"
GREY = "#6b6760"
GREY_D = "#93908a"
MID = "#4a4740"
TONE = "#e3dfd4"
LINE = "#dcd8cc"
LINE_D = "#2a2a2a"
YELLOW = "#ffcb00"
YELLOW_H = "#ffd633"
ERRO = "#b3261e"
SUCESSO = "#1d6b32"

GOOGLE_FONTS_URL = "https://fonts.googleapis.com/css2?family=Outfit:wght@300;400;500;600;700;900&display=swap"

# Status de urgência usados em toda a ferramenta
STATUS_LABELS = {
    "vermelho": "Atenção imediata · impacta anúncios",
    "amarelo": "Médio prazo · oportunidade",
    "verde": "Ok · sem ação necessária",
    "sugestao": "Sugestão · opcional",
}
# Ordem de prioridade usada para ordenar listas (menor = mais urgente)
STATUS_ORDER = {"vermelho": 0, "amarelo": 1, "sugestao": 2, "verde": 3}
STATUS_OPTIONS = list(STATUS_LABELS.keys())


def _read_svg(name: str) -> str:
    path = os.path.join(MARCA_DIR, name)
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return ""


def logo_data_uri(variant: str = "preto", kind: str = "logo") -> str:
    """Logo oficial embutido em base64, para o HTML baixado funcionar sozinho."""
    svg = _read_svg(f"mestre-{kind}-{variant}.svg")
    if not svg:
        return ""
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")


def esc(value) -> str:
    """Escapa texto livre (IA, analista, site auditado) e preserva quebras de linha."""
    if value is None:
        return ""
    return html.escape(str(value)).replace("\n", "<br/>")


def normalize_status(value, default: str = "amarelo") -> str:
    v = str(value or "").strip().lower()
    return v if v in STATUS_LABELS else default


def status_badge(status: str) -> str:
    status = normalize_status(status, "")
    if not status:
        return ""
    return f'<span class="badge badge-{status}">{STATUS_LABELS[status]}</span>'


# CSS base compartilhado pelos dois relatórios (cliente e dev).
REPORT_CSS = f"""
@import url('{GOOGLE_FONTS_URL}');
:root {{
  --ink: {INK}; --paper: {PAPER}; --text: {TEXT}; --surface: {SURFACE};
  --grey: {GREY}; --grey-d: {GREY_D}; --mid: {MID}; --tone: {TONE};
  --line: {LINE}; --line-d: {LINE_D}; --yellow: {YELLOW};
  --erro: {ERRO}; --sucesso: {SUCESSO};
  --font: "Outfit", system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
}}
@page {{ size: 16in 9in; margin: 0; }}
* {{ box-sizing: border-box; }}
html, body {{ margin: 0; padding: 0; }}
body {{
  font-family: var(--font); background: #d9d5ca; color: var(--ink);
  -webkit-print-color-adjust: exact; print-color-adjust: exact;
  padding: 24px 16px;
}}
.slide {{
  position: relative; isolation: isolate; overflow: hidden;
  width: 100%; max-width: 1200px; min-height: 675px;
  margin: 0 auto 24px auto; padding: 56px 72px 40px 72px;
  background: var(--paper); color: var(--ink);
  display: flex; flex-direction: column;
}}
.slide.dark {{ background: var(--ink); color: var(--paper); }}
.slide-body {{ flex: 1; display: flex; flex-direction: column; justify-content: center; }}
.slide-top {{ display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 28px; }}
.logo {{ height: 26px; width: auto; display: block; }}
.logo-lg {{ height: 44px; }}
.kicker {{
  font-weight: 500; font-size: 13px; letter-spacing: .34em; text-transform: uppercase;
  color: var(--grey);
}}
.dark .kicker {{ color: var(--grey-d); }}
h1, h2, h3 {{ margin: 0; text-wrap: balance; }}
p {{ text-wrap: pretty; }}
.t-big {{ font-weight: 900; font-size: 72px; line-height: 1; letter-spacing: -.01em; padding-bottom: .12em; }}
.t-lg {{ font-weight: 700; font-size: 38px; line-height: 1.2; }}
.t-lg .bk {{ font-weight: 900; }}
.t-lg .muted {{ color: var(--grey); font-weight: 400; }}
.dark .t-lg .muted {{ color: var(--grey-d); }}
.t-md {{ font-size: 20px; line-height: 1.4; }}
.t-body {{ font-size: 16px; line-height: 1.55; color: var(--grey); margin: 0; }}
.t-body b, .t-small b {{ color: var(--ink); font-weight: 700; }}
.dark .t-body {{ color: var(--grey-d); font-weight: 500; }}
.dark .t-body b {{ color: var(--paper); }}
.t-small {{ font-size: 13.5px; line-height: 1.55; color: var(--grey); margin: 0; }}
.dark .t-small {{ color: var(--grey-d); }}
.mt1 {{ margin-top: 12px; }} .mt2 {{ margin-top: 24px; }} .mt3 {{ margin-top: 40px; }}
.hr {{ height: 1px; background: var(--line); border: 0; margin: 0; }}
.dark .hr {{ background: #242424; }}

.cols {{ display: grid; gap: 40px; }}
.c2 {{ grid-template-columns: 1fr 1fr; }}
.c3 {{ grid-template-columns: repeat(3, 1fr); }}
.c4 {{ grid-template-columns: repeat(4, 1fr); }}

.card {{ border-top: 2px solid var(--ink); padding-top: 14px; }}
.card-title {{
  display: flex; justify-content: space-between; align-items: center; gap: 16px;
  font-weight: 700; font-size: 18px; margin-bottom: 8px;
}}
.box {{ border: 1px solid var(--ink); padding: 20px 24px; background: var(--surface); }}
.box + .box {{ margin-top: 14px; }}
.box-vermelho {{ border-left: 6px solid var(--erro); }}
.box-amarelo {{ border-left: 6px solid var(--yellow); }}
.box-verde {{ border-left: 6px solid var(--sucesso); }}
.box-sugestao {{ border-left: 6px solid var(--grey-d); }}

.inkbox {{ background: var(--ink); color: var(--paper); padding: 22px 28px; }}
.inkbox .lbl {{
  font-weight: 500; font-size: 12.5px; letter-spacing: .32em; text-transform: uppercase;
  color: var(--grey-d); margin-bottom: 8px;
}}
.inkbox p {{ color: var(--paper); font-size: 17px; line-height: 1.45; margin: 0; }}

.badge {{
  display: inline-block; white-space: nowrap;
  font-weight: 500; font-size: 11px; letter-spacing: .16em; text-transform: uppercase;
  padding: .5em .8em; border: 1px solid var(--ink);
}}
.badge-vermelho {{ background: var(--erro); color: #fff; border-color: var(--erro); }}
.badge-amarelo {{ background: var(--yellow); color: var(--ink); border-color: var(--yellow); }}
.badge-verde {{ background: transparent; color: var(--sucesso); border-color: var(--sucesso); }}
.dark .badge-verde {{ color: #7fc795; border-color: #7fc795; }}
.badge-sugestao {{ background: #e3e1db; color: var(--mid); border-color: #c9c5bb; }}
.dark .badge-sugestao {{ background: #2a2a2a; color: #c9c5bb; border-color: #3a3a3a; }}

.num {{ font-weight: 900; font-size: 88px; line-height: 1; }}
.num small {{ font-size: .35em; font-weight: 700; margin-left: 4px; }}
.num-lbl {{ font-weight: 500; font-size: 12.5px; letter-spacing: .3em; text-transform: uppercase; color: var(--grey); margin-top: 10px; }}
.dark .num-lbl {{ color: var(--grey-d); }}

table.mt {{ width: 100%; border-collapse: collapse; font-size: 15px; }}
table.mt th {{
  text-align: left; font-weight: 500; font-size: 11.5px; letter-spacing: .26em; text-transform: uppercase;
  color: var(--grey); padding: 10px 12px 10px 0; border-bottom: 2px solid var(--ink);
}}
table.mt td {{ padding: 12px 12px 12px 0; border-bottom: 1px solid var(--line); vertical-align: top; color: var(--text); }}
table.mt td.b {{ font-weight: 700; color: var(--ink); }}
.miss {{ color: var(--erro); font-weight: 700; }}

.chip {{ display: inline-block; border: 1px solid var(--ink); padding: .45em .8em; font-size: 14px; margin: 0 6px 6px 0; }}
.dark .chip {{ border-color: #3a3a3a; }}

ol.steps {{ margin: 6px 0 0 0; padding-left: 20px; }}
ol.steps li {{ font-size: 14.5px; line-height: 1.55; color: var(--text); margin-bottom: 4px; }}
code, pre {{ font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 12.5px; }}
pre {{ background: var(--ink); color: var(--paper); padding: 12px 14px; white-space: pre-wrap; word-break: break-word; margin: 8px 0 0 0; }}

.diag {{
  position: absolute; z-index: -1; top: -12%; bottom: -12%; width: 9%;
  background: #151515; transform: skewX(-16deg);
}}
.slide-foot {{
  display: flex; justify-content: space-between; gap: 16px; margin-top: 28px; padding-top: 12px;
  border-top: 1px solid var(--line); font-size: 12px; color: var(--grey); letter-spacing: .04em;
}}
.dark .slide-foot {{ border-top-color: #242424; color: var(--grey-d); }}

.toolbar {{ max-width: 1200px; margin: 0 auto 16px auto; display: flex; justify-content: flex-end; gap: 8px; }}
.btn {{
  font-family: var(--font); font-weight: 600; font-size: 14px; cursor: pointer;
  background: var(--yellow); color: var(--ink); border: 1px solid var(--yellow); padding: 10px 18px;
}}
.btn:hover {{ background: {YELLOW_H}; }}

@media (max-width: 820px) {{
  .slide {{ padding: 32px 24px; min-height: 0; }}
  .cols, .c2, .c3, .c4 {{ grid-template-columns: 1fr; }}
  .t-big {{ font-size: 44px; }} .t-lg {{ font-size: 26px; }} .num {{ font-size: 56px; }}
  .card-title {{ flex-direction: column; align-items: flex-start; }}
}}
@media print {{
  body {{ background: none; padding: 0; }}
  .toolbar {{ display: none; }}
  .slide {{ max-width: none; width: 16in; min-height: 9in; margin: 0; break-after: page; page-break-after: always; }}
}}
"""


def toolbar_html() -> str:
    return ('<div class="toolbar"><button class="btn" onclick="window.print()">'
            'Exportar PDF</button></div>')
