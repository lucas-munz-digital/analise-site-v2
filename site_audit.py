#!/usr/bin/env python3
"""
Ferramenta de análise técnica de sites da Mestre (linha de comando).
Gera os mesmos relatórios HTML do app, sem a etapa de revisão (os pareceres saem como a IA escreveu).

Uso:
    python site_audit.py --url https://www.exemplo.com.br --cliente "Nome do Cliente"
    python site_audit.py --url https://loja.com.br --cliente "Loja X" --ecommerce --dev --analista "Fulano"
"""
import argparse
import re
from datetime import datetime

from analyzer import (get_pagespeed, fetch_html, extract_page_context, check_broken_links,
                      fetch_gtm_containers_content, detect_tags, detect_forms, detect_usability_issues,
                      detect_mobile_issues)
from ai_analyst import generate_ai_insights, generate_visual_recommendations
from recommendations import build_dev_recommendations
from report_html import build_client_report, build_dev_report


def slugify(text):
    text = re.sub(r"[^\w\s-]", "", text).strip().lower()
    return re.sub(r"[\s]+", "-", text)


def main():
    parser = argparse.ArgumentParser(description="Análise técnica automatizada de sites")
    parser.add_argument("--url", required=True, help="URL do site a ser analisado")
    parser.add_argument("--cliente", required=True, help="Nome do cliente/projeto")
    parser.add_argument("--analista", default="", help="Nome do analista responsável")
    parser.add_argument("--ecommerce", action="store_true", help="Marca o projeto como e-commerce")
    parser.add_argument("--dev", action="store_true", help="Gera também o plano técnico para o time de Dev")
    parser.add_argument("--saida", default=None, help="Caminho do HTML do cliente (opcional)")
    parser.add_argument("--api-key", default=None, help="Chave do PageSpeed (ou variável PAGESPEED_API_KEY)")
    parser.add_argument("--gemini-key", default=None, help="Chave do Gemini (ou variável GEMINI_API_KEY)")
    args = parser.parse_args()

    url = args.url if args.url.startswith("http") else f"https://{args.url}"
    slug = slugify(args.cliente)
    output_path = args.saida or f"analise-site-midia-{slug}.html"

    print(f"Analisando {url} ...")
    print("  [1/6] PageSpeed mobile e desktop...")
    ps_mobile = get_pagespeed(url, "mobile", api_key=args.api_key)
    ps_desktop = get_pagespeed(url, "desktop", api_key=args.api_key)
    for ps in (ps_mobile, ps_desktop):
        if "error" in ps:
            print(f"  aviso: {ps['error']}")

    print("  [2/6] Baixando HTML...")
    try:
        html = fetch_html(url)
    except Exception as e:
        print(f"  ERRO ao baixar HTML: {e}")
        html = ""

    print("  [3/6] Tags, formulários e usabilidade...")
    if html:
        page_context = extract_page_context(html)
        broken_links = check_broken_links(html, url)
        tags = detect_tags(html, fetch_gtm_containers_content(html))
        forms_data = detect_forms(html, url)
        usability_issues = detect_usability_issues(html, url)
    else:
        page_context, broken_links, usability_issues = {}, [], []
        tags = {"gtm_containers": [], "ga4_properties": [], "google_ads_ids": [], "meta_pixel_ids": [],
                "issues": ["Não foi possível baixar o HTML da página."]}
        forms_data = {"forms": []}

    mobile_issues = detect_mobile_issues(html, ps_mobile, forms_data.get("forms", []))

    print("  [4/6] Pareceres da IA...")
    ai = generate_ai_insights(args.cliente, url, ps_mobile, ps_desktop, tags, forms_data, usability_issues,
                              broken_links, page_context, args.ecommerce, api_key=args.gemini_key,
                              mobile_issues=mobile_issues)
    if ai.get("_erro"):
        print(f"  aviso: IA indisponível ({ai['_erro'][:150]}). Pareceres ficarão em branco.")

    print("  [5/6] Olhar geral: oportunidades visuais para a conversão...")
    visual = generate_visual_recommendations(args.cliente, url, ps_mobile, ps_desktop, page_context, forms_data,
                                             mobile_issues, api_key=args.gemini_key)

    audit = {
        "cliente": args.cliente, "url": url, "is_ecommerce": args.ecommerce,
        "data": datetime.now().strftime("%d/%m/%Y"),
        "pagespeed_mobile": ps_mobile, "pagespeed_desktop": ps_desktop, "tags": tags,
        "forms_data": forms_data, "usability_issues": usability_issues, "broken_links": broken_links,
        "page_context": page_context, "mobile_issues": mobile_issues,
    }
    review = {
        "analista": args.analista,
        "resumo_executivo": ai.get("resumo_executivo", ""),
        "pilares": {k: {"texto": ai.get(f"consideracoes_{k}", ""), "status": ai.get(f"status_{k}", "amarelo"), "nota": ""}
                    for k in ("desempenho", "tags", "conversao", "mobile")},
        "apontamentos": [], "nota_final": "",
        "visuais": visual.get("itens", []),
        "resumo_dev": ai.get("resumo_tecnico_dev", ""),
        "recomendacoes": build_dev_recommendations(ps_mobile, ps_desktop, tags, forms_data, usability_issues,
                                                   broken_links, page_context, args.ecommerce, mobile_issues),
    }

    print("  [6/6] Gerando relatórios...")
    with open(output_path, "w", encoding="utf-8") as fh:
        fh.write(build_client_report(audit, review))
    print(f"  cliente: {output_path}")
    if args.dev:
        dev_path = f"plano-tecnico-dev-{slug}.html"
        with open(dev_path, "w", encoding="utf-8") as fh:
            fh.write(build_dev_report(audit, review))
        print(f"  dev:     {dev_path}")
    print("Concluído. Para PDF, abra o HTML no navegador e use Exportar PDF.")


if __name__ == "__main__":
    main()
