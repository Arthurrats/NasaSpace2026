# Servidor MCP do PrevIA

O MCP expõe ferramentas de consulta ao acervo de focos de calor dos sensores MODIS e VIIRS. O acervo distribuído com o PrevIA cobre 12 países da América do Sul em 2025. As contagens representam detecções de satélite. O MCP usa a [API Flask](API.md) para compartilhar os filtros, cálculos e cache da plataforma. O Flask monta os Parquet em modo somente leitura, e o MCP usa `GET` para todas as operações no acervo.

## Estrutura do código

```text
mcp_server/
├── Dockerfile
├── requirements.txt
└── previa_mcp/
    ├── server.py               # FastMCP, rotas HTTP e registro das ferramentas
    ├── chat.py                 # Entrada para consultas pelo terminal
    ├── index_archive.py        # Entrada do serviço rag-index
    ├── ollama.py               # Cliente HTTP compartilhado do Ollama
    ├── assistant/
    │   ├── api.py              # Validação da requisição e resposta JSON ou NDJSON
    │   ├── activity.py         # Eventos de execução enviados ao cliente
    │   ├── pipeline.py         # Orquestração de conversa, dados e visualizações
    │   ├── planning.py         # Plano de etapas, recortes e dependências entre consultas
    │   ├── intent.py           # Intenção da pergunta e panoramas regionais
    │   ├── query_plan.py       # Planejamento de consultas e perguntas de seguimento
    │   ├── query_types.py      # Parâmetros estruturados e contexto de conversa
    │   ├── presentation.py     # Validação do texto e das visualizações escolhidos pelo modelo
    │   ├── retrieval.py        # Filtros semânticos e validação das citações
    │   └── validation.py       # Validação da solicitação antes de conectar aos serviços
    ├── data/
    │   ├── client.py           # Adaptador GET para a API Flask
    │   ├── filters.py          # Tipos de filtros compartilhados
    │   ├── calendar.py         # Meses e intervalos usados nas consultas e no índice
    │   ├── observations.py     # Filtros, lotes de registros, indicadores e gráficos
    │   └── tools.py            # Ferramentas de consulta estruturada
    └── rag/
        ├── index.py            # Embeddings, busca e acesso ao Qdrant
        ├── indexer.py          # Geração e publicação do índice semântico
        └── tools.py            # Ferramenta MCP de busca no acervo
```

Um cliente MCP chama `/mcp` diretamente. A página **Assistente** chama `/api/assistant` pelo frontend. A pipeline combina o histórico e os filtros da requisição, chama as ferramentas MCP quando precisa consultar dados e usa o Ollama para conversar ou sintetizar respostas. Para adicionar uma consulta, declare os filtros em `data/filters.py` quando houver campos reutilizáveis, use o adaptador de `data/client.py` e registre a função em `server.py` com as anotações de leitura. Para busca semântica, use a integração de `rag/`.

## Execução e configuração

Com o Docker em execução, rode o Compose na raiz do projeto.

```powershell
docker compose up -d --build
docker compose ps -a ollama-init rag-index
```

Para subir a pilha de dados e IA sem o frontend, use `docker compose up -d --build redis rag-index`. O serviço `ollama-init` verifica os modelos no contêiner do Ollama e baixa os que faltarem antes de liberar o MCP. `rag-index` prepara ou reaproveita o índice. Nos dois serviços de inicialização, `Exited (0)` indica conclusão. O primeiro download usa internet. O volume `ollama_models` guarda os modelos e `qdrant_data` guarda o índice.

| Endereço padrão | Uso |
| --- | --- |
| `http://127.0.0.1:8000/mcp` | Transporte MCP Streamable HTTP. Configure este endereço no cliente MCP. |
| `http://127.0.0.1:8000/health` | `GET` de saúde do processo MCP. |
| `http://127.0.0.1:8000/api/assistant` | `POST` da API do assistente. O frontend também encaminha esta rota. |
| `http://127.0.0.1:11435` | API local do Ollama. |
| `http://127.0.0.1:8080/#/assistente` | Página do assistente após entrar na sessão demonstrativa. |

Os valores abaixo podem ser definidos no `.env` da raiz. Depois de trocar um modelo, execute novamente `docker compose up -d --build`. Os modelos baixados continuam disponíveis no volume para uso posterior.

| Variável | Padrão | Uso |
| --- | --- | --- |
| `PORT_MCP` | `8000` | Porta do MCP publicada na máquina. |
| `PORT_OLLAMA` | `11435` | Porta do Ollama publicada na máquina. |
| `PORT_FRONTEND` | `8080` | Porta do frontend publicada na máquina. |
| `OLLAMA_MODEL` | `qwen2.5:1.5b` | Modelo direto com suporte a chamadas de ferramentas. |
| `OLLAMA_THINK_MODEL` | `qwen3:1.7b` | Modelo do modo **Pensar**, com suporte a raciocínio e chamadas de ferramentas no Ollama. |
| `OLLAMA_EMBED_MODEL` | `qwen3-embedding:0.6b` | Modelo de embeddings do acervo. |

