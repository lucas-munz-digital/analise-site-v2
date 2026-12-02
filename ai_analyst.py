"""
Módulo de análise por IA usando o Google Gemini.
Gera pareceres de UX/CRO e Mídia Paga (visão cliente) e um resumo técnico (visão Dev).
Classifica cada pilar com status 'vermelho' (impede/prejudica anúncios) ou 'amarelo' (melhoria sem bloqueio).

O texto gerado é um rascunho: o analista revisa e edita tudo no app antes de fechar o relatório.
"""
import os
import re
import json
import time
import base64

# Modelos tentados em ordem. Pode ser sobrescrito pela variável GEMINI_MODELS (separados por vírgula).
DEFAULT_MODELS = ["gemini-3.8-flash", "gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-2.5-flash"]

AI_KEYS = [
    "resumo_executivo",
    "consideracoes_desempenho", "status_desempenho",
    "consideracoes_tags", "status_tags",
    "consideracoes_conversao", "status_conversao",
    "consideracoes_mobile", "status_mobile",
    "resumo_tecnico_dev",
]


def _models() -> list:
    env = os.environ.get("GEMINI_MODELS", "").strip()
    return [m.strip() for m in env.split(",") if m.strip()] or DEFAULT_MODELS


def generate_ai_insights(cliente: str, url: str, pagespeed_mobile: dict,
                         pagespeed_desktop: dict, tags: dict,
                         forms_data: dict, usability_issues: list,
                         broken_links: list = None, page_context: dict = None,
                         is_ecommerce: bool = False, api_key: str = None,
                         mobile_issues: list = None) -> dict:

    gemini_key = api_key or os.environ.get("GEMINI_API_KEY")
    if not gemini_key:
        return _fallback_response("chave GEMINI_API_KEY não configurada")

    try:
        from google import genai
        from google.genai import types
        client = genai.Client(api_key=gemini_key)
    except Exception as e:
        return _fallback_response(f"erro ao inicializar o Gemini: {e}")

    audit_payload = {
        "cliente": cliente,
        "url": url,
        "e_commerce": is_ecommerce,
        "contexto_da_pagina": page_context or {},
        "desempenho_mobile": {
            "score_performance": pagespeed_mobile.get("scores", {}).get("performance"),
            "vitals": pagespeed_mobile.get("vitals", {}),
            "oportunidades": [o.get("title") for o in pagespeed_mobile.get("opportunities", [])],
            "erro": pagespeed_mobile.get("error"),
        },
        "desempenho_desktop": {
            "score_performance": pagespeed_desktop.get("scores", {}).get("performance"),
            "vitals": pagespeed_desktop.get("vitals", {}),
            "oportunidades": [o.get("title") for o in pagespeed_desktop.get("opportunities", [])],
            "erro": pagespeed_desktop.get("error"),
        },
        "tags_rastreamento": tags,
        "formularios_e_conversao": forms_data.get("forms", []),
        "links_quebrados": [bl.get("url") for bl in (broken_links or [])],
        "usabilidade_heuristica": [u[1] for u in usability_issues],
        "usabilidade_mobile": [{"gravidade": u[0], "achado": u[1]} for u in (mobile_issues or [])],
    }

    prompt = f"""
Sua persona: você é o Diretor de Mídia Paga e CRO/UX Sênior da Mestre, agência de marketing digital.

Sua missão: analisar os dados técnicos abaixo e emitir pareceres estratégicos para cada pilar.
O texto vai para um relatório lido pelo cliente e será revisado por um analista antes do envio.

DADOS DA AUDITORIA:
{json.dumps(audit_payload, ensure_ascii=False, indent=2)}

REGRAS DE CATEGORIZAÇÃO DE STATUS (defina obrigatoriamente "vermelho" ou "amarelo" para cada pilar):
- "vermelho": o item impacta diretamente a veiculação dos anúncios, reduz o Índice de Qualidade/algoritmo, gera perda de rastreamento/conversão ou cria lentidão crítica que perde tráfego pago.
- "amarelo": há oportunidade clara de melhoria, mas a falha NÃO impede a veiculação nem destrói a coleta principal de dados de imediato.

REGRAS DE TEXTO:
- Português do Brasil, frases diretas, voz ativa.
- Chame a agência de "Mestre" (nunca "Agência Mestre").
- Não use travessão (—) nem a construção "não é X, é Y".
- Não invente números: use apenas os dados acima. Se um dado está ausente ou com erro, diga que precisa de conferência manual.
- Formulário sem página de obrigado é o ponto de atenção da conversão. A ausência de formulário de uma ferramenta específica (RD Station, HubSpot etc.) NÃO é problema: o site pode usar outra solução. has_thank_you_page null significa "não confirmado pelo código", peça teste manual.
- Sem markdown, sem listas com asterisco; texto corrido.

Gere ESTRITAMENTE um objeto JSON válido:

{{
  "resumo_executivo": "Parecer geral de 4-5 linhas para o C-Level avaliando se o site pode receber escala de tráfego pago.",
  "consideracoes_desempenho": "Análise do impacto do FCP, LCP e nota mobile na mídia paga.",
  "status_desempenho": "vermelho ou amarelo",
  "consideracoes_tags": "Análise da infraestrutura de tracking (GTM, GA4, Meta, Ads) e perda de atribuição.",
  "status_tags": "vermelho ou amarelo",
  "consideracoes_conversao": "Análise de formulários, CRM, CTAs e páginas de obrigado sob a ótica de CRO.",
  "status_conversao": "vermelho ou amarelo",
  "consideracoes_mobile": "Análise da experiência no celular (onde está a maior parte do tráfego pago): leitura, toque, zoom, formulários e contato, a partir de usabilidade_mobile e do desempenho mobile.",
  "status_mobile": "vermelho ou amarelo",
  "resumo_tecnico_dev": "Parágrafo de 4-6 linhas para o time de desenvolvimento do cliente: o que precisa ser feito primeiro para o site ficar pronto para mídia paga, em linguagem técnica e objetiva."
}}
"""

    last_exception = None
    for model_name in _models():
        for attempt in range(2):
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        temperature=0.3,
                    ),
                )
                if response and response.text:
                    data = json.loads(response.text)
                    if isinstance(data, dict):
                        result = {k: data.get(k, "") for k in AI_KEYS}
                        result["_modelo"] = model_name
                        return result
            except Exception as e:
                last_exception = e
                msg = str(e).lower()
                # Modelo inexistente: não adianta repetir, passa para o próximo.
                if "not found" in msg or "404" in msg:
                    break
                time.sleep(2 * (attempt + 1))

    return _fallback_response(str(last_exception) if last_exception else "resposta vazia do Gemini")


