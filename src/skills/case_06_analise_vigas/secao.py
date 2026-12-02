"""
Verificação de seção de vigas (flexão, cortante, flecha) e sugestão de nova seção.

Todas as contas usam unidades do TQS: tf, cm, kgf/cm2. Os momentos vêm do RELGER.LST
em valores característicos (Mk); aqui Md = 1,4 * Mk. As sugestões de nova seção são
ESTIMATIVAS: assumem esforços constantes (sem reprocessar o modelo) e flecha
proporcional a 1/(bw*h^3). Devem ser confirmadas reprocessando o edifício no TQS.
"""
import math
from typing import Any, Dict, List, Optional

GAMA_F = 1.4          # majoração dos esforços
GAMA_C = 1.4
GAMA_S = 1.15

XD_LIM = 0.45         # x/d máximo da NBR 6118 (fck <= 50 MPa)
XD_ALVO = 0.35        # x/d alvo para seção nova (armadura simples, dúctil)
BIELA_ALVO = 0.80     # Vsd/VRd2 máximo aceito em seção nova
FLECHA_ALVO = 0.85    # f/f_adm máximo aceito em seção nova
TAXA_MAX_PCT = 4.0    # As/Ac máximo (NBR 6118, 17.3.5.2.4)
CG_PADRAO_CM = 4.0    # distância do CG da armadura à face quando o RELGER não informa

LIM_HIPER_FLEXAO = 0.50   # Md/Md,lim abaixo do qual a seção pode ser hiperdimensionada
LIM_HIPER_BIELA = 0.50
LIM_HIPER_FLECHA = 0.70
LIM_NO_LIMITE = 0.85

H_MIN_CM = 30.0
H_MAX_CM = 120.0
BW_MAX_CM = 60.0
PASSO_CM = 5.0

_MU_LIM = 0.68 * XD_LIM * (1.0 - 0.4 * XD_LIM)


def x_sobre_d(md_kgfcm: float, bw: float, d: float, fcd: float) -> Optional[float]:
    """Profundidade relativa da linha neutra; None se a seção não resiste (armadura simples)."""
    if bw <= 0 or d <= 0 or fcd <= 0:
        return None
    k = md_kgfcm / (0.425 * bw * d * d * fcd)
    if k >= 1.0:
        return None
    return 1.25 * (1.0 - math.sqrt(1.0 - k))


def md_limite(bw: float, d: float, fcd: float) -> float:
    """Momento resistente de cálculo com x/d = 0,45, em kgf.cm."""
    return _MU_LIM * bw * d * d * fcd


def as_necessaria(md_kgfcm: float, d: float, xi: float, fyk: float) -> float:
    """Armadura de tração (cm2) para armadura simples, dado x/d."""
    fyd = fyk / GAMA_S
    return md_kgfcm / (fyd * d * (1.0 - 0.4 * xi))


