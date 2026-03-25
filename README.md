# Tradutor de Documentos Word

Traduz documentos `.docx` do português para inglês, espanhol, alemão ou francês — **preservando 100% da formatação original** e usando modelos de IA gratuitos via [OpenRouter](https://openrouter.ai).

![Python](https://img.shields.io/badge/Python-3.10%2B-blue) ![Flask](https://img.shields.io/badge/Flask-web%20interface-lightgrey) ![OpenRouter](https://img.shields.io/badge/OpenRouter-API-purple)

---

## Funcionalidades

- **Detecção automática de idioma** — traduz apenas parágrafos em português; trechos em hebraico, latim, inglês ou outros idiomas são mantidos intactos
- **Preservação total de formatação** — fontes, cores, negrito, itálico, sublinhado, highlights, tabelas, cabeçalhos, rodapés e caixas de texto
- **Retomada após falhas** — sistema de checkpoint salva o progresso; se o processo parar, retoma exatamente de onde parou
- **Processamento em lotes** — selecione uma pasta inteira com múltiplos `.docx`
- **Interface web** — acompanhe o progresso em tempo real com barra de progresso, ETA e log detalhado
- **Gratuito** — usa modelos de IA gratuitos (padrão: `google/gemini-2.0-flash-lite-001`)

---

## Pré-requisitos

- Python 3.10+
- Chave de API gratuita do [OpenRouter](https://openrouter.ai)

---

## Instalação

```bash
git clone https://github.com/seu-usuario/tradutor.git
cd tradutor
pip install -r requirements.txt
```

Configure o arquivo `.env`:

```env
OPENROUTER_API_KEY=sk-or-v1-...   # Sua chave do OpenRouter
MODEL=google/gemini-2.0-flash-lite-001
BLOCK_SIZE=400
PORT=5000
```

---

## Como usar

```bash
python main.py
```

O servidor inicia em `http://localhost:5000` e o navegador abre automaticamente.

1. Clique em **Arquivo** para selecionar um `.docx` ou em **Pasta** para processar vários de uma vez
2. O arquivo deve ter sufixo indicando o idioma de destino: `_EN`, `_ES`, `_DE` ou `_FR`
   *(ex: `relatorio_EN.docx` → traduz para inglês)*
3. Clique em **Iniciar Tradução**
4. Acompanhe o progresso. Se precisar parar, clique em **Pausar** — o checkpoint é salvo e você pode retomar depois

---

## Estrutura do projeto

```
tradutor/
├── main.py                  # Ponto de entrada
├── .env                     # Configuração (não versionado)
├── requirements.txt
│
├── translator/
│   ├── detector.py          # Detecção de idioma (lingua)
│   ├── formatter.py         # Marcação e reconstrução de runs
│   ├── api_client.py        # Cliente OpenRouter com retry
│   ├── checkpoint.py        # Persistência de progresso
│   ├── docx_processor.py    # Leitura de parágrafos do .docx
│   └── engine.py            # Orquestrador principal
│
└── web/
    ├── server.py             # Servidor Flask
    └── static/
        └── index.html        # Interface (HTML + CSS + JS)
```

---

## Como funciona

```
Arquivo .docx selecionado
        ↓
Sufixo detectado (_EN/_ES/_DE/_FR) → idioma de destino
        ↓
Checkpoint verificado → retoma ou começa do zero
        ↓
Para cada bloco de parágrafos (~400 palavras):
    ├── É português? (lingua, confiança ≥ 50%)
    │       Não → ignora
    │       Sim → marca runs com tags [R1]...[/R1]
    ├── Envia bloco para a API com prompt de tradução
    ├── Reconstrói runs com texto traduzido + formatação original
    ├── Salva .docx incrementalmente
    └── Atualiza checkpoint e progresso
        ↓
Concluído → checkpoint deletado
```

---

## Idiomas suportados

| Sufixo | Idioma de destino |
|--------|-------------------|
| `_EN`  | Inglês            |
| `_ES`  | Espanhol          |
| `_DE`  | Alemão            |
| `_FR`  | Francês           |

---

## Observações

- Apenas arquivos `.docx` são suportados (não PDF, PPTX ou XLSX)
- A tradução é sempre **do português** para os idiomas acima
- Em drives de sincronização (Google Drive, OneDrive), o arquivo é copiado para uma pasta temporária antes de ser processado, evitando conflitos
- O retry automático trata erros de rate limit (429) e timeouts da API
