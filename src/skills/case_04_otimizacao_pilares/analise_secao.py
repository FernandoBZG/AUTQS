"""
Análise da seção de cada lance de pilar: esforços x capacidade, sub/hiperdimensionamento,
nova seção sugerida e esbeltez (equivalente à flecha das vigas).

Usa FNd, Mxd e Myd do LISPIL.LST (esforços de cálculo, já com 2a ordem e gama_n) e o modelo
de flexo-compressão de capacidade.py. No pilar-parede e no lance pelo método geral o LISPIL não
traz esforços: usa todos os casos do PARTEPL.LST e fica com o que exige mais armadura. As seções sugeridas são ESTIMATIVAS: os esforços são
mantidos constantes e a esbeltez é reescalada pelas dimensões. Reprocessar no TQS para confirmar.
"""
from typing import Any, Dict, List, Optional

from src.skills.case_04_otimizacao_pilares import capacidade as cap

FYK_MPA = 500.0

TAXA_MAX_PCT = cap.TAXA_MAX_PCT       # 4%: acima disso a seção não atende
TAXA_NO_LIMITE_PCT = 2.5              # congestionamento de armadura
TAXA_ALVO_SUB_PCT = 2.5               # seção nova para subdimensionada
TAXA_ALVO_ALIVIO_PCT = 2.0            # seção nova para aliviar armadura pesada
UTIL_NO_LIMITE = 0.85
UTIL_HIPER = 0.85                     # interação com As,min na seção reduzida

LAMBDA_ESBELTO = 90.0                 # acima: método rigoroso / 2a ordem relevante
LAMBDA_FLUENCIA = 140.0               # NBR 6118 15.8.4: considerar fluência
LAMBDA_MAX = 200.0                    # NBR 6118 15.8.1: limite absoluto

B_MIN_CM = 19.0
AREA_MIN_CM2 = 360.0                  # NBR 6118 13.2.3
PASSO_CM = 5.0
H_MAX_CM = 150.0
B_MAX_CM = 60.0
ECONOMIA_MIN_PCT = 10.0               # só vale sugerir redução com ao menos isso de concreto
UTIL_MIN_HIPER = 0.50                 # interação com As,min na seção atual: capacidade >= 2x a demanda
REDUCAO_MAX_DIM = 0.25                # nenhuma dimensão cai mais que 25% (esforços do pórtico se redistribuem)
TOL_MINIMA = 1.03                     # As,nec do TQS até 3% acima de As,min conta como "mínima governa"


def resumo_esbeltez(lance: Any) -> str:
    lbd = lance.lambda_max
    if not lbd:
        return ""
    lim = lance.lambda_lim
    partes = [f"lambda={lbd:.0f}"]
    if lim:
        partes.append(f"lambda1={lim:.0f} (razao {lbd / lim:.2f})")
    if lim and lbd <= lim:
        faixa = "2a ordem local dispensavel (lambda <= lambda1)"
    elif lbd <= LAMBDA_ESBELTO:
        faixa = "pilar medianamente esbelto: 2a ordem local pelo metodo simplificado"
    elif lbd <= LAMBDA_FLUENCIA:
        faixa = "esbelto: exige curvatura/rigidez kappa ou metodo geral"
    elif lbd <= LAMBDA_MAX:
        faixa = "muito esbelto: considerar fluencia (lambda > 140)"
    else:
        faixa = "fora do limite da norma (lambda > 200)"
    partes.append(faixa)
    if lance.metodo_2ord:
        partes.append(f"2a ordem: {lance.metodo_2ord}")
    return "; ".join(partes)


def _d_linha(lance: Any) -> float:
    return (lance.cobrimento_cm or 2.5) + (lance.estribo_bitola_mm or 5.0) / 10.0 + (lance.bitola_mm or 10.0) / 20.0


def _opcao(rotulo: str, b: float, h: float, as_nec: float, lance: Any, lam: float) -> Dict[str, Any]:
    ac = b * h
    return {
        "rotulo": rotulo,
        "b_cm": b,
        "h_cm": h,
        "as_nec_cm2": round(as_nec, 1),
        "taxa_pct": round(100.0 * as_nec / ac, 2),
        "lambda": round(lam, 0),
        "variacao_concreto_pct": round(100.0 * (ac / lance.area_cm2 - 1.0), 0),
    }


def _lambda_novo(lance: Any, b: float, h: float) -> float:
    if not lance.lambda_max:
        return 0.0
    return lance.lambda_max * max(lance.b_cm / b, lance.h_cm / h)


