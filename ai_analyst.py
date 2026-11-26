"""
Módulo de análise por IA usando o Google Gemini.
Gera pareceres de UX/CRO e Mídia Paga (visão cliente) e um resumo técnico (visão Dev).
Classifica cada pilar com status 'vermelho' (impede/prejudica anúncios) ou 'amarelo' (melhoria sem bloqueio).

O texto gerado é um rascunho: o analista revisa e edita tudo no app antes de fechar o relatório.
"""
import os
import json
import time

# Modelos tentados em ordem. Pode ser sobrescrito pela variável GEMINI_MODELS (separados por vírgula).
DEFAULT_MODELS = ["gemini-3.8-flash", "gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-2.5-flash"]

AI_KEYS = [
    "resumo_executivo",
    "consideracoes_desempenho", "status_desempenho",
    "consideracoes_tags", "status_tags",
    "consideracoes_conversao", "status_conversao",
    "resumo_tecnico_dev",
]


def _models() -> list:
    env = os.environ.get("GEMINI_MODELS", "").strip()
    return [m.strip() for m in env.split(",") if m.strip()] or DEFAULT_MODELS


def generate_ai_insights(cliente: str, url: str, pagespeed_mobile: dict,
                         pagespeed_desktop: dict, tags: dict,
                         forms_data: dict, usability_issues: list,
                         broken_links: list = None, page_context: dict = None,
                         is_ecommerce: bool = False, api_key: str = None) -> dict:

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
        "resumo_tecnico_dev": "",
        "_erro": err_msg,
    }
