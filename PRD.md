# PRD — Sistema de Tradução de Documentos DOCX

**Versão:** 1.0
**Data:** 2026-03-20
**Status:** Em discussão

---

## 1. Visão Geral

Sistema interno de tradução de documentos `.docx` do português para inglês, espanhol, alemão ou francês. O idioma de destino é determinado pelo sufixo no nome do arquivo (`_EN`, `_ES`, `_DE`, `_FR`). O sistema processa o documento em blocos (simulando páginas), salva o progresso incrementalmente no próprio arquivo, e oferece uma interface web simples para acompanhar o progresso.

---

## 2. Objetivos

- Traduzir documentos `.docx` preservando **100% da formatação original** (fontes, cores, negrito, itálico, highlights, tabelas, cabeçalhos, rodapés)
- Traduzir **apenas trechos em português** — hebraico, latim, inglês já traduzido e qualquer outro idioma são ignorados
- Garantir **resiliência a falhas**: se o processo travar, retoma exatamente de onde parou
- Manter **custo zero** usando modelos gratuitos via OpenRouter
- Oferecer **interface web mínima** para acompanhar o progresso em tempo real

---

## 3. Fora do Escopo

- Suporte a outros formatos (PDF, PPTX, XLSX, etc.)
- Tradução de outros idiomas que não português
- Edição manual do conteúdo traduzido pela interface
- Autenticação/controle de acesso (uso interno)
- Processamento de múltiplos arquivos simultaneamente

---

## 4. Usuários

Uso interno. Usuário único ou pequena equipe técnica que opera o sistema via interface web local.

---

## 5. Requisitos Funcionais

### 5.1 Detecção de Idioma de Destino
- O sistema lê o sufixo do nome do arquivo para determinar o idioma de destino:
  - `_EN` → inglês
  - `_ES` → espanhol
  - `_DE` → alemão
  - `_FR` → francês
- Se o sufixo não for reconhecido, o sistema exibe erro e não processa o arquivo

### 5.2 Detecção de Idioma de Origem
- Cada parágrafo/bloco de texto é analisado com `langdetect` antes de ser enviado para tradução
- **Apenas parágrafos detectados como português (`pt`) são traduzidos**
- Parágrafos em outros idiomas (hebraico, inglês, espanhol, latim, etc.) são **mantidos intactos**
- Parágrafos com texto muito curto (< 3 palavras) ou apenas números/símbolos são ignorados

### 5.3 Tradução
- Tradução realizada via **OpenRouter API** usando modelo gratuito (padrão: `google/gemini-2.0-flash-exp:free`)
- O prompt instrui o modelo a:
  - Traduzir apenas o conteúdo em português
  - Manter marcadores de formatação intactos (ver 5.4)
  - Não adicionar explicações ou texto extra
  - Preservar pontuação, parágrafos e estrutura

### 5.4 Preservação de Formatação
- O documento é processado no nível de **runs** (menor unidade de formatação do `.docx`)
- Para cada parágrafo português, os runs são marcados com tags antes da tradução:
  ```
  [R1]texto normal[/R1][R2]texto em negrito[/R2][R3]mais texto[/R3]
  ```
- A IA retorna o texto traduzido mantendo as tags
- O sistema reconstrói os runs com o texto traduzido e a formatação original de cada run
- Elementos preservados: fonte, tamanho, negrito, itálico, sublinhado, cor, highlight, espaçamento
- Elementos estruturais preservados: tabelas, cabeçalhos, rodapés, caixas de texto, listas

### 5.5 Processamento em Blocos com Checkpoint
- O documento é processado em blocos de aproximadamente **300-500 palavras** (simulando 1 página)
- Após cada bloco traduzido, o arquivo `.docx` é salvo imediatamente
- Um arquivo de checkpoint é mantido em paralelo:
  ```
  LOGOS_1 - Josué_EN.progress.json
  ```
  Contendo: índice do último parágrafo processado, total de parágrafos, timestamp, estatísticas
- Se o processo for interrompido e reiniciado, ele lê o checkpoint e retoma de onde parou
- O checkpoint é deletado automaticamente ao final da tradução

### 5.6 Interface Web
- Servidor local acessível em `http://localhost:5000`
- Exibe:
  - Nome do arquivo sendo processado
  - Barra de progresso (% de parágrafos processados)
  - Estimativa de tempo restante
  - Número de parágrafos traduzidos vs ignorados
  - Log das últimas ações em tempo real
  - Status: `Aguardando`, `Processando`, `Concluído`, `Erro`
- Atualização automática a cada 2 segundos (polling)
- O processo de tradução roda em background — fechar o navegador não interrompe

### 5.7 Configuração
- Arquivo `.env` na raiz do projeto com:
  - `OPENROUTER_API_KEY` — chave da API
  - `MODEL` — modelo a usar (padrão: `google/gemini-2.0-flash-exp:free`)
  - `BLOCK_SIZE` — palavras por bloco (padrão: `400`)
  - `PORT` — porta do servidor web (padrão: `5000`)

---

## 6. Requisitos Não-Funcionais

| Requisito | Meta |
|-----------|------|
| Custo | Zero (modelos gratuitos via OpenRouter) |
| Formatação | 100% preservada |
| Resiliência | Retoma do ponto exato após qualquer falha |
| Velocidade | Limitada pelo rate limit da API (~15 req/min) |
| Plataforma | Windows 10/11, Python 3.10+ |
| Dependências externas | OpenRouter API |

---

## 7. Fluxo Principal

```
Usuário arrasta/seleciona arquivo .docx
        ↓
Sistema lê sufixo do nome → detecta idioma de destino
        ↓
Verifica checkpoint existente → retoma ou começa do zero
        ↓
Para cada bloco de parágrafos:
    ├── langdetect → é português?
    │       ├── Não → mantém intacto, avança
    │       └── Sim → marca runs com tags → envia para OpenRouter
    │                       ↓
    │               Recebe tradução com tags
    │                       ↓
    │               Reconstrói runs com formatação original
    ↓
    Salva arquivo .docx
    Atualiza checkpoint
    Atualiza interface web
        ↓
Fim → deleta checkpoint → exibe "Concluído"
```

---

## 8. Tratamento de Erros

| Situação | Comportamento |
|----------|---------------|
| API retorna erro | Tenta novamente até 3x com backoff exponencial |
| Tags de formatação corrompidas pela IA | Fallback: substitui texto sem tags, mantém formatação do primeiro run |
| Arquivo em uso (aberto no Word) | Exibe aviso e aguarda usuário fechar |
| Sufixo não reconhecido | Exibe erro claro na interface |
| langdetect falha em parágrafo | Ignora parágrafo (não traduz, não falha) |

---

## 9. Tecnologias

| Componente | Tecnologia |
|-----------|------------|
| Manipulação .docx | `python-docx` |
| Detecção de idioma | `langdetect` |
| Tradução | OpenRouter API (HTTP) |
| Servidor web | `Flask` + `Flask-CORS` |
| Frontend | HTML + CSS + JS vanilla (sem frameworks) |
| Configuração | `python-dotenv` |
| Concorrência | `threading` (tradução em background) |

---

## 10. Critérios de Aceite

- [ ] Documento traduzido tem formatação idêntica ao original ao abrir no Word
- [ ] Trechos em hebraico e outros idiomas não-português permanecem intactos
- [ ] Trechos já traduzidos (de tentativas anteriores) não são re-traduzidos
- [ ] Interromper e reiniciar o processo retoma do ponto correto
- [ ] Interface web atualiza em tempo real sem precisar recarregar
- [ ] Processo continua rodando ao fechar o navegador