def _reduzir(lance: Any, largura_fixa: bool) -> List[Dict[str, Any]]:
    """Menor seção em que a armadura mínima ainda resiste com folga (interação <= 0,85)."""
    fck = lance.fck_mpa or 30.0
    dl = _d_linha(lance)
    mx, my = lance.mxd_tf_cm or 0.0, lance.myd_tf_cm or 0.0

    def passa(b: float, h: float) -> bool:
        if b * h < AREA_MIN_CM2 or b < 14.0 or h < 14.0:
            return False
        if b < lance.b_cm * (1 - REDUCAO_MAX_DIM) - 1e-6 and b < B_MIN_CM - 1e-6:
            return False
        if h < lance.h_cm * (1 - REDUCAO_MAX_DIM) - 1e-6:
            return False
        if lance.lambda_max and _lambda_novo(lance, b, h) > LAMBDA_ESBELTO:
            return False
        a_min = cap.as_minima(lance.fnd_tf, b * h, FYK_MPA, lance.as_min_pct)
        return cap.indice_interacao(lance.fnd_tf, mx, my, b, h, a_min, fck, FYK_MPA, dl) <= UTIL_HIPER

    saidas: List[Dict[str, Any]] = []
    larguras = [(lance.b_cm, "mantem largura, reduz altura")]
    if not largura_fixa and lance.b_cm > B_MIN_CM:
        larguras.append((B_MIN_CM, f"largura {B_MIN_CM:.0f} cm, reduz altura"))
    for b, rotulo in larguras:
        melhor = None
        h = lance.h_cm - PASSO_CM if b == lance.b_cm else lance.h_cm
        while h >= 14.0 and passa(b, h):
            melhor = h
            h -= PASSO_CM
        if melhor is not None and (1.0 - b * melhor / lance.area_cm2) * 100.0 >= ECONOMIA_MIN_PCT:
            a_min = cap.as_minima(lance.fnd_tf, b * melhor, FYK_MPA, lance.as_min_pct)
            saidas.append(_opcao(rotulo, b, melhor, a_min, lance, _lambda_novo(lance, b, melhor)))
    return saidas


def _reforcar(lance: Any, largura_fixa: bool, taxa_alvo: float, lambda_alvo: Optional[float]) -> List[Dict[str, Any]]:
    """Menores seções, crescendo h (largura mantida) ou b (altura mantida), com taxa <= alvo."""
    fck = lance.fck_mpa or 30.0
    dl = _d_linha(lance)
    mx, my = lance.mxd_tf_cm or 0.0, lance.myd_tf_cm or 0.0

    def avalia(b: float, h: float) -> Optional[float]:
        if lambda_alvo and _lambda_novo(lance, b, h) > lambda_alvo:
            return None
        a = cap.armadura_necessaria(lance.fnd_tf, mx, my, b, h, fck, FYK_MPA, dl, taxa_min_pct=lance.as_min_pct)
        if a is None or 100.0 * a / (b * h) > taxa_alvo:
            return None
        return a

    saidas: List[Dict[str, Any]] = []
    h = lance.h_cm + PASSO_CM
    while h <= H_MAX_CM:
        a = avalia(lance.b_cm, h)
        if a is not None:
            saidas.append(_opcao("mantem largura, aumenta altura", lance.b_cm, h, a, lance, _lambda_novo(lance, lance.b_cm, h)))
            break
        h += PASSO_CM
    if not largura_fixa:
        b = lance.b_cm + PASSO_CM
        while b <= B_MAX_CM:
            a = avalia(b, lance.h_cm)
            if a is not None:
                saidas.append(_opcao("mantem altura, aumenta largura", b, lance.h_cm, a, lance, _lambda_novo(lance, b, lance.h_cm)))
                break
            b += PASSO_CM
    return saidas


def texto_opcoes(opcoes: List[Dict[str, Any]]) -> str:
    return "; ".join(
        f"{o['b_cm']:.0f}x{o['h_cm']:.0f} cm ({o['rotulo']}; As~{o['as_nec_cm2']:.1f} cm2 = {o['taxa_pct']:.2f}%, "
        f"lambda~{o['lambda']:.0f}, concreto {o['variacao_concreto_pct']:+.0f}%)"
        for o in opcoes
    )