def avaliar(vaos: List[Any], fck: float, fyk: float,
            bw_novo: Optional[float] = None, h_novo: Optional[float] = None) -> Dict[str, Any]:
    """
    Avalia a viga com a seção atual (bw_novo/h_novo None) ou com uma seção candidata
    aplicada a todos os vãos. Cada vão precisa expor: bw_cm, h_cm, flexao (lista de
    seções críticas), vsd_max_tf, vrd2_tf, flecha_cm, flecha_adm_cm, eh_vao_curto_espurio.
    """
    fcd = fck / GAMA_C
    xd_max = 0.0
    util_flex = 0.0
    util_biela = 0.0
    util_flecha = 0.0
    taxa_max = 0.0
    dupla = False
    secoes_sem_solucao = False
    as_neg_max = 0.0
    as_pos_max = 0.0
    atual = bw_novo is None and h_novo is None

    for v in vaos:
        if getattr(v, "eh_vao_curto_espurio", False):
            continue
        bw0, h0 = v.bw_cm, v.h_cm
        bw = bw_novo if bw_novo is not None else bw0
        h = h_novo if h_novo is not None else h0

        for s in v.flexao:
            mk = s.get("mk_tfm", 0.0)
            if mk <= 0:
                continue
            cg = s.get("cg_cm") or CG_PADRAO_CM
            d = h - cg
            md = GAMA_F * mk * 1e5
            xi = x_sobre_d(md, bw, d, fcd)
            util = md / md_limite(bw, d, fcd)
            tipo = s.get("tipo", "")
            asl_tqs = s.get("asl_cm2", 0.0)
            secao_t = getattr(v, "tipo_secao", 1) != 1
            if atual and secao_t and s.get("xd") and s.get("xd_max"):
                # mesa colaborante: a conta retangular seria conservadora, usa o x/d do TQS
                util = s["xd"] / s["xd_max"]
            util_flex = max(util_flex, util)

            if atual:
                if tipo.endswith("AD") or asl_tqs > 0:
                    dupla = True
                elif not secao_t and (xi is None or xi > XD_LIM):
                    dupla = True
                xd_val = s.get("xd") or (xi if xi is not None else XD_LIM)
                as_tot = s.get("as_cm2", 0.0) + asl_tqs
            else:
                if xi is None or xi > XD_LIM:
                    secoes_sem_solucao = True
                    xd_val = XD_LIM
                    as_tot = 0.0
                else:
                    xd_val = xi
                    as_min = s.get("asmin_cm2", 0.0) * (bw * h) / (bw0 * h0) if bw0 * h0 > 0 else 0.0
                    as_tot = max(as_necessaria(md, d, xi, fyk), as_min)
            xd_max = max(xd_max, xd_val)
            taxa_max = max(taxa_max, 100.0 * as_tot / (bw * h) if bw * h > 0 else 0.0)
            if s.get("sinal") == "-":
                as_neg_max = max(as_neg_max, as_tot)
            else:
                as_pos_max = max(as_pos_max, as_tot)

        if v.vrd2_tf > 0 and v.vsd_max_tf > 0:
            d0 = h0 - max((s.get("cg_cm") or CG_PADRAO_CM for s in v.flexao), default=CG_PADRAO_CM)
            d_n = h - (h0 - d0)
            vrd2 = v.vrd2_tf * (bw * d_n) / (bw0 * d0) if bw0 * d0 > 0 else v.vrd2_tf
            util_biela = max(util_biela, v.vsd_max_tf / vrd2 if vrd2 > 0 else 9.9)

        if v.flecha_cm > 0 and v.flecha_adm_cm > 0:
            f_n = v.flecha_cm * (bw0 * h0 ** 3) / (bw * h ** 3)
            util_flecha = max(util_flecha, f_n / v.flecha_adm_cm)

    return {
        "xd_max": xd_max,
        "util_flexao": util_flex,
        "util_biela": util_biela,
        "util_flecha": util_flecha,
        "taxa_pct": taxa_max,
        "dupla": dupla,
        "sem_solucao": secoes_sem_solucao,
        "as_neg_cm2": as_neg_max,
        "as_pos_cm2": as_pos_max,
    }


def _passa(m: Dict[str, Any]) -> bool:
    return (
        not m["sem_solucao"]
        and m["xd_max"] <= XD_ALVO + 1e-9
        and m["util_biela"] <= BIELA_ALVO
        and m["util_flecha"] <= FLECHA_ALVO
        and m["taxa_pct"] <= TAXA_MAX_PCT
    )


def _opcao(rotulo: str, bw: float, h: float, m: Dict[str, Any], bw0: float, h0: float) -> Dict[str, Any]:
    return {
        "rotulo": rotulo,
        "bw_cm": bw,
        "h_cm": h,
        "xd_max": round(m["xd_max"], 2),
        "util_biela": round(m["util_biela"], 2),
        "util_flecha": round(m["util_flecha"], 2),
        "taxa_pct": round(m["taxa_pct"], 2),
        "as_neg_cm2": round(m["as_neg_cm2"], 1),
        "as_pos_cm2": round(m["as_pos_cm2"], 1),
        "variacao_concreto_pct": round(100.0 * (bw * h / (bw0 * h0) - 1.0), 0),
    }


def reforcar(vaos: List[Any], fck: float, fyk: float, bw0: float, h0: float) -> List[Dict[str, Any]]:
    """Menores seções que resolvem uma viga subdimensionada: A) mantém bw e sobe h; B) mantém h e alarga."""
    opcoes: List[Dict[str, Any]] = []

    h = h0 + PASSO_CM
    while h <= H_MAX_CM:
        m = avaliar(vaos, fck, fyk, bw0, h)
        if _passa(m):
            opcoes.append(_opcao("mantem largura, aumenta altura", bw0, h, m, bw0, h0))
            break
        h += PASSO_CM

    bw = (math.floor(bw0 / PASSO_CM) + 1) * PASSO_CM
    while bw <= BW_MAX_CM:
        m = avaliar(vaos, fck, fyk, bw, h0)
        if _passa(m):
            opcoes.append(_opcao("mantem altura, aumenta largura", bw, h0, m, bw0, h0))
            break
        bw += PASSO_CM
    return opcoes


