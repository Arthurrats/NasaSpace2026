# Dados e metodologia da prevIA

Esta página descreve os cálculos em uso na plataforma. O [PDF Modelo de Média Histórica Sazonal](Modelo_Media_Historica_Sazonal_PrevIA.pdf) registra uma proposta metodológica que prevê deduplicação, calibração entre sensores e previsão por média plurianual. A implementação atual combina as detecções dos sensores sob um contrato comum. As observações e as projeções são retornadas por endpoints distintos.

## Acervo e unidade de análise

O acervo atual contém 24 Parquet de 2025, com partições MODIS e VIIRS JPSS-1 para doze países. Os nomes seguem `modis_2025_Brazil.parquet` e `viirs-jpss1_2025_Brazil.parquet` nas pastas `modis/` e `viirs/`. A API conserva a associação ao país do arquivo e posiciona os pontos pelas coordenadas do registro. Há registros com país e coordenadas incompatíveis. O Dashboard aplica a caixa sul-americana `-84,-57,-31,15`, em ordem oeste, sul, leste e norte. As consultas de atividade e previsão usam essa caixa, intersectada com o recorte geográfico informado.

Cada linha representa uma detecção de satélite. Um incêndio pode gerar várias detecções no mesmo sensor ou em ambos. A aplicação atual não deduplica incêndios entre sensores, não calibra as escalas de confiança e não recebe notificações oficiais. Por isso, o campo de incêndios notificados é nulo. A soma de FRP reúne medições válidas de potência radiativa em MW. Datas e horários de aquisição são tratados em UTC. Um dia com zero detecções registradas pode ter lacunas de observação.

## Calendário e comparação histórica

- A média diária do calendário divide a contagem mensal pelos dias do mês. No Dashboard a média usa somente os dias com registros.
- Um dia fica acima do padrão quando tem pelo menos dois focos e supera o percentil 90 dos 28 dias anteriores. O início da série precisa acumular pelo menos 14 dias anteriores para classificar.
- Até três meses com as maiores médias diárias positivas recebem a indicação de período crítico. A escala do calendário usa o pico de cada mês como referência e separa zero das quatro faixas de intensidade.
- A comparação plurianual usa a média dos totais do mesmo mês em pelo menos dois anos anteriores com as partições exigidas pelo filtro de país e sensor. A diferença é o total observado menos a média. A diferença percentual usa a média como denominador e fica indisponível quando ela é zero. A disponibilidade de arquivos indica o acervo encontrado e não garante cobertura diária completa.

## Modelos de previsão

- **Holt-Winters aditivo.** Ajusta nível, tendência amortecida e sazonalidade semanal aos 182 dias finais do ano. Os coeficientes de suavização são selecionados por uma busca em grade que minimiza o erro quadrático das estimativas de um passo na janela de treino.
- **Média por dia da semana.** Estima cada dia pela média das últimas quatro ocorrências do mesmo dia da semana. Usa os 28 dias finais como janela de treino.
- **Sazonal semanal.** Repete os sete últimos valores observados para os dias correspondentes da semana. Serve como referência para os demais modelos diários.
- **Regressão linear sazonal.** Ajusta aos 84 dias finais uma tendência linear comum e um intercepto para cada dia da semana. Estimativas abaixo de zero recebem o valor zero.
- **Sazonal gênuo anual.** Usa o total observado no mesmo mês do ano de referência para estimar o mês do ciclo seguinte. Com o acervo atual, usa 2025 para estimar 2026.

Os modelos diários usam uma série em UTC com zero nos dias sem detecções registradas. Cada modelo é ajustado novamente em até 56 origens retrospectivas com o mesmo horizonte solicitado. Cada ajuste usa apenas dados anteriores à origem. O cálculo do erro absoluto médio usa as estimativas inteiras devolvidas pelo modelo. Os limites empíricos somam à estimativa os percentis 10 e 90 dos resíduos por horizonte, incluem a estimativa central e têm piso zero.

As estimativas representam contagens exploratórias de detecções por satélite.

O [contrato da API](API.md) detalha os campos devolvidos. O [README principal](../README.md) descreve os fluxos de uso.