def escolher_caso_governante(lance: Any) -> None:
    """
    Lance com vários casos de esforços (PARTEPL.LST) e sem FNd do LISPIL: adota como FNd/Mxd/Myd
    o caso de compressão que exige mais armadura no modelo (desempate pela interação com As,min).
    Os pontos oblíquos da envoltória de momento mínimo (COMB 0 com Mx e My ao mesmo tempo) ficam
    de fora: são pontos de uma elipse e a interação linear do modelo os superestimaria; os pontos
    nos eixos da mesma envoltória continuam valendo. Sem caso comprimido, adota o mais tracionado.
    """
    casos = getattr(lance, "casos_esforcos", None)
    if lance.fnd_tf is not None or not casos:
        return
    fck = lance.fck_mpa or 30.0
    dl = _d_linha(lance)
    b, h = lance.b_cm, lance.h_cm
    validos = [c for c in casos if not (c[3] == 0 and abs(c[1]) > 1e-9 and abs(c[2]) > 1e-9)]
    comprimidos = [c for c in validos if c[0] > 0]
    if not comprimidos:
        escolhido = min(casos, key=lambda c: c[0])
    else:
        def demanda(c):
            a = cap.armadura_necessaria(c[0], c[1], c[2], b, h, fck, FYK_MPA, dl, taxa_min_pct=lance.as_min_pct)
            a_min = cap.as_minima(c[0], b * h, FYK_MPA, lance.as_min_pct)
            util = cap.indice_interacao(c[0], c[1], c[2], b, h, a_min, fck, FYK_MPA, dl)
            return (float("inf") if a is None else a, util)
        escolhido = max(comprimidos, key=demanda)
    lance.fnd_tf, lance.mxd_tf_cm, lance.myd_tf_cm, lance.comb_governante = escolhido


