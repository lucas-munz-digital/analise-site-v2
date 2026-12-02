"""
Gera as recomendações de implementação (visão Dev) a partir dos dados técnicos da auditoria.
Regras determinísticas: funcionam sem IA e servem de base para o analista revisar.

Cada item:
{
  "id": str, "area": str, "status": "vermelho" | "amarelo" | "sugestao" | "verde",
  "titulo": str, "problema": str, "como_implementar": str (um passo por linha),
  "codigo": str (opcional), "criterio_aceite": str, "responsavel": str,
  "origem": "automático" | "analista", "incluir": bool
}
"""

from brand import STATUS_ORDER

AREAS = ["Performance", "Tracking", "Conversão", "Mobile", "Usabilidade", "Visual / CRO", "Links", "E-commerce", "Outros"]
RESPONSAVEIS = ["Dev", "Mídia / Tracking", "Marketing / Conteúdo", "Dev + Mídia"]


def _item(area, status, titulo, problema, passos, criterio, responsavel="Dev", codigo="", rid=None):
    return {
        "id": rid or f"{area}-{titulo}"[:80],
        "area": area,
        "status": status,
        "titulo": titulo,
        "problema": problema,
        "como_implementar": "\n".join(passos),
        "codigo": codigo.strip("\n"),
        "criterio_aceite": criterio,
        "responsavel": responsavel,
        "origem": "automático",
        "incluir": True,
    }


# ---------------------------------------------------------------------------
# Performance: guia por tipo de oportunidade do Lighthouse (casamento por trecho do id)
# ---------------------------------------------------------------------------
PERF_GUIDES = [
    (("render-blocking",), "Eliminar recursos que bloqueiam a renderização", [
        "Mover scripts não críticos para o fim do <body> ou adicionar defer/async.",
        "Extrair o CSS crítico da primeira dobra e incluí-lo inline no <head>; carregar o restante de forma assíncrona.",
        "Remover @import em CSS e combinar folhas pequenas.",
        "Em WordPress: usar WP Rocket, Perfmatters ou LiteSpeed Cache (opções 'Load JS deferred' e 'Optimize CSS delivery').",
    ], '<script src="/js/app.js" defer></script>\n<link rel="preload" href="/css/main.css" as="style" onload="this.rel=\'stylesheet\'">'),
    (("unused-javascript", "legacy-javascript", "bootup-time", "mainthread"), "Reduzir JavaScript não utilizado e o trabalho na thread principal", [
        "Mapear no Chrome DevTools (aba Coverage) os arquivos com maior percentual não utilizado.",
        "Carregar bibliotecas e plugins apenas nas páginas que os usam (code splitting ou desativação por página).",
        "Atrasar scripts de terceiros (chat, heatmap, widgets) até a primeira interação do usuário.",
        "Revisar o GTM: pausar tags antigas e remover tags duplicadas.",
    ], ""),
    (("unused-css",), "Reduzir CSS não utilizado", [
        "Identificar no DevTools (Coverage) as folhas com mais regras não usadas.",
        "Remover CSS de plugins e componentes que não aparecem na página (ex.: sliders, page builders).",
        "Gerar CSS por página ou usar ferramenta de purge (PurgeCSS, opção 'Remove unused CSS' do WP Rocket).",
    ], ""),
    (("image", "offscreen", "responsive-images", "optimized-images", "modern-image"), "Otimizar entrega de imagens", [
        "Converter imagens para WebP ou AVIF e comprimir (qualidade 70 a 80).",
        "Servir no tamanho exibido usando srcset/sizes.",
        "Aplicar loading=\"lazy\" nas imagens abaixo da primeira dobra (nunca na imagem principal do topo).",
        "Declarar width e height em todas as imagens para evitar deslocamento de layout.",
    ], '<img src="/img/banner-800.webp"\n     srcset="/img/banner-480.webp 480w, /img/banner-800.webp 800w, /img/banner-1600.webp 1600w"\n     sizes="(max-width: 768px) 100vw, 800px"\n     width="800" height="450" alt="Descrição da imagem" loading="lazy">'),
    (("lcp",), "Acelerar o maior elemento visível (LCP)", [
        "Identificar o elemento LCP no relatório do PageSpeed (geralmente o banner ou H1 do topo).",
        "Pré-carregar a imagem do LCP com <link rel=\"preload\" fetchpriority=\"high\">.",
        "Remover lazy loading e animações de entrada do elemento LCP.",
        "Evitar que o LCP dependa de JavaScript (sliders e carrosséis no topo).",
    ], '<link rel="preload" as="image" href="/img/hero.webp" fetchpriority="high">\n<img src="/img/hero.webp" fetchpriority="high" width="1200" height="600" alt="...">'),
    (("text-compression",), "Ativar compressão de texto (Gzip/Brotli)", [
        "Ativar Brotli (ou Gzip) no servidor ou CDN para HTML, CSS, JS, JSON e SVG.",
        "Em Cloudflare: Speed > Optimization > Brotli ligado.",
    ], "# Nginx\ngzip on;\ngzip_types text/css application/javascript application/json image/svg+xml;\n# Apache (.htaccess)\nAddOutputFilterByType DEFLATE text/html text/css application/javascript"),
    (("minif", "unminified"), "Minificar CSS e JavaScript", [
        "Ativar minificação no build (Vite, Webpack) ou no plugin de cache do CMS.",
    ], ""),
    (("server-response", "document-latency", "redirects"), "Reduzir o tempo de resposta do servidor e redirecionamentos", [
        "Ativar cache de página (full page cache) e CDN.",
        "Garantir que o link dos anúncios aponte para a URL final, sem cadeia de redirecionamentos (http > https > www > barra final).",
        "Avaliar plano de hospedagem e versão do PHP/Node.",
    ], ""),
    (("font",), "Otimizar carregamento de fontes", [
        "Usar font-display: swap e hospedar as fontes localmente.",
        "Pré-carregar apenas a fonte usada na primeira dobra e reduzir pesos não usados.",
    ], "@font-face { font-family: 'Fonte'; src: url('/fonts/fonte.woff2') format('woff2'); font-display: swap; }"),
    (("third-party",), "Reduzir impacto de scripts de terceiros", [
        "Listar os scripts de terceiros e remover os que não são usados.",
        "Carregar chat, heatmap e widgets após a interação do usuário ou com atraso.",
    ], ""),
    (("cache",), "Definir cache longo para arquivos estáticos", [
        "Configurar Cache-Control: max-age=31536000, immutable para CSS, JS, imagens e fontes versionados.",
    ], ""),
    (("layout-shift", "cls"), "Eliminar deslocamentos de layout (CLS)", [
        "Reservar espaço para imagens, banners, iframes e anúncios (width/height ou aspect-ratio).",
        "Evitar inserir conteúdo acima do que já foi renderizado (barras de cookie e pop-ups no topo).",
    ], ""),
    (("dom-size",), "Reduzir o tamanho do DOM", [
        "Simplificar a estrutura de page builders e remover seções ocultas no mobile que continuam no HTML.",
    ], ""),
]