VISUAL_AREAS = ["Primeira dobra", "CTA", "Formulário", "Prova social", "Hierarquia visual", "Mobile", "Confiança", "Copy"]


def _image_part(types, data_uri: str):
    m = re.match(r"data:(image/[\w+.-]+);base64,(.*)", data_uri or "", re.S)
    if not m:
        return None
    try:
        return types.Part.from_bytes(data=base64.b64decode(m.group(2)), mime_type=m.group(1))
    except Exception:
        return None


def generate_visual_recommendations(cliente: str, url: str, pagespeed_mobile: dict, pagespeed_desktop: dict,
                                    page_context: dict = None, forms_data: dict = None,
                                    mobile_issues: list = None, api_key: str = None) -> dict:
    """
    Última etapa da auditoria: olha o site como um todo (prints mobile e desktop + estrutura da página)
    e sugere melhorias visuais para deixar a conversão mais clara. Saem como "sugestão", fora do
    semáforo vermelho/amarelo. Retorna {"itens": [{"titulo", "descricao", "area"}], "_erro"?}.
    """
    gemini_key = api_key or os.environ.get("GEMINI_API_KEY")
    heur = visual_heuristics(page_context, forms_data, mobile_issues)
    if not gemini_key:
        return {"itens": heur, "_erro": "chave GEMINI_API_KEY não configurada"}
    try:
        from google import genai
        from google.genai import types
        client = genai.Client(api_key=gemini_key)
    except Exception as e:
        return {"itens": heur, "_erro": f"erro ao inicializar o Gemini: {e}"}

    ps_m, ps_d = pagespeed_mobile or {}, pagespeed_desktop or {}
    images = []
    for label, uri in (("Print da primeira tela no celular", ps_m.get("screenshot")),
                       ("Print da página inteira no celular", ps_m.get("full_page_screenshot")),
                       ("Print da primeira tela no desktop", ps_d.get("screenshot"))):
        part = _image_part(types, uri)
        if part:
            images += [label + ":", part]

    contexto = {
        "cliente": cliente, "url": url,
        "estrutura_da_pagina": page_context or {},
        "formularios": [{k: f.get(k) for k in ("tipo", "num_campos", "has_thank_you_page")}
                        for f in (forms_data or {}).get("forms", [])],
        "usabilidade_mobile": [m for _s, m in (mobile_issues or [])],
    }
    prompt = f"""
Sua persona: você é especialista sênior em CRO e design de landing pages da Mestre, agência de mídia paga.

Tarefa: olhe a página como um todo{" (prints anexados)" if images else " (sem prints disponíveis: baseie-se na estrutura)"}
e aponte oportunidades de MELHORIA VISUAL que deixem a conversão mais clara para quem chega por um anúncio:
proposta de valor na primeira dobra, destaque e texto do CTA, contraste do botão, posição e tamanho do formulário,
prova social, elementos de confiança, hierarquia visual, excesso de distrações, leitura no celular.

Contexto técnico:
{json.dumps(contexto, ensure_ascii=False, indent=2)}

Regras:
- São sugestões, não erros. Seja específico sobre o que você VÊ (cite o elemento, a cor, a posição). Não invente o que não está visível.
- Entre 4 e 8 itens, do maior para o menor impacto esperado na conversão.
- Português do Brasil, frases diretas, voz ativa. Chame a agência de "Mestre". Sem travessão. Sem markdown.
- "area" deve ser uma de: {", ".join(VISUAL_AREAS)}.

Responda ESTRITAMENTE com JSON:
{{"itens": [{{"titulo": "ação curta no imperativo", "descricao": "o que foi observado e o que mudar, 2-3 frases", "area": "..."}}]}}
"""
    last = None
    for model_name in _models():
        for attempt in range(2):
            try:
                response = client.models.generate_content(
                    model=model_name, contents=[prompt] + images,
                    config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.4))
                data = json.loads(response.text) if response and response.text else None
                itens = data.get("itens") if isinstance(data, dict) else data
                if isinstance(itens, list) and itens:
                    clean = [{"titulo": str(i.get("titulo", "")).strip(), "descricao": str(i.get("descricao", "")).strip(),
                              "area": str(i.get("area", "")).strip() or "Hierarquia visual"}
                             for i in itens if isinstance(i, dict) and i.get("titulo")]
                    if clean:
                        return {"itens": clean[:8], "_modelo": model_name, "_com_imagens": bool(images)}
            except Exception as e:
                last = e
                if "not found" in str(e).lower() or "404" in str(e):
                    break
                time.sleep(2 * (attempt + 1))
    return {"itens": heur, "_erro": str(last) if last else "resposta vazia do Gemini"}


