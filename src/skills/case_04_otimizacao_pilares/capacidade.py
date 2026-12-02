"""
Capacidade de pilares retangulares à flexo-compressão (NBR 6118, ELU).

Modelo simplificado para triagem, em tf e cm:
  - diagrama retangular do concreto (0,85 fcd em 0,8 x), aço elastoplástico, domínios 2 a 5;
  - flexão oblíqua pela interação linear Mxd/MRx + Myd/MRy <= 1 (conservadora, NBR 17.2.5.2);
  - esforços FNd, Mxd, Myd já são de cálculo (com 2a ordem e gama_n), como no LISPIL.LST.
Serve para estimar a armadura necessária e comparar seções candidatas. NÃO substitui o
dimensionamento do TQS: toda seção sugerida deve ser reprocessada.
"""
import math
from typing import Dict, List, Optional, Tuple

GAMA_C = 1.4
GAMA_S = 1.15
MPA_TF_CM2 = 0.0101972          # 1 MPa em tf/cm2
E_S_TF_CM2 = 2100.0             # 210 GPa
EPS_C2 = 0.002
EPS_CU = 0.0035
EPS_SU = 0.010

TAXA_MAX_PCT = 4.0              # NBR 6118 17.3.5.3.2 (fora da emenda)
TAXA_MIN_PCT = 0.4
ESPACAMENTO_MAX_CM = 30.0       # entre barras da mesma face


def as_minima(nd_tf: float, ac_cm2: float, fyk_mpa: float, taxa_min_pct: Optional[float] = None) -> float:
    """As,min = max(0,15 Nd/fyd; taxa mínima Ac). A taxa vem do arquivo de critérios do TQS (AsMin[%])."""
    fyd = fyk_mpa / GAMA_S * MPA_TF_CM2
    taxa = taxa_min_pct if taxa_min_pct else TAXA_MIN_PCT
    return max(0.15 * abs(nd_tf) / fyd, taxa / 100.0 * ac_cm2)


def posicoes_barras(b: float, h: float, d_linha: float, nb_h: Optional[int] = None,
                    nb_b: Optional[int] = None) -> List[Tuple[float, float]]:
    """
    Posições (x, y) das barras com origem no canto. nb_h = barras em cada face de dimensão h
    (incluindo cantos), nb_b = barras intermediárias em cada face de dimensão b.
    Sem nb_h/nb_b, distribui por espaçamento máximo de 30 cm.
    """
    if nb_h is None or nb_b is None or nb_h < 2:
        nb_h = max(2, math.ceil((h - 2 * d_linha) / ESPACAMENTO_MAX_CM) + 1)
        nb_b = max(0, math.ceil((b - 2 * d_linha) / ESPACAMENTO_MAX_CM) - 1)
    xs = (d_linha, b - d_linha)
    pts: List[Tuple[float, float]] = []
    for x in xs:
        for i in range(nb_h):
            pts.append((x, d_linha + (h - 2 * d_linha) * i / (nb_h - 1)))
    for j in range(nb_b):
        x = d_linha + (b - 2 * d_linha) * (j + 1) / (nb_b + 1)
        pts.append((x, d_linha))
        pts.append((x, h - d_linha))
    return pts


def _nm(x_ln: float, dim: float, larg: float, ys: List[float], area_barra: float,
        fcd: float, fyd: float) -> Tuple[float, float]:
    """
    (N, M) resistentes, compressão positiva, M em torno do centro da seção, para linha neutra
    a x_ln da face mais comprimida. dim = altura na direção da flexão; ys = posição das barras
    medida a partir da face comprimida.
    """
    d = max(ys)
    if x_ln <= dim:
        eps_top = min(EPS_CU, EPS_SU * x_ln / max(d - x_ln, 1e-9))
    else:
        eps_top = EPS_C2 * x_ln / (x_ln - 3.0 * dim / 7.0)
    a = min(0.8 * x_ln, dim)
    fc = 0.85 * fcd * larg * a
    n = fc
    m = fc * (dim / 2.0 - a / 2.0)
    for y in ys:
        eps = eps_top * (x_ln - y) / x_ln
        sig = max(-fyd, min(fyd, E_S_TF_CM2 * eps))
        if y <= a:
            sig -= 0.85 * fcd          # descontar o concreto deslocado pela barra
        f = sig * area_barra
        n += f
        m += f * (dim / 2.0 - y)
    return n, m