def _perf_items(ps_mobile: dict, ps_desktop: dict) -> list:
    items = []
    score_m = (ps_mobile or {}).get("scores", {}).get("performance")
    score_d = (ps_desktop or {}).get("scores", {}).get("performance")
    vitals = (ps_mobile or {}).get("vitals", {})

    if isinstance(score_m, (int, float)) and score_m < 90:
        status = "vermelho" if score_m < 50 else "amarelo"
        items.append(_item(
            "Performance", status, "Elevar a nota de performance mobile",
            f"Nota mobile {score_m}/100 (desktop {score_d if score_d is not None else '-'}). "
            f"LCP {vitals.get('lcp', '-')}, FCP {vitals.get('fcp', '-')}, TBT {vitals.get('tbt', '-')}, CLS {vitals.get('cls', '-')}. "
            "A maior parte do tráfego pago chega pelo celular; página lenta aumenta a rejeição e piora a experiência da página de destino nos leilões.",
            ["Executar os itens de performance deste documento em ordem de prioridade.",
             "Testar cada entrega em pagespeed.web.dev no modo mobile, sempre na URL usada nos anúncios.",
             "Meta: LCP abaixo de 2,5 s e nota mobile acima de 80."],
            "Nota mobile ≥ 80 no PageSpeed e LCP < 2,5 s na URL de destino dos anúncios.",
            rid="perf-score"))

    seen = set()
    for opp in (ps_mobile or {}).get("opportunities", []):
        oid = (opp.get("id") or opp.get("title", "")).lower()
        guide = next((g for g in PERF_GUIDES if any(k in oid for k in g[0])), None)
        if guide:
            if guide[1] in seen:
                continue
            seen.add(guide[1])
            titulo, passos, codigo = guide[1], guide[2], guide[3]
        else:
            titulo, passos, codigo = opp.get("title", "Oportunidade de performance"), [
                opp.get("description") or "Seguir a orientação do relatório do PageSpeed para este item."], ""
            if titulo in seen:
                continue
            seen.add(titulo)
        savings = opp.get("savings_ms") or 0
        economia = f" Economia estimada: {savings / 1000:.1f} s." if savings else ""
        items.append(_item(
            "Performance", "vermelho" if savings >= 1000 else "amarelo", titulo,
            f"Apontado pelo PageSpeed mobile: \"{opp.get('title')}\".{economia}",
            passos, "Item deixa de aparecer como oportunidade no PageSpeed mobile.",
            codigo=codigo, rid=f"perf-{titulo}"))
    return items