def analisar_lance(lance: Any, largura_fixa: bool = False) -> None:
    """Preenche os campos de análise de seção do lance (modifica o objeto)."""
    lance.resumo_esbeltez = resumo_esbeltez(lance)
    if lance.status != "NAO_DIMENSIONADO":
        escolher_caso_governante(lance)
    lance.motivos_secao = []
    lance.secoes_sugeridas = []

    if lance.status == "NAO_DIMENSIONADO":
        lance.classificacao_secao = "SUBDIMENSIONADA"
        lance.motivos_secao = [lance.motivo_critico or "lance nao dimensionado pelo TQS"]
        if lance.b_sugerido_cm and lance.h_sugerido_cm:
            lance.secoes_sugeridas = [{
                "rotulo": "heuristica (o LISPIL nao traz esforcos de lance nao dimensionado)",
                "b_cm": lance.b_sugerido_cm, "h_cm": lance.h_sugerido_cm,
                "as_nec_cm2": 0.0, "taxa_pct": 0.0, "lambda": 0.0,
                "variacao_concreto_pct": round(100.0 * (lance.b_sugerido_cm * lance.h_sugerido_cm / lance.area_cm2 - 1.0), 0),
            }]
        return

    if lance.fnd_tf is not None and lance.fnd_tf < 0:
        # pilar tracionado: o modelo de capacidade só cobre compressão; o TQS já dimensionou
        lance.classificacao_secao = "NO_LIMITE"
        lance.motivos_secao = [
            f"pilar tracionado (FNd = {lance.fnd_tf:.1f} tf): modelo cobre so compressao; "
            "conferir fissuracao, ancoragem e fundacao a tracao"
        ]
        taxa_efet = lance.taxa_armadura_pct or 0.0
        if taxa_efet > TAXA_MAX_PCT:
            # na tracao a armadura nao cai com a secao: aumentar a secao so baixa a taxa
            lance.classificacao_secao = "SUBDIMENSIONADA"
            area_alvo = 100.0 * (lance.as_efet_cm2 or 0.0) / TAXA_NO_LIMITE_PCT
            lance.motivos_secao.insert(0, f"taxa adotada {taxa_efet:.1f}% > {TAXA_MAX_PCT:.0f}% "
                                          f"(para <= {TAXA_NO_LIMITE_PCT}% precisa Ac >= {area_alvo:.0f} cm2)")
        return

    if lance.fnd_tf is None or lance.fnd_tf <= 0:
        # sem esforcos de compressao (LISPIL/PARTEPL): aproveita a classificacao por taxa e ni
        mapa = {"SUPERDIMENSIONADO": "HIPERDIMENSIONADA", "HIPER_ARMADO": "NO_LIMITE", "ESBELTO": "NO_LIMITE"}
        lance.classificacao_secao = mapa.get(lance.classificacao, "SEM_DADOS")
        if lance.classificacao_secao != "SEM_DADOS":
            lance.motivos_secao = [(lance.motivo_critico or lance.classificacao) + " (sem esforcos no LISPIL)"]
            if lance.b_sugerido_cm and lance.h_sugerido_cm:
                lance.secoes_sugeridas = [{
                    "rotulo": "heuristica por taxa e nu",
                    "b_cm": lance.b_sugerido_cm, "h_cm": lance.h_sugerido_cm,
                    "as_nec_cm2": 0.0, "taxa_pct": lance.taxa_projetada_pct or 0.0, "lambda": 0.0,
                    "variacao_concreto_pct": round(100.0 * (lance.b_sugerido_cm * lance.h_sugerido_cm / lance.area_cm2 - 1.0), 0),
                }]
        return

    fck = lance.fck_mpa or 30.0
    dl = _d_linha(lance)
    mx, my = lance.mxd_tf_cm or 0.0, lance.myd_tf_cm or 0.0
    ac = lance.b_cm * lance.h_cm

    as_nec = cap.armadura_necessaria(lance.fnd_tf, mx, my, lance.b_cm, lance.h_cm, fck, FYK_MPA, dl,
                                     taxa_min_pct=lance.as_min_pct)
    a_min = cap.as_minima(lance.fnd_tf, ac, FYK_MPA, lance.as_min_pct)
    lance.as_nec_modelo_cm2 = round(as_nec, 2) if as_nec is not None else None
    lance.taxa_nec_pct = round(100.0 * as_nec / ac, 2) if as_nec is not None else None
    # o As,nec do TQS e a referencia; o modelo (interacao linear) e conservador na flexao obliqua
    as_ref = lance.as_nec_cm2 if lance.as_nec_cm2 else as_nec
    lance.governa_minima = as_ref is not None and as_ref <= a_min * TOL_MINIMA
    taxa_ref = 100.0 * as_ref / ac if as_ref is not None else None

    if lance.as_efet_cm2:
        lance.util_interacao = round(cap.indice_interacao(
            lance.fnd_tf, mx, my, lance.b_cm, lance.h_cm, lance.as_efet_cm2, fck, FYK_MPA, dl,
            lance.nb_h, lance.nb_b), 3)

    taxa_efet = lance.taxa_armadura_pct or 0.0
    lbd = lance.lambda_max or 0.0
    motivos: List[str] = []
    if as_nec is None:
        motivos.append("nem 8% de armadura resiste aos esforcos")
    elif taxa_ref is not None and taxa_ref > TAXA_MAX_PCT:
        motivos.append(f"taxa necessaria {taxa_ref:.1f}% > {TAXA_MAX_PCT:.0f}%")
    if taxa_efet > TAXA_MAX_PCT:
        motivos.append(f"taxa adotada {taxa_efet:.1f}% > {TAXA_MAX_PCT:.0f}%")
    if lbd > LAMBDA_MAX:
        motivos.append(f"lambda = {lbd:.0f} > {LAMBDA_MAX:.0f}")

    if motivos:
        lance.classificacao_secao = "SUBDIMENSIONADA"
        lance.motivos_secao = motivos
        alvo_lambda = LAMBDA_FLUENCIA if lbd > LAMBDA_MAX else None
        lance.secoes_sugeridas = _reforcar(lance, largura_fixa, TAXA_ALVO_SUB_PCT, alvo_lambda)
        return

    no_limite = []
    if max(taxa_ref or 0.0, taxa_efet) >= TAXA_NO_LIMITE_PCT:
        no_limite.append(f"taxa de armadura {max(taxa_ref or 0.0, taxa_efet):.1f}% (>= {TAXA_NO_LIMITE_PCT}%)")
    if lance.util_interacao is not None and lance.util_interacao >= UTIL_NO_LIMITE:
        no_limite.append(f"interacao N-M = {lance.util_interacao:.2f} (modelo conservador; TQS atende)")
    if lbd > LAMBDA_ESBELTO:
        no_limite.append(f"esbeltez lambda = {lbd:.0f} > {LAMBDA_ESBELTO:.0f}")
    if no_limite:
        lance.classificacao_secao = "NO_LIMITE"
        lance.motivos_secao = no_limite
        if (taxa_ref or 0.0) >= TAXA_NO_LIMITE_PCT:
            lance.secoes_sugeridas = _reforcar(lance, largura_fixa, TAXA_ALVO_ALIVIO_PCT, None)
        return

    util_min = cap.indice_interacao(lance.fnd_tf, mx, my, lance.b_cm, lance.h_cm, a_min, fck, FYK_MPA, dl)
    if lance.governa_minima and util_min <= UTIL_MIN_HIPER:
        opcoes = _reduzir(lance, largura_fixa)
        if opcoes:
            lance.classificacao_secao = "HIPERDIMENSIONADA"
            lance.motivos_secao = ["armadura minima governa; capacidade sobrando"]
            lance.secoes_sugeridas = opcoes
            return
    lance.classificacao_secao = "ADEQUADA"
