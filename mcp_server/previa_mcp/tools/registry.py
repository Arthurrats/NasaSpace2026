"""Catálogo MCP. Cada entrada aponta para o arquivo com o mesmo nome."""

from .analisar_atividade import analisar_atividade
from .buscar_no_acervo import buscar_no_acervo
from .calcular_indicadores import calcular_indicadores
from .comparar_multiplos_recortes import comparar_multiplos_recortes
from .pontos_maior_frp import pontos_maior_frp
from .comparar_recortes import comparar_recortes
from .consultar_deteccoes import consultar_deteccoes
from .consultar_frp import consultar_frp
from .consultar_previsao import consultar_previsao
from .consultar_serie import consultar_serie
from .consultar_setores import consultar_setores
from .contar_por_hora_utc import contar_por_hora_utc
from .contar_por_intensidade import contar_por_intensidade
from .contar_por_pais import contar_por_pais
from .contar_por_satelite import contar_por_satelite
from .contar_por_sensor import contar_por_sensor
from .contar_por_turno import contar_por_turno
from .desvio_padrao_deteccoes import desvio_padrao_deteccoes
from .estatisticas_deteccoes import estatisticas_deteccoes
from .filtrar_deteccoes import filtrar_deteccoes
from .intervalos_ativos import intervalos_ativos
from .listar_estados import listar_estados
from .listar_modelos_previsao import listar_modelos_previsao
from .listar_paises import listar_paises
from .maximo_deteccoes import maximo_deteccoes
from .media_deteccoes import media_deteccoes
from .media_movel_deteccoes import media_movel_deteccoes
from .mediana_deteccoes import mediana_deteccoes
from .minimo_deteccoes import minimo_deteccoes
from .preparar_grafico import preparar_grafico
from .requisitar_deteccoes import requisitar_deteccoes
from .resumir_deteccoes import resumir_deteccoes
from .serie_diaria_deteccoes import serie_diaria_deteccoes
from .serie_mensal_deteccoes import serie_mensal_deteccoes
from .serie_semanal_deteccoes import serie_semanal_deteccoes
from .validar_solicitacao import validar_solicitacao

TOOLS = (
    analisar_atividade,
    buscar_no_acervo,
    calcular_indicadores,
    comparar_multiplos_recortes,
    comparar_recortes,
    consultar_deteccoes,
    consultar_frp,
    consultar_previsao,
    consultar_serie,
    consultar_setores,
    contar_por_hora_utc,
    contar_por_intensidade,
    contar_por_pais,
    contar_por_satelite,
    contar_por_sensor,
    contar_por_turno,
    desvio_padrao_deteccoes,
    estatisticas_deteccoes,
    filtrar_deteccoes,
    intervalos_ativos,
    listar_estados,
    listar_modelos_previsao,
    listar_paises,
    maximo_deteccoes,
    media_deteccoes,
    media_movel_deteccoes,
    mediana_deteccoes,
    minimo_deteccoes,
    pontos_maior_frp,
    preparar_grafico,
    requisitar_deteccoes,
    resumir_deteccoes,
    serie_diaria_deteccoes,
    serie_mensal_deteccoes,
    serie_semanal_deteccoes,
    validar_solicitacao,
)