def _tracking_items(tags: dict, forms: list, page_context: dict, is_ecommerce: bool) -> list:
    items = []
    gtm = tags.get("gtm_containers", [])
    ga4 = tags.get("ga4_properties", [])
    ads = tags.get("google_ads_ids", [])
    meta = tags.get("meta_pixel_ids", [])

    if not gtm:
        items.append(_item(
            "Tracking", "vermelho", "Instalar o Google Tag Manager",
            "Nenhum contêiner GTM encontrado no HTML. Sem GTM, cada tag nova depende de deploy e a mídia perde agilidade para configurar conversões.",
            ["Criar (ou pedir à Mestre) o contêiner GTM do site.",
             "Inserir o snippet 1 o mais alto possível dentro do <head> de todas as páginas.",
             "Inserir o snippet 2 logo após a abertura do <body>.",
             "Publicar e validar com o Tag Assistant (tagassistant.google.com)."],
            "Tag Assistant conecta ao contêiner em todas as páginas, inclusive páginas de obrigado.",
            responsavel="Dev",
            codigo="""<!-- Google Tag Manager (no <head>) -->
<script>(function(w,d,s,l,i){w[l]=w[l]||[];w[l].push({'gtm.start':
new Date().getTime(),event:'gtm.js'});var f=d.getElementsByTagName(s)[0],
j=d.createElement(s),dl=l!='dataLayer'?'&l='+l:'';j.async=true;j.src=
'https://www.googletagmanager.com/gtm.js?id='+i+dl;f.parentNode.insertBefore(j,f);
})(window,document,'script','dataLayer','GTM-XXXXXXX');</script>

<!-- Google Tag Manager (noscript, logo após <body>) -->
<noscript><iframe src="https://www.googletagmanager.com/ns.html?id=GTM-XXXXXXX"
height="0" width="0" style="display:none;visibility:hidden"></iframe></noscript>""",
            rid="trk-gtm"))
    elif len(gtm) > 1:
        items.append(_item(
            "Tracking", "vermelho", "Consolidar contêineres GTM duplicados",
            f"Mais de um contêiner GTM no site ({', '.join(gtm)}). Isso costuma duplicar eventos e conversões, inflando os números de mídia.",
            ["Definir qual contêiner é o oficial (pedir confirmação à Mestre).",
             "Migrar as tags necessárias do contêiner secundário para o oficial (Admin > Exportar/Importar contêiner).",
             "Remover o snippet do contêiner secundário do código do site."],
            "Apenas um contêiner GTM carregado; nenhuma conversão disparando em dobro no Tag Assistant.",
            responsavel="Dev + Mídia", rid="trk-gtm-dup"))

    if not ga4:
        items.append(_item(
            "Tracking", "vermelho", "Configurar o Google Analytics 4",
            "Nenhuma propriedade GA4 (G-XXXX) detectada no HTML nem no GTM publicado.",
            ["Criar a propriedade GA4 e o fluxo de dados Web.",
             "No GTM, criar a tag 'Google tag' com o ID G-XXXX disparando em All Pages (Initialization).",
             "Marcar o evento generate_lead (e purchase, no e-commerce) como evento-chave no GA4.",
             "Vincular GA4 ao Google Ads."],
            "Visitas aparecendo em Relatórios > Tempo real e evento-chave de lead registrado.",
            responsavel="Mídia / Tracking", rid="trk-ga4"))

    if not ads:
        items.append(_item(
            "Tracking", "amarelo", "Configurar conversão do Google Ads",
            "Nenhum ID de conversão do Google Ads (AW-XXXX) detectado. Se houver ou haverá campanha no Google Ads, o lance automático fica sem sinal de conversão.",
            ["No GTM, criar a tag 'Vinculador de conversões' (Conversion Linker) em All Pages.",
             "Criar a tag de conversão do Google Ads (ID e rótulo fornecidos pela Mestre) disparando no evento generate_lead.",
             "Ativar conversões otimizadas (enhanced conversions) enviando e-mail e telefone do lead pelo dataLayer."],
            "Conversão com status 'Registrando conversões' no Google Ads em até 48 h.",
            responsavel="Mídia / Tracking", rid="trk-ads"))

    if not meta:
        items.append(_item(
            "Tracking", "amarelo", "Instalar o Pixel da Meta",
            "Nenhum Pixel da Meta detectado. Campanhas de Facebook e Instagram ficam sem otimização por conversão e sem público de remarketing.",
            ["Instalar o Pixel pelo GTM (tag do modelo oficial da Meta) em All Pages com PageView.",
             "Disparar o evento padrão Lead no envio de formulário (evento generate_lead do dataLayer).",
             "Avaliar a Conversions API (CAPI) via GTM Server-side ou integração do CMS para reduzir perda por bloqueadores."],
            "Eventos PageView e Lead aparecendo no Gerenciador de Eventos da Meta.",
            responsavel="Mídia / Tracking", rid="trk-meta"))

    if forms:
        items.append(_item(
            "Tracking", "vermelho" if (any(f.get("has_thank_you_page") is False for f in forms)
                           and not any(f.get("has_thank_you_page") is True for f in forms)) else "amarelo",
            "Enviar evento generate_lead no dataLayer após envio com sucesso",
            "Todo formulário de lead precisa avisar o GTM quando o envio deu certo. Evento por clique no botão conta tentativas com erro e infla a conversão.",
            ["Disparar o push abaixo somente no callback de sucesso do formulário (ou no carregamento da página de obrigado).",
             "Usar o mesmo nome de evento em todos os formulários e diferenciar pelo parâmetro form_id.",
             "Enviar e-mail e telefone normalizados para conversões otimizadas (o GTM aplica hash)."],
            "No modo Preview do GTM, o evento generate_lead aparece uma vez por envio com sucesso e nenhuma vez em envio com erro.",
            responsavel="Dev",
            codigo="""window.dataLayer = window.dataLayer || [];
window.dataLayer.push({
  event: 'generate_lead',
  form_id: 'contato-home',
  user_data: {
    email: 'lead@exemplo.com.br',
    phone_number: '+5511999999999'
  }
});""",
            rid="trk-lead-event"))

    if (page_context or {}).get("whatsapp_links"):
        items.append(_item(
            "Tracking", "amarelo", "Rastrear cliques no WhatsApp",
            f"{page_context['whatsapp_links']} link(s) de WhatsApp na página. Sem evento, os leads que vão para o WhatsApp não contam como conversão.",
            ["No GTM, criar acionador 'Clique - Apenas links' com Click URL contendo wa.me ou api.whatsapp.com.",
             "Enviar evento GA4 'contact_whatsapp' e a conversão correspondente no Google Ads e na Meta (Contact).",
             "Se possível, incluir parâmetro de origem na mensagem pré-preenchida para cruzar com o CRM."],
            "Clique no botão de WhatsApp gera o evento contact_whatsapp no modo Preview do GTM.",
            responsavel="Mídia / Tracking", rid="trk-whatsapp"))

    if is_ecommerce:
        items.append(_item(
            "E-commerce", "vermelho", "Implementar dataLayer de e-commerce (GA4)",
            "E-commerce precisa enviar valor e itens em cada etapa do funil para que Google Ads e Meta otimizem por receita (ROAS).",
            ["Enviar os eventos view_item, add_to_cart, begin_checkout, add_payment_info e purchase no padrão GA4.",
             "Limpar o objeto ecommerce antes de cada push (dataLayer.push({ecommerce: null})).",
             "Garantir transaction_id único no purchase para evitar duplicidade.",
             "Na plataforma (VTEX, Shopify, Nuvemshop, WooCommerce), preferir o app ou integração nativa de GA4 quando existir."],
            "Relatório de compras do GA4 com receita batendo com a plataforma (diferença < 10%).",
            responsavel="Dev",
            codigo="""dataLayer.push({ ecommerce: null });
dataLayer.push({
  event: 'purchase',
  ecommerce: {
    transaction_id: 'PED-12345',
    value: 349.90,
    currency: 'BRL',
    items: [{ item_id: 'SKU-1', item_name: 'Produto', price: 349.90, quantity: 1 }]
  }
});""",
            rid="ecom-datalayer"))
    return items