O Compose define `PREVIA_BACKEND_URL`, `PREVIA_OLLAMA_URL` e `PREVIA_QDRANT_URL` na rede interna. Ao executar o servidor fora do Compose com `python -m previa_mcp.server`, ajuste essas variáveis para os serviços disponíveis. `MCP_HOST` e `MCP_PORT` configuram a escuta do servidor. `PREVIA_MCP_URL` pode sobrescrever o endereço do MCP usado pela pipeline.

## Ferramentas de leitura

| Ferramenta | Filtros e resultado | Fonte |
| --- | --- | --- |
| `listar_paises` | IDs, nomes e códigos ISO dos países. | `GET /api/countries` |
| `listar_estados` | Siglas das unidades federativas brasileiras e ano do acervo. | `GET /api/states` |
| `validar_solicitacao` | Verifica a solicitação em texto e, quando fornecido, o `recorte`. Retorna `allowed` e o motivo da recusa, quando houver. | Validação local e catálogos |
| `filtrar_deteccoes` | Confere e normaliza `recorte`. Retorna `filters` para reutilizar nas consultas. | `GET /api/states` e `GET /api/countries` |
| `requisitar_deteccoes` | Retorna até 200 registros por chamada, em lotes internos de até 50. Continue com `pagination.next_offset`. | `GET /api/fires` |
| `calcular_indicadores` | Retorna contagem, FRP acumulada em MW, dia de pico e agrupamento opcional por `group_by` para o recorte completo. | `GET /api/summary` |
| `preparar_grafico` | Prepara pontos de uma série por `period` ou barras por `group_by`, com a unidade e a métrica `detections` ou `frp_mw`. | `GET /api/summary` |
| `consultar_deteccoes` | Recorte observado e paginação. Retorna data, coordenadas, sensor, satélite e potência radiativa do fogo (FRP) em MW. | `GET /api/fires` |
| `resumir_deteccoes` | Recorte observado e `group_by` opcional. Retorna total, FRP e dia de pico. | `GET /api/summary` |
| `consultar_serie` | Recorte observado, `period` e paginação. Retorna a série diária, semanal ou mensal. | `GET /api/summary` |
| `consultar_frp` | `recorte` opcional. Retorna distribuição, potência acumulada e faixas em MW. | `GET /api/summary` |
| `comparar_recortes` | Objetos `primeiro` e `segundo`. Retorna os mesmos indicadores para os dois recortes. | `GET /api/summary` |
| `consultar_setores` | País específico, sensor, datas, área, turno e FRP mínima. Retorna indicadores dos nove setores do país. | `GET /api/summary` |
| `analisar_atividade` | País, sensor, ano e área. Retorna totais mensais, picos e meses críticos. | `GET /api/activity` |
| `listar_modelos_previsao` | Métodos de previsão, frequências e horizontes disponíveis. | `GET /api/forecast/models` |
| `consultar_previsao` | País, sensor, ano, área, `model` e `horizon`. Retorna projeção exploratória e histórico de referência. | `GET /api/forecast` |
| `buscar_no_acervo` | `query` e filtros opcionais `country`, `sensor`, `year`, `month` e `limit`. Retorna trechos por similaridade e links para as fontes. | Índice Qdrant com fontes em `GET /api/activity` |

Um recorte observado aceita `country`, `state`, `sensor`, `start_date`, `end_date`, `bbox`, `daynight` e `min_frp_mw`. Use IDs como `brasil`, UFs como `CE` e sensores `modis`, `viirs` ou `all`. As datas em `AAAA-MM-DD` são inclusivas. A caixa `bbox` usa `oeste,sul,leste,norte` em graus, e o turno aceita `day` ou `night`.

As novas ferramentas aceitam esses filtros em `recorte` e preenchem as datas omitidas com o intervalo disponível. Para continuar uma listagem, mantenha o recorte e passe `pagination.next_offset` como `offset`. O valor `null` indica o fim. Os indicadores e gráficos usam os agregados de todo o recorte. `preparar_grafico` retorna até 366 pontos por chamada, o suficiente para uma série diária de um ano. Barras de FRP aceitam agrupamento por país ou sensor. As ferramentas `consultar_deteccoes` e `consultar_serie` também aceitam `offset` e `limit` entre `1` e `25`.

Uma chamada a `calcular_indicadores` pode agrupar por sensor no Ceará em fevereiro de 2025.

```json
{
  "recorte": {
    "country": "brasil",
    "state": "CE",
    "start_date": "2025-02-01",
    "end_date": "2025-02-28"
  },
  "group_by": "sensor"
}
```

O comando abaixo retorna em JSON as consultas executadas pela pipeline, incluindo ferramentas, parâmetros e dados.

```powershell
docker compose exec mcp python -m previa_mcp.chat "Mostre a série mensal de detecções VIIRS no Brasil em 2025."
```

## API e interface do assistente

