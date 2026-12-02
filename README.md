# Análise técnica do site para mídia · Mestre

Ferramenta interna para o setup de projetos de mídia paga. Audita a página de destino
(PageSpeed mobile e desktop, tags de rastreamento, formulários, experiência mobile, usabilidade e links),
faz por último um olhar geral sobre a página em busca de melhorias visuais para a conversão,
gera um parecer com IA (Gemini), passa pela **revisão do analista** e entrega dois documentos:

| Documento | Para quem | Formato |
|---|---|---|
| **Relatório do cliente** | Cliente e gestor | Deck 16:9 em HTML, exporta PDF pelo navegador |
| **Plano técnico para o Dev** (opcional) | Time técnico do cliente | Documento A4 em HTML com passo a passo, código de referência e critério de aceite |

A identidade visual segue o [Design System da Mestre](https://design-system.agenciamestre.com/):
Outfit, tinta e papel, raio zero, logos oficiais em SVG (pasta `marca/`).

## Classificação

| Status | Cor | Quando |
|---|---|---|
| Atenção imediata | Vermelho | Impacta veiculação, rastreamento ou custo dos anúncios |
| Médio prazo | Amarelo | Oportunidade clara, sem bloquear a campanha |
| Sugestão | Cinza | Melhoria opcional, sem impacto direto nos anúncios (inclui as recomendações visuais) |
| Ok | Verde | Sem ação necessária |

## O que a auditoria verifica

- **Formulários:** qualquer formulário de captura (HTML, Elementor, Contact Form 7, Gravity, WPForms, RD Station,
  HubSpot, Typeform, Google Forms e outros). Busca, login e carrinho são ignorados. O único ponto de alerta é o
  formulário **sem página de obrigado**: "Não" quando o envio comprovadamente fica na mesma página, "A confirmar"
  quando o redirecionamento depende do servidor ou da plataforma (só um envio de teste mostra). Não ter RD Station
  (ou outra ferramenta específica) não é problema.
- **Mobile:** o PageSpeed abre a página num celular emulado; dessa execução saem o print da primeira tela e as
  auditorias de uso (zoom bloqueado, conteúdo mais largo que a tela, alvos de toque, contraste, rótulos). A leitura
  do HTML soma teclado certo nos campos, clique para ligar/WhatsApp, larguras fixas, autocomplete e pop-ups.
- **Oportunidades visuais (por último):** o Gemini recebe os prints mobile e desktop e a estrutura da página e sugere
  melhorias de primeira dobra, CTA, formulário, prova social e hierarquia. Saem como sugestão, editáveis pelo analista.
  Sem chave do Gemini, vêm sugestões básicas pela estrutura da página.

## Fluxo no app

1. **Auditoria.** Preencha URL, cliente, analista responsável, se é e-commerce e se quer o documento Dev.
2. **Revisão do analista.** Tudo é editável antes de fechar:
   - **Incluir no relatório:** cada categoria tem essa chave. Desligue a que não faz sentido para o site (ex.: Conversão,
     quando não há formulário): ela sai do relatório do cliente (slide e card do resumo), as recomendações dela saem do
     plano Dev e a numeração se ajusta;
   - pareceres da IA (resumo executivo, performance, tracking, conversão, mobile) e o status de cada pilar;
   - prints de tela na nota de cada pilar e em cada apontamento (PNG, JPG ou WebP; reduzidos para até 1600px);
   - oportunidades visuais (sugestões), com a opção de enviar ao Dev;
   - nota do analista por pilar (aparece em destaque no slide);
   - apontamentos adicionais, para o que a ferramenta não mapeou (cada um vira um card com os prints; marque "Enviar ao Dev" para entrar no plano técnico);
   - considerações finais;
   - na aba **Visão Dev**: resumo técnico e cada recomendação (incluir ou não, prioridade, responsável, passos, código, critério de aceite) e recomendações manuais.
3. **Fechar análise.** Gera os HTMLs, mostra a prévia e libera o download. Depois disso, qualquer edição na revisão
   atualiza o relatório e a prévia na hora.

## Chaves de API (obrigatório configurar)

As chaves **não ficam no código**. Configure em *Settings → Secrets* no Streamlit Cloud
(ou em `.streamlit/secrets.toml` local, que está no `.gitignore`). Modelo em `.streamlit/secrets.toml.example`:

```toml
PAGESPEED_API_KEY = "sua-chave-do-pagespeed"
GEMINI_API_KEY = "sua-chave-do-gemini"
```

- **PageSpeed:** Google Cloud Console → APIs e serviços → Biblioteca → "PageSpeed Insights API" → Ativar → Credenciais → Chave de API.
  Sem chave, a cota pública esgota rápido (erro 429).
- **Gemini:** [aistudio.google.com/apikey](https://aistudio.google.com/apikey). Sem chave, o app funciona e os pareceres vêm em branco para o analista escrever.
- Opcional: `GEMINI_MODELS = "gemini-3.5-flash,gemini-2.5-flash"` para trocar a ordem de modelos.

Restrinja cada chave no Google Cloud à API que ela usa.

## Rodar localmente

```bash
pip install -r requirements.txt
```

```bash
streamlit run app.py
```

## Linha de comando (sem revisão do analista)

```bash
python site_audit.py --url https://www.sitedocliente.com.br --cliente "Cliente" --analista "Seu nome" --dev
```

Gera `analise-site-midia-<cliente>.html` e, com `--dev`, `plano-tecnico-dev-<cliente>.html`.
Use `--ecommerce` para incluir o checklist e o dataLayer de e-commerce.

## Deploy (Streamlit Cloud)

Repositório no GitHub → [share.streamlit.io](https://share.streamlit.io) → New app → arquivo principal `app.py`
→ configure os Secrets acima. Também roda em Render ou Railway com
`streamlit run app.py --server.port $PORT`.

## Estrutura

| Arquivo | Papel |
|---|---|
| `app.py` | Interface Streamlit (auditoria, revisão, fechamento) |
| `analyzer.py` | Coleta técnica: PageSpeed, HTML, tags, formulários, mobile, usabilidade, links |
| `ai_analyst.py` | Pareceres com Gemini (rascunho para o analista) e análise visual final com os prints |
| `recommendations.py` | Regras que transformam achados em recomendações de implementação |
| `report_html.py` | Relatório do cliente (deck) e plano técnico (Dev) |
| `brand.py` | Tokens, CSS e logos do design system |
| `marca/` | Logos oficiais da Mestre em SVG |

## Limitações

- Sites com proteção anti-bot (Cloudflare etc.) podem bloquear o download do HTML: tags e formulários
  ficam vazios e o app avisa. O PageSpeed continua funcionando.
- Formulários e tags carregados só por JavaScript (SPAs sem SSR, gerenciadores diferentes do GTM) podem
  não ser detectados. Confira com o Tag Assistant e registre nos apontamentos do analista.
- A análise mobile usa o celular emulado do Lighthouse (via PageSpeed): se o PageSpeed falhar, ficam só os achados do HTML.
- O fluxo de compra do e-commerce não é testado automaticamente (checklist manual no relatório).
- Design, oferta e copy continuam exigindo o olhar do analista: use as notas e os apontamentos.
