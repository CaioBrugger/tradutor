# Plano de Implementação — Sistema de Tradução DOCX

**Versão:** 1.0
**Data:** 2026-03-20

---

## Stack

- **Python 3.10+**
- `python-docx` — leitura e escrita de .docx
- `langdetect` — detecção de idioma local (offline)
- `requests` — chamadas à OpenRouter API
- `Flask` — servidor web para interface de progresso
- `python-dotenv` — variáveis de ambiente
- `threading` — processamento em background

---

## Estrutura de Arquivos

```
Tradutor/
├── .env                        # Chave da API e configurações
├── PRD.md
├── IMPLEMENTATION_PLAN.md
├── requirements.txt
├── main.py                     # Ponto de entrada — inicia servidor e aceita arquivo
├── translator/
│   ├── __init__.py
│   ├── detector.py             # Detecção de idioma (langdetect)
│   ├── docx_processor.py       # Leitura, escrita e navegação do .docx
│   ├── formatter.py            # Marcação de runs com tags e reconstrução
│   ├── api_client.py           # Comunicação com OpenRouter
│   ├── checkpoint.py           # Leitura/escrita do .progress.json
│   └── engine.py               # Orquestrador principal do processo
├── web/
│   ├── server.py               # Flask app com rotas de progresso
│   └── static/
│       └── index.html          # Interface web (HTML + CSS + JS)
└── logs/
    └── .gitkeep
```

---

## Fase 1 — Fundação (Core Engine)

### 1.1 Setup do projeto

**Arquivo:** `requirements.txt`
```
python-docx
langdetect
requests
flask
flask-cors
python-dotenv
```

**Arquivo:** `.env`
```
OPENROUTER_API_KEY=sk-or-v1-...
MODEL=google/gemini-2.0-flash-exp:free
BLOCK_SIZE=400
PORT=5000
```

---

### 1.2 `translator/detector.py` — Detecção de idioma

**Responsabilidade:** Recebe uma string e retorna `True` se for português.

```python
from langdetect import detect, LangDetectException

def is_portuguese(text: str) -> bool:
    """
    Retorna True se o texto for detectado como português.
    Textos muito curtos ou sem letras são ignorados (retorna False).
    """
    cleaned = text.strip()
    # Ignora textos muito curtos ou sem conteúdo textual relevante
    if len(cleaned) < 10 or not any(c.isalpha() for c in cleaned):
        return False
    try:
        return detect(cleaned) == 'pt'
    except LangDetectException:
        return False
```

**Notas:**
- `langdetect` é probabilístico — pode falhar em textos muito curtos
- O threshold de 10 chars evita falsos positivos em abreviações e números
- Não faz chamada de rede — funciona 100% offline

---

### 1.3 `translator/formatter.py` — Marcação e reconstrução de runs

**Responsabilidade:** Converter runs de um parágrafo em texto com tags e reconstruir após tradução.

**Estratégia:**
```
Parágrafo: [run1: "O senhor "] [run2(bold): "disse"] [run3: " ao povo:"]
↓ marcar
"[R1]O senhor [/R1][R2]disse[/R2][R3] ao povo:[/R3]"
↓ traduzir
"[R1]The Lord [/R1][R2]said[/R2][R3] to the people:[/R3]"
↓ reconstruir
[run1: "The Lord "] [run2(bold): "said"] [run3: " to the people:"]
```

**Funções principais:**
- `mark_runs(runs) -> str` — gera texto com tags
- `reconstruct_runs(original_runs, translated_tagged_text) -> None` — aplica texto traduzido preservando formatação
- `fallback_reconstruct(original_runs, translated_text) -> None` — fallback sem tags (formata tudo como o primeiro run)

**Tratamento de falhas de tags:**
- Se a IA corromper as tags, detectar via regex
- Usar `fallback_reconstruct` — coloca todo o texto no primeiro run com sua formatação

---

### 1.4 `translator/api_client.py` — OpenRouter API

**Responsabilidade:** Enviar texto para tradução e retornar resultado.