def _form_label(f: dict) -> str:
    return f"#{f['id']} {f.get('tipo', '')}".strip()


def _conversion_items(forms: list) -> list:
    """
    O que importa aqui é o formulário levar a uma página de obrigado (conversão confiável).
    Não ter formulário de uma ferramenta específica (ex.: RD Station) não é problema.
    """
    items = []
    if not forms:
        items.append(_item(
            "Conversão", "sugestao", "Conferir manualmente o formulário da página",
            "Nenhum formulário de captura apareceu no HTML estático. Pode ser que a página converta por WhatsApp/telefone "
            "ou que o formulário seja carregado por JavaScript. Vale confirmar navegando.",
            ["Abrir a URL dos anúncios e localizar o ponto de conversão (formulário, WhatsApp, telefone).",
             "Se houver formulário, enviar um teste e conferir se ele leva a uma página de obrigado."],
            "Ponto de conversão identificado e testado pelo analista.",
            responsavel="Dev + Mídia", rid="conv-no-form"))
        return items

    sem_ty = [f for f in forms if f.get("has_thank_you_page") is False]
    incertos = [f for f in forms if f.get("has_thank_you_page") is None]
    passos_ty = ["Criar a página /obrigado (noindex) com mensagem de confirmação e próximo passo.",
                 "Redirecionar para ela somente após envio com sucesso (no construtor do formulário: ação após envio > redirecionar).",
                 "Usar parâmetros na URL para identificar o formulário de origem (ex.: /obrigado?form=contato)."]
    if sem_ty:
        items.append(_item(
            "Conversão", "vermelho", "Criar página de obrigado para os formulários que ficam na mesma página",
            "Formulário(s) sem redirecionamento para página de obrigado: " + ", ".join(_form_label(f) for f in sem_ty)
            + ". Sem ela, a conversão depende de evento por JavaScript e fica mais frágil, e o lead não recebe um próximo passo claro.",
            passos_ty,
            "Após envio válido, o usuário chega em /obrigado e o GTM registra a conversão uma única vez.",
            responsavel="Dev", rid="conv-ty"))
    if incertos:
        items.append(_item(
            "Conversão", "amarelo", "Confirmar a página de obrigado dos formulários externos",
            "Não foi possível confirmar pelo código se estes formulários levam a uma página de obrigado: "
            + ", ".join(_form_label(f) for f in incertos) + ". Isso só se confirma com um envio de teste.",
            ["Enviar um teste em cada formulário listado.",
             "Se o envio não redireciona, configurar na plataforma (RD Station, HubSpot etc.) o redirecionamento para /obrigado."] ,
            "Cada formulário listado leva a uma página de obrigado após o envio.",
            responsavel="Dev + Mídia", rid="conv-ty-check"))

    long_forms = [f for f in forms if (f.get("num_campos") or 0) > 6]
    if long_forms:
        items.append(_item(
            "Conversão", "amarelo", "Reduzir campos dos formulários longos",
            "Formulário(s) " + ", ".join(f"#{f['id']} ({f['num_campos']} campos)" for f in long_forms)
            + ". Cada campo a mais reduz a taxa de conversão em mídia paga.",
            ["Manter só o necessário para o primeiro contato (nome, e-mail, telefone, campo de qualificação).",
             "Mover perguntas de qualificação para a etapa seguinte (CRM ou SDR)."],
            "Formulário principal com até 5 campos.",
            responsavel="Marketing / Conteúdo", rid="conv-long"))
    return items