Envie `Content-Type: application/json` para `POST /api/assistant`. `messages` tem de uma a dez mensagens com `role` igual a `user` ou `assistant`, cada uma com `content` de até 1.600 caracteres. A última é a pergunta do usuário.

```json
{
  "messages": [{"role": "user", "content": "Como está o Ceará?"}],
  "mode": "auto",
  "think": false
}
```

`mode: "auto"` conversa e consulta o acervo quando necessário. `mode: "chat"` envia a conversa diretamente ao modelo. `think` escolhe o modelo de raciocínio para os dois casos. O servidor identifica os filtros na pergunta e em `context`, que carrega o recorte da consulta anterior. “Como está o Ceará?” abre um panorama histórico com o contorno estadual do IBGE. Para perguntas sobre a situação de hoje, a resposta indica o alcance temporal do acervo.

O JSON de saída contém `message`, `queries`, `views`, `sources`, `events`, `model` e `thinking`. Com `Accept: application/x-ndjson`, cada linha é um evento JSON.

| `type` | Conteúdo |
| --- | --- |
| `activity` | `event` com etapa, descrição, tempo em milissegundos e, quando disponíveis, ferramenta, filtros e operações do plano. |
| `delta` | `text` com um trecho de resposta gerado pelo modelo. |
| `result` | `result` com a resposta completa. Encerra o fluxo. |
| `error` | `error.message` com a falha da execução. Encerra o fluxo. |

Falhas de execução retornam `503` ou `504` no formato JSON comum. No NDJSON, confira o último evento, pois a falha pode ocorrer após o início da resposta. `GET /health` confirma que o processo responde. Para verificar a consulta completa, chame `listar_paises` ou execute o exemplo acima.

Na interface, escreva o recorte na conversa, como em “Mostre um gráfico mensal de detecções MODIS no Ceará em 2025”. Uma consulta pode ser seguida de “E no Chile?”, “E com VIIRS?”, “E em março?” ou “Próxima página”. O modelo escolhe texto, uma visualização ou ambos. O servidor valida essa escolha e o navegador monta gráficos, tabelas ou indicadores Svelte com os dados da consulta. O painel **Atividade da consulta** mostra as etapas e os parâmetros aplicados. O navegador salva histórico, títulos e conversas fixadas.

Antes de conectar aos serviços, o assistente valida o texto e detecta padrões conhecidos de tentativa de sobrescrever instruções ou acessar recursos privados. Cada ferramenta de dados valida seu próprio recorte e usa apenas rotas de leitura configuradas pelo servidor. Para contagens, registros, séries e comparações com recortes reconhecidos, a aplicação executa as etapas diretamente. O Ollama pode propor etapas na análise exploratória e ajudar a apresentar os resultados. Quando ele fica indisponível após a consulta, a interface apresenta os dados recuperados.

“Faça um ranking de detecções por país e mostre a evolução mensal do líder” consulta o ranking antes de buscar a série do país retornado. Ao comparar dois recortes com períodos alinhados, as séries aparecem no mesmo gráfico. Rankings mostram até cinco categorias por padrão e identificam o total de categorias. O `context` retornado pelo servidor identifica o recorte a reutilizar em perguntas de seguimento quando ele é inequívoco.

Quando o usuário pergunta pelos pontos de incêndio e informa o local ou o período na mensagem seguinte, o assistente reaproveita o pedido anterior. A resposta “do Brasil entre setembro e outubro” consulta de 1º de setembro a 31 de outubro do ano do acervo. O servidor monta a tabela e a contagem da consulta de pontos e usa o ano do acervo quando o usuário omite o ano.

## RAG e manutenção do índice

O indexador lê o manifesto em `GET /api/archive` e consulta `GET /api/activity` para gerar um resumo anual e um por mês por partição de país e sensor. O Ollama transforma os textos em embeddings e o Qdrant guarda os vetores e metadados em `qdrant_data`. Os totais de FRP dos resumos são aproximados porque somam valores diários arredondados.

O indexador valida a revisão do acervo e a contagem de documentos antes de trocar o alias `previa_acervo`. A mesma revisão com o mesmo modelo reaproveita a coleção. Se a revisão ou o modelo divergir, a busca semântica sinaliza `stale` e as ferramentas GET continuam atendendo às consultas estruturadas. Peça uma busca no acervo na conversa para ver os trechos em **Fontes do acervo**. Os links abrem a consulta original e uma única fonte pode servir de recorte para uma pergunta de seguimento.

Com os serviços em execução, reindexe depois de atualizar os Parquet ou alterar o modelo de embeddings. Após trocar o modelo, reaplique o Compose primeiro para baixar o modelo e atualizar o servidor.

```powershell
docker compose run --rm --no-deps rag-index
docker compose logs --tail 30 mcp ollama-init rag-index
```

Se a busca devolver `not_ready`, verifique se o indexador concluiu. Para `stale`, execute a reindexação. Para `unavailable`, confira a conexão MCP com Qdrant e Ollama. Para `disabled` em uma execução local, confira `PREVIA_QDRANT_URL`.