def visual_heuristics(page_context: dict = None, forms_data: dict = None, mobile_issues: list = None) -> list:
    """Sugestões básicas sem IA, a partir da estrutura da página. O analista complementa olhando o site."""
    ctx = page_context or {}
    forms = (forms_data or {}).get("forms", [])
    itens = []
    if not ctx.get("ctas_encontrados"):
        itens.append({"area": "CTA", "titulo": "Deixar o botão de ação explícito",
                      "descricao": "Não encontramos botões com verbo de ação claro (solicitar, falar, contratar, comprar). "
                                   "Use um CTA com cor de destaque e texto que diga o que acontece ao clicar."})
    if len(ctx.get("h1") or []) != 1:
        itens.append({"area": "Primeira dobra", "titulo": "Abrir a página com uma proposta de valor única",
                      "descricao": "A página não tem um título principal (H1) único. A primeira dobra deve responder em uma frase o que é oferecido e para quem."})
    if not forms and not ctx.get("whatsapp_links"):
        itens.append({"area": "Formulário", "titulo": "Colocar um ponto de conversão visível na primeira tela",
                      "descricao": "Não há formulário nem WhatsApp identificados no código. Quem chega do anúncio precisa ver como entrar em contato sem rolar."})
    itens.append({"area": "Prova social", "titulo": "Mostrar prova social perto do CTA",
                  "descricao": "Depoimentos, logos de clientes, avaliações ou números de resultado próximos ao botão reduzem a insegurança no momento da conversão. Conferir se a página já traz isso."})
    return itens


def _fallback_response(err_msg: str) -> dict:
    """Sem IA, os campos voltam vazios para o analista preencher. O erro só aparece no app, nunca no relatório."""
    return {
        "resumo_executivo": "",
        "consideracoes_desempenho": "",
        "status_desempenho": "vermelho",
        "consideracoes_tags": "",
        "status_tags": "amarelo",
        "consideracoes_conversao": "",
        "status_conversao": "vermelho",
        "consideracoes_mobile": "",
        "status_mobile": "amarelo",
        "resumo_tecnico_dev": "",
        "_erro": err_msg,
    }