# Recomendações para os achados mobile (casamento por trecho da mensagem, em minúsculas)
MOBILE_GUIDES = [
    (("zoom", "user-scalable", "maximum-scale", "escalonamento"), "Liberar o zoom no celular",
     ["Remover user-scalable=no e maximum-scale=1 do meta viewport."],
     '<meta name="viewport" content="width=device-width, initial-scale=1">'),
    (("viewport",), "Ajustar o meta viewport para celular",
     ["Incluir no <head> de todas as páginas a tag abaixo, sem bloquear o zoom."],
     '<meta name="viewport" content="width=device-width, initial-scale=1">'),
    (("largura", "width", "rolagem horizontal", "tamanho correto"), "Eliminar rolagem horizontal no celular",
     ["Trocar larguras fixas em px por max-width: 100% ou unidades relativas.",
      "Envolver tabelas largas num contêiner com overflow-x: auto.",
      "Testar em 360px de largura (Chrome DevTools > modo dispositivo)."],
     "img, iframe, video { max-width: 100%; height: auto; }\n.tabela-wrap { overflow-x: auto; }"),
    (("alvos de toque", "área de toque", "tap target", "touch target", "tap-target", "target-size"), "Aumentar a área de toque de botões e links",
     ["Garantir área mínima de 48x48px em botões, links e ícones clicáveis.",
      "Deixar pelo menos 8px de espaço entre alvos vizinhos (menus, rodapé, redes sociais)."],
     "a.btn, button { min-height: 48px; padding: 12px 20px; }"),
    (("fonte", "font", "legíve"), "Aumentar o tamanho do texto no celular",
     ["Usar no mínimo 16px no corpo do texto e nos campos de formulário (abaixo disso o iOS dá zoom ao focar o campo)."],
     "body, input, select, textarea { font-size: 16px; }"),
    (("contraste",), "Melhorar o contraste de textos e botões",
     ["Ajustar as cores apontadas para contraste mínimo de 4,5:1 (texto) e 3:1 (texto grande e ícones).",
      "Conferir com o Lighthouse ou webaim.org/resources/contrastchecker."], ""),
    (("teclado",), "Usar o tipo de campo correto no formulário",
     ["Campos de e-mail com type=\"email\"; telefone com type=\"tel\" (ou inputmode=\"tel\").",
      "Incluir autocomplete=\"name\", \"email\" e \"tel\" para o celular sugerir os dados salvos."],
     '<input type="email" name="email" autocomplete="email">\n<input type="tel" name="telefone" autocomplete="tel">'),
    (("tel:", "whatsapp", "ligar"), "Facilitar o contato com um toque",
     ["Transformar telefones em links tel: e incluir botão de WhatsApp fixo no celular.",
      "Rastrear os cliques no GTM (ver item de tracking do WhatsApp)."],
     '<a href="tel:+5511999999999">(11) 99999-9999</a>\n<a href="https://wa.me/5511999999999?text=Olá">WhatsApp</a>'),
    (("autocomplete",), "Ativar autocomplete nos campos",
     ["Incluir autocomplete=\"name\", \"email\" e \"tel\" nos campos do formulário."], ""),
    (("rótulo", "label", "etiqueta", "nome acessível", "distinguível", "accessible name"), "Rotular campos e botões",
     ["Associar <label> a cada campo e dar texto (ou aria-label) a botões e links com ícone."], ""),
    (("mais de 5 campos",), "Encurtar o formulário no celular",
     ["Manter no celular só nome, telefone/WhatsApp e e-mail.",
      "Mover perguntas de qualificação para depois do primeiro contato."], ""),
    (("pop-up", "intersticial"), "Revisar pop-ups no celular",
     ["Evitar pop-up que cubra a tela inteira ao abrir a página no celular.",
      "Preferir banner discreto ou abertura após rolagem/intenção de saída."], ""),
]