**Prompt do sistema:**
```
Você é um tradutor profissional. Traduza o texto abaixo de português para {idioma}.
Regras OBRIGATÓRIAS:
1. Mantenha todas as tags [R1][/R1], [R2][/R2], etc. exatamente como estão
2. Traduza APENAS o conteúdo dentro das tags
3. Não adicione explicações, comentários ou texto extra
4. Preserve pontuação e estrutura
5. Retorne APENAS o texto traduzido com as tags, nada mais
```

**Configuração:**
- Endpoint: `https://openrouter.ai/api/v1/chat/completions`
- Modelo: configurável via `.env`
- Retry: até 3 tentativas com backoff exponencial (2s, 4s, 8s)
- Timeout: 60s por requisição

---

### 1.5 `translator/checkpoint.py` — Sistema de checkpoint

**Estrutura do `.progress.json`:**
```json
{
  "file_path": "C:/path/to/LOGOS_1 - Josué_EN.docx",
  "target_language": "en",
  "total_paragraphs": 4823,
  "last_processed_index": 1240,
  "translated_count": 892,
  "skipped_count": 348,
  "started_at": "2026-03-20T10:00:00",
  "last_updated": "2026-03-20T10:45:32"
}
```

**Funções:**
- `save(data: dict, file_path: str)` — salva checkpoint
- `load(file_path: str) -> dict | None` — carrega se existir
- `delete(file_path: str)` — remove ao concluir

---

### 1.6 `translator/docx_processor.py` — Processamento do .docx

**Responsabilidade:** Iterar por todos os elementos de texto do documento.

**Elementos a processar (em ordem):**
1. Parágrafos do body principal
2. Parágrafos dentro de tabelas (células)
3. Cabeçalhos (`header`)
4. Rodapés (`footer`)
5. Caixas de texto (`text boxes`) via shapes

**Coleta de todos os parágrafos:**
```python
def collect_all_paragraphs(doc) -> list[Paragraph]:
    """
    Retorna lista flat de todos os parágrafos do documento
    incluindo body, tabelas, headers e footers.
    """
```

**Processamento em blocos:**
```python
def get_blocks(paragraphs, block_size_words=400) -> list[list[int]]:
    """
    Agrupa índices de parágrafos em blocos de ~block_size_words palavras.
    Retorna lista de blocos, cada bloco sendo lista de índices.
    """
```

---

### 1.7 `translator/engine.py` — Orquestrador

**Responsabilidade:** Coordenar todo o processo.

**Fluxo:**
```python
def run(file_path: str, progress_callback: callable):
    # 1. Detectar idioma de destino pelo nome do arquivo
    target_lang = detect_target_language(file_path)  # lê sufixo _EN/_ES/_DE/_FR

    # 2. Abrir documento
    doc = Document(file_path)

    # 3. Coletar todos os parágrafos
    paragraphs = collect_all_paragraphs(doc)

    # 4. Verificar checkpoint
    checkpoint = load_checkpoint(file_path)
    start_index = checkpoint['last_processed_index'] + 1 if checkpoint else 0

    # 5. Processar blocos
    for block in get_blocks(paragraphs[start_index:], BLOCK_SIZE):
        for para_index in block:
            para = paragraphs[para_index]
            text = para.text

            if not is_portuguese(text):
                # Ignora — não é português
                continue

            tagged = mark_runs(para.runs)
            translated = translate(tagged, target_lang)  # chama api_client
            reconstruct_runs(para.runs, translated)

        # Salvar após cada bloco
        doc.save(file_path)
        save_checkpoint(file_path, para_index, stats)
        progress_callback(para_index, len(paragraphs), stats)

    # 6. Finalizar
    delete_checkpoint(file_path)
```

---

## Fase 2 — Interface Web

### 2.1 `web/server.py` — Flask App

**Rotas:**

| Método | Rota | Descrição |
|--------|------|-----------|
| `GET` | `/` | Serve a interface web |
| `POST` | `/start` | Inicia tradução (recebe path do arquivo) |
| `GET` | `/status` | Retorna JSON com estado atual do progresso |
| `POST` | `/stop` | Interrompe o processo (salva checkpoint antes) |