def momento_resistente(nd_tf: float, dim: float, larg: float, ys: List[float], area_barra: float,
                       fcd: float, fyd: float) -> float:
    """Momento resistente (tf.cm) na direção de dimensão `dim` para a normal Nd (compressão > 0)."""
    melhor = None
    n_x = 160
    xmax = 12.0 * dim
    prev = None
    for i in range(1, n_x + 1):
        # malha densa até x = dim, esparsa depois (domínio 5)
        x = dim * i / 100.0 if i <= 100 else dim + (xmax - dim) * (i - 100) / 60.0
        n, m = _nm(x, dim, larg, ys, area_barra, fcd, fyd)
        if prev is not None:
            n0, m0 = prev
            if (n0 - nd_tf) * (n - nd_tf) <= 0 and n != n0:
                t = (nd_tf - n0) / (n - n0)
                mi = m0 + t * (m - m0)
                melhor = mi if melhor is None else max(melhor, mi)
        prev = (n, m)
    if melhor is None:
        # normal fora da faixa: acima da compressão pura -> não resiste; abaixo da tração pura -> 0
        return 0.0
    return max(melhor, 0.0)


def indice_interacao(nd_tf: float, mxd_tfcm: float, myd_tfcm: float, b: float, h: float,
                     as_total: float, fck_mpa: float, fyk_mpa: float, d_linha: float,
                     nb_h: Optional[int] = None, nb_b: Optional[int] = None) -> float:
    """
    Mxd/MRx + Myd/MRy (<= 1 atende). Convenção conferida contra o LISPIL.LST: Mxd flete ao longo
    da dimensão b (x) e Myd ao longo da dimensão h (y). Retorna 9.9 se a normal não é resistida.
    """
    fcd = fck_mpa / GAMA_C * MPA_TF_CM2
    fyd = fyk_mpa / GAMA_S * MPA_TF_CM2
    pts = posicoes_barras(b, h, d_linha, nb_h, nb_b)
    ab = as_total / len(pts)
    xs = [x for x, _ in pts]
    ys = [y for _, y in pts]
    r = 0.0
    if abs(mxd_tfcm) > 1e-9:
        mrx = momento_resistente(nd_tf, b, h, xs, ab, fcd, fyd)
        if mrx <= 0:
            return 9.9
        r += abs(mxd_tfcm) / mrx
    if abs(myd_tfcm) > 1e-9:
        mry = momento_resistente(nd_tf, h, b, ys, ab, fcd, fyd)
        if mry <= 0:
            return 9.9
        r += abs(myd_tfcm) / mry
    if abs(mxd_tfcm) < 1e-9 and abs(myd_tfcm) < 1e-9:
        # só normal: verificar se resiste
        mrx = momento_resistente(nd_tf, b, h, xs, ab, fcd, fyd)
        return 0.0 if mrx > 0 else 9.9
    return r


def armadura_necessaria(nd_tf: float, mxd_tfcm: float, myd_tfcm: float, b: float, h: float,
                        fck_mpa: float, fyk_mpa: float, d_linha: float,
                        nb_h: Optional[int] = None, nb_b: Optional[int] = None,
                        taxa_min_pct: Optional[float] = None) -> Optional[float]:
    """
    Menor As (cm2) que atende a interação, por bissecção; nunca abaixo de As,min.
    None se nem 8% Ac resolvem (seção insuficiente).
    """
    ac = b * h
    a_min = as_minima(nd_tf, ac, fyk_mpa, taxa_min_pct)
    a_max = 0.08 * ac
    if indice_interacao(nd_tf, mxd_tfcm, myd_tfcm, b, h, a_max, fck_mpa, fyk_mpa, d_linha, nb_h, nb_b) > 1.0:
        return None
    if indice_interacao(nd_tf, mxd_tfcm, myd_tfcm, b, h, a_min, fck_mpa, fyk_mpa, d_linha, nb_h, nb_b) <= 1.0:
        return a_min
    lo, hi = a_min, a_max
    for _ in range(24):
        mid = 0.5 * (lo + hi)
        if indice_interacao(nd_tf, mxd_tfcm, myd_tfcm, b, h, mid, fck_mpa, fyk_mpa, d_linha, nb_h, nb_b) <= 1.0:
            hi = mid
        else:
            lo = mid
    return hi