def _mobile_items(mobile_issues: list) -> list:
    items, seen = [], set()
    sev_status = {"critico": "vermelho", "aviso": "amarelo", "sugestao": "sugestao"}
    for sev, msg in mobile_issues or []:
        low = msg.lower()
        guide = next((g for g in MOBILE_GUIDES if any(k in low for k in g[0])), None)
        titulo, passos, codigo = (guide[1], guide[2], guide[3]) if guide else (
            "Corrigir ponto de usabilidade no celular", ["Ajustar o elemento apontado e validar no celular."], "")
        status = sev_status.get(sev, "amarelo")
        if titulo in seen:
            # Mesmo tipo de problema vindo de duas fontes: mantém o mais grave e junta a descrição
            prev = next(i for i in items if i["titulo"] == titulo)
            prev["problema"] += " " + msg
            if STATUS_ORDER.get(status, 9) < STATUS_ORDER.get(prev["status"], 9):
                prev["status"] = status
            continue
        seen.add(titulo)
        items.append(_item("Mobile", status, titulo, msg, passos,
                           "Problema não aparece mais no PageSpeed mobile nem no teste em celular real.",
                           codigo=codigo, rid=f"mob-{titulo}"))
    return items


USABILITY_GUIDES = {
    "title": ("amarelo", "Definir tag <title> descritiva",
              ["Incluir <title> único por página com o serviço e a marca (até 60 caracteres)."], ""),
    "https": ("vermelho", "Forçar HTTPS",
              ["Instalar certificado SSL e redirecionar (301) todo tráfego http para https."], ""),
    "meta description": ("amarelo", "Escrever meta description",
                         ["Incluir meta description com a proposta de valor (até 155 caracteres)."],
                         '<meta name="description" content="...">'),
    "h1": ("sugestao", "Ajustar H1 da página",
           ["Manter um único H1 por página, com a oferta principal."], ""),
    "alt": ("sugestao", "Preencher atributo alt das imagens",
            ["Descrever o conteúdo de cada imagem informativa; imagens decorativas usam alt=\"\"."], ""),
    "favicon": ("sugestao", "Declarar favicon",
                ["Incluir <link rel=\"icon\"> no <head>."], '<link rel="icon" href="/favicon.svg" type="image/svg+xml">'),
}