def reduzir(vaos: List[Any], fck: float, fyk: float, bw0: float, h0: float) -> List[Dict[str, Any]]:
    """Menor altura (largura mantida) que ainda atende os critérios; vazio se não há folga."""
    melhor = None
    h = h0 - PASSO_CM
    while h >= H_MIN_CM:
        m = avaliar(vaos, fck, fyk, bw0, h)
        if not _passa(m):
            break
        melhor = _opcao("mantem largura, reduz altura", bw0, h, m, bw0, h0)
        h -= PASSO_CM
    return [melhor] if melhor else []


def classificar(vaos: List[Any], fck: float, fyk: float, tem_biela_excedida: bool,
                tem_flecha_excessiva: bool, secao_t: bool = False) -> Dict[str, Any]:
    """
    Classifica a seção: SUBDIMENSIONADA, NO_LIMITE, ADEQUADA, HIPERDIMENSIONADA ou SEM_DADOS,
    e propõe nova seção quando for sub ou hiperdimensionada.
    """
    uteis = [v for v in vaos if not getattr(v, "eh_vao_curto_espurio", False)]
    if not uteis or not any(s.get("mk_tfm", 0) > 0 for v in uteis for s in v.flexao):
        return {"classificacao": "SEM_DADOS", "metricas": None, "opcoes": [], "motivos": []}

    m = avaliar(uteis, fck, fyk)
    motivos: List[str] = []
    if tem_biela_excedida:
        motivos.append("biela comprimida excedida")
    if tem_flecha_excessiva:
        motivos.append("flecha acima da admissivel")
    if m["dupla"]:
        motivos.append(f"flexao exige armadura dupla (Md/Md,lim = {m['util_flexao']:.2f})")
    if m["taxa_pct"] > TAXA_MAX_PCT:
        motivos.append(f"taxa de armadura {m['taxa_pct']:.1f}% > {TAXA_MAX_PCT:.0f}% Ac")

    bw0, h0 = uteis[0].bw_cm, uteis[0].h_cm
    if motivos:
        # a referência é a seção predominante; seção T só dá o limite conservador
        opcoes = reforcar(uteis, fck, fyk, bw0, h0)
        return {"classificacao": "SUBDIMENSIONADA", "metricas": m, "opcoes": opcoes,
                "motivos": motivos, "secao_t": secao_t}

    util_max = max(m["util_flexao"], m["util_biela"], m["util_flecha"])
    if util_max >= LIM_NO_LIMITE:
        return {"classificacao": "NO_LIMITE", "metricas": m, "opcoes": [], "motivos": [], "secao_t": secao_t}

    folga = (
        m["util_flexao"] <= LIM_HIPER_FLEXAO
        and m["util_biela"] <= LIM_HIPER_BIELA
        and (m["util_flecha"] == 0 or m["util_flecha"] <= LIM_HIPER_FLECHA)
    )
    if folga and not secao_t:
        opcoes = reduzir(uteis, fck, fyk, bw0, h0)
        if opcoes:
            return {"classificacao": "HIPERDIMENSIONADA", "metricas": m, "opcoes": opcoes,
                    "motivos": [], "secao_t": secao_t}
    return {"classificacao": "ADEQUADA", "metricas": m, "opcoes": [], "motivos": [], "secao_t": secao_t}


def texto_opcoes(opcoes: List[Dict[str, Any]]) -> str:
    return "; ".join(
        f"{o['bw_cm']:.0f}x{o['h_cm']:.0f} cm ({o['rotulo']}; x/d={o['xd_max']:.2f}, "
        f"Vsd/VRd2={o['util_biela']:.2f}, f/f_adm={o['util_flecha']:.2f}, "
        f"As-={o['as_neg_cm2']:.1f}/As+={o['as_pos_cm2']:.1f} cm2, concreto {o['variacao_concreto_pct']:+.0f}%)"
        for o in opcoes
    )