**Estado global (em memória):**
```python
state = {
    "status": "idle",          # idle | running | done | error
    "file": "",
    "progress": 0,             # 0-100
    "current": 0,
    "total": 0,
    "translated": 0,
    "skipped": 0,
    "eta_seconds": 0,
    "log": [],                 # últimas 20 linhas de log
    "error": ""
}
```

**Thread de tradução:**
- A tradução roda em `threading.Thread(daemon=True)`
- Atualiza o `state` global com progresso
- O frontend faz polling em `/status` a cada 2s

---

### 2.2 `web/static/index.html` — Interface

**Layout:**
```
┌─────────────────────────────────────────┐
│  🔄 Tradutor de Documentos              │
├─────────────────────────────────────────┤
│  Arquivo: LOGOS_1 - Josué_EN.docx       │
│  Idioma de destino: Inglês              │
│                                         │
│  [████████████░░░░░░░░] 62%             │
│  1.240 / 2.000 parágrafos               │
│  Traduzidos: 892 | Ignorados: 348       │
│  Tempo restante: ~18 min                │
│                                         │
│  ┌─────────────────────────────────┐    │
│  │ Log                             │    │
│  │ [10:45:32] Bloco 12/50 salvo    │    │
│  │ [10:45:30] Traduzindo §1240...  │    │
│  │ [10:45:28] §1238 ignorado (HE)  │    │
│  └─────────────────────────────────┘    │
│                                         │
│  [Selecionar Arquivo]  [Parar]          │
└─────────────────────────────────────────┘
```

**Comportamento:**
- Polling automático a cada 2s via `fetch('/status')`
- Campo de input para path do arquivo (ou drag & drop)
- Botão "Parar" envia POST `/stop` e salva checkpoint
- Ao concluir, exibe mensagem de sucesso

---

## Fase 3 — `main.py` (Ponto de Entrada)

```python
# Inicia o servidor Flask e abre o navegador automaticamente
if __name__ == '__main__':
    import webbrowser, threading
    threading.Timer(1.0, lambda: webbrowser.open('http://localhost:5000')).start()
    app.run(host='0.0.0.0', port=PORT, debug=False)
```

Rodar com: `python main.py`

---

## Ordem de Implementação

| # | Tarefa | Arquivo | Prioridade |
|---|--------|---------|------------|
| 1 | Setup e dependências | `requirements.txt`, `.env` | Alta |
| 2 | Detecção de idioma | `detector.py` | Alta |
| 3 | Marcação de runs | `formatter.py` | Alta |
| 4 | Cliente da API | `api_client.py` | Alta |
| 5 | Checkpoint | `checkpoint.py` | Alta |
| 6 | Processador .docx | `docx_processor.py` | Alta |
| 7 | Engine principal | `engine.py` | Alta |
| 8 | Servidor Flask | `web/server.py` | Média |
| 9 | Interface web | `web/static/index.html` | Média |
| 10 | Ponto de entrada | `main.py` | Média |
| 11 | Testes com arquivo real | — | Alta |
| 12 | Ajustes de prompt | `api_client.py` | Média |

---

## Riscos e Mitigações

| Risco | Probabilidade | Mitigação |
|-------|--------------|-----------|
| IA corrompe tags de formatação | Média | Fallback automático para reconstrução sem tags |
| Rate limit do OpenRouter | Alta (docs grandes) | Sleep automático entre blocos + retry com backoff |
| `langdetect` falha em texto hebraico misturado | Média | Threshold mínimo de caracteres + fallback "não traduz" |
| Arquivo .docx aberto no Word durante tradução | Alta | Detectar `PermissionError` e avisar usuário |
| Modelo gratuito sai do ar | Baixa | Modelo configurável via `.env` para troca rápida |

---

## Próximos Passos

1. Confirmar PRD e este plano
2. Implementar na ordem da tabela acima
3. Testar com um documento pequeno (10-20 páginas)
4. Testar com documento grande (500+ páginas)
5. Ajustar prompt e parâmetros conforme qualidade da tradução