def _usability_items(usability_issues: list) -> list:
    items = []
    for _sev, msg in usability_issues or []:
        low = msg.lower()
        key = next((k for k in USABILITY_GUIDES if k in low), None)
        if not key:
            continue
        status, titulo, passos, codigo = USABILITY_GUIDES[key]
        items.append(_item("Usabilidade", status, titulo, msg, passos,
                           "Problema não aparece mais em nova auditoria.", codigo=codigo, rid=f"ux-{key}"))
    return items


def _links_items(broken_links: list) -> list:
    if not broken_links:
        return []
    lista = "\n".join(f"{b.get('status')} · {b.get('url')}" for b in broken_links)
    return [_item(
        "Links", "vermelho", "Corrigir links quebrados",
        f"{len(broken_links)} link(s) interno(s) retornando erro. Anúncios ou sitelinks apontando para página com erro são reprovados pelo Google Ads.",
        ["Corrigir o href ou criar redirecionamento 301 para a página equivalente.",
         "Conferir se algum desses endereços é usado em anúncio, sitelink ou e-mail."],
        "Todos os links abaixo retornam 200 (ou 301 para página válida).",
        codigo=lista, rid="links-broken")]


def build_dev_recommendations(pagespeed_mobile: dict, pagespeed_desktop: dict, tags: dict,
                              forms_data: dict, usability_issues: list, broken_links: list = None,
                              page_context: dict = None, is_ecommerce: bool = False,
                              mobile_issues: list = None) -> list:
    forms = (forms_data or {}).get("forms", [])
    items = []
    items += _tracking_items(tags or {}, forms, page_context or {}, is_ecommerce)
    items += _conversion_items(forms)
    items += _perf_items(pagespeed_mobile, pagespeed_desktop)
    items += _links_items(broken_links or [])
    items += _mobile_items(mobile_issues)
    items += _usability_items(usability_issues)

    items.sort(key=lambda i: STATUS_ORDER.get(i["status"], 9))
    return items


def visual_items(visual_recs: list) -> list:
    """Sugestões visuais/CRO marcadas pelo analista para o Dev viram itens 'sugestao' do plano técnico."""
    out = []
    for v in visual_recs or []:
        if not (v.get("titulo") or "").strip():
            continue
        it = _item("Visual / CRO", "sugestao", v["titulo"].strip(), (v.get("descricao") or "").strip(),
                   [], "", responsavel="Marketing / Conteúdo", rid=f"vis-{v['titulo']}"[:80])
        out.append(it)
    return out
