import os
import shutil
from datetime import datetime
from collections import Counter
from typing import Dict, Any, Optional, List, Tuple

from src.tqs_adapter.tqs_env import configurar_ambiente_tqs_64


def _cor_crua(dwg_origem: Any, pos: int) -> int:
    """
    Cor gravada no elemento (-1 = cor do nível). O ``iterator.color`` devolve a cor já
    resolvida pelo nível; regravá-la transformaria a cor do nível em cor fixa na cópia.
    """
    try:
        return dwg_origem.edit._Edit__LerAtribElem(pos)[0]
    except Exception:
        return -1


# Limites da prancha (título à esquerda/acima da estrutura, notas à direita/acima,
# estrutura abaixo de Y_ESTRUTURA), medidos na prancha padrão cuja moldura (nível 100)
# começa em MOLDURA_ORIGEM. Numa referência com a moldura em outro lugar (origem do
# modelo alterada), todos os limites andam junto com a moldura.
MOLDURA_ORIGEM = (9082.1, -4301.1)
Y_ESTRUTURA = -2350.0
X_NOTAS = 16200.0


def _extensao_moldura(TQSDwg: Any, caminho: str) -> Optional[Tuple[float, float, float, float]]:
    """Retângulo envolvente das linhas da moldura (nível 100), ou None se não houver."""
    dwg = TQSDwg.Dwg()
    dwg.file.Open(caminho)
    it = dwg.iterator
    it.Begin()
    e = [1e18, 1e18, -1e18, -1e18]
    while True:
        if it.GetElementReadPosition() and it.level == 100 and it.elementName == "Linha":
            e = [min(e[0], it.x1, it.x2), min(e[1], it.y1, it.y2), max(e[2], it.x1, it.x2), max(e[3], it.y1, it.y2)]
        if not it.Next():
            break
    dwg.file.Close()
    return tuple(e) if e[0] < e[2] else None


def _offset_moldura(TQSDwg: Any, caminho: str) -> Tuple[float, float]:
    """Quanto a moldura (canto inferior esquerdo das linhas do nível 100) está deslocada da padrão."""
    dwg = TQSDwg.Dwg()
    dwg.file.Open(caminho)
    it = dwg.iterator
    it.Begin()
    xmin = ymin = None
    while True:
        if it.GetElementReadPosition() and it.level == 100 and it.elementName == "Linha":
            x, y = min(it.x1, it.x2), min(it.y1, it.y2)
            xmin = x if xmin is None else min(xmin, x)
            ymin = y if ymin is None else min(ymin, y)
        if not it.Next():
            break
    dwg.file.Close()
    if xmin is None:
        return 0.0, 0.0
    return xmin - MOLDURA_ORIGEM[0], ymin - MOLDURA_ORIGEM[1]


def _rotulos_estrutura(TQSDwg: Any, caminho: str, so_estrutura: bool, ox: float = 0.0, oy: float = 0.0) -> Dict[Tuple[int, str], List[Tuple[float, float]]]:
    """Posições dos rótulos de vigas/pilares/lajes (V12, P3, L5) por (nível, texto)."""
    dwg = TQSDwg.Dwg()
    dwg.file.Open(caminho)
    it = dwg.iterator
    it.Begin()
    rot: Dict[Tuple[int, str], List[Tuple[float, float]]] = {}
    while True:
        if it.GetElementReadPosition() and it.elementName == "Texto":
            t = it.text.strip()
            if t[:1] in "VPL" and t[1:].isdigit():
                if not so_estrutura or (it.y1 < Y_ESTRUTURA + oy and it.x1 < X_NOTAS + ox):
                    rot.setdefault((it.level, t), []).append((it.x1, it.y1))
        if not it.Next():
            break
    dwg.file.Close()
    return rot


def _pontos_contorno(TQSDwg: Any, caminho: str, so_estrutura: bool, ox: float = 0.0, oy: float = 0.0) -> List[Tuple[float, float]]:
    """Pontos iniciais das linhas de contorno (nível 235) da estrutura."""
    dwg = TQSDwg.Dwg()
    dwg.file.Open(caminho)
    it = dwg.iterator
    it.Begin()
    pts = []
    while True:
        if it.GetElementReadPosition() and it.elementName == "Linha" and it.level == 235:
            if not so_estrutura or (it.y1 < Y_ESTRUTURA + oy and it.x1 < X_NOTAS + ox):
                pts.append((it.x1, it.y1))
        if not it.Next():
            break
    dwg.file.Close()
    return pts


def calcular_deslocamento(TQSDwg: Any, caminho_ref: str, caminho_for: str, ox: float = 0.0, oy: float = 0.0) -> Tuple[float, float, int]:
    """
    Deslocamento (dx, dy) tal que ponto_ref = ponto_for + (dx, dy).

    Quando a origem do modelo muda, o FOR novo sai em outras coordenadas e a moldura,
    o título e as notas da prancha antiga precisam ser transladados junto. Os candidatos
    vêm dos rótulos de vigas/pilares presentes nos dois desenhos (a posição do texto varia
    com a largura do rótulo); o escolhido é o que faz coincidir mais pontos de contorno.
    Devolve também o número de pontos coincidentes (0 = sem casamento confiável).
    """
    ra = _rotulos_estrutura(TQSDwg, caminho_ref, True, ox, oy)
    rb = _rotulos_estrutura(TQSDwg, caminho_for, False)
    votos: Counter = Counter()
    for k, pa in ra.items():
        pb = rb.get(k)
        if pb and len(pa) == 1 and len(pb) == 1:
            votos[(round(pa[0][0] - pb[0][0], 1), round(pa[0][1] - pb[0][1], 1))] += 1
    candidatos = [d for d, _ in votos.most_common(10)]
    if (0.0, 0.0) not in candidatos:
        candidatos.append((0.0, 0.0))

    pa = _pontos_contorno(TQSDwg, caminho_ref, True, ox, oy)
    pb = {(round(x, 1), round(y, 1)) for x, y in _pontos_contorno(TQSDwg, caminho_for, False)}
    melhor, melhor_n = (0.0, 0.0), -1
    for dx, dy in candidatos:
        n = sum(1 for x, y in pa if (round(x - dx, 1), round(y - dy, 1)) in pb)
        if n > melhor_n:
            melhor, melhor_n = (dx, dy), n
    return melhor[0], melhor[1], max(melhor_n, 0)


def _geom_transladada(name: str, geom: Any, dx: float, dy: float) -> Any:
    """A assinatura de _geom_elemento levada das coordenadas da referência para as do FOR."""
    if dx == 0 and dy == 0:
        return geom
    m = lambda x, y: (round(x - dx, 2), round(y - dy, 2))
    if name == "Linha":
        a, b = m(*geom[0]), m(*geom[1])
        return (min(a, b), max(a, b))
    if name == "Texto":
        return m(geom[0], geom[1]) + (geom[2], geom[3])
    if name == "Circulo":
        return m(geom[0], geom[1]) + (geom[2],)
    return tuple(m(x, y) for x, y in geom)


def _geom_elemento(it: Any, name: str) -> Any:
    """Assinatura geométrica do elemento corrente (para descartar cópias repetidas)."""
    if name == "Linha":
        a = (round(it.x1, 2), round(it.y1, 2))
        b = (round(it.x2, 2), round(it.y2, 2))
        return (min(a, b), max(a, b))
    if name == "Texto":
        return (round(it.x1, 2), round(it.y1, 2), round(it.textHeight, 2), it.text)
    if name == "Circulo":
        return (round(it.xc, 2), round(it.yc, 2), round(it.radius, 2))
    if name == "Polyline":
        return tuple((round(p[0], 2), round(p[1], 2)) for p in (it.GetPolylinePt(i) for i in range(it.xySize)))
    return None


# Largura média de um caractere da fonte do TQS, em alturas de texto (medido nos
# rótulos de pilar: entre 0,67 e 0,73).
LARGURA_CARACTERE = 0.72
ALTURA_UTIL = 0.8   # altura dos algarismos/maiúsculas, em alturas de texto
FOLGA_ROTULO = 7.0  # distância rótulo-pilar usada pelo TQS (cm)
TOLERANCIA_TOQUE = 1.0  # encostos menores que isso (cm) não contam como conflito
DESLOCAMENTO_MAX_ROTULO = 150.0  # um rótulo de pilar nunca anda mais que isso (cm, |dx|+|dy|)


def _caixa_texto(x: float, y: float, h: float, ang: float, n: int) -> Tuple[float, float, float, float]:
    """Retângulo envolvente aproximado de um texto alinhado à esquerda/base."""
    w = LARGURA_CARACTERE * h * n
    h = ALTURA_UTIL * h
    a = ang % 360.0
    if abs(a - 90.0) < 1.0:
        return (x - h, y, x, y + w)
    if abs(a - 270.0) < 1.0:
        return (x, y - w, x + h, y)
    if abs(a - 180.0) < 1.0:
        return (x - w, y - h, x, y)
    return (x, y, x + w, y + h)


def _sobrepoe(a, b, tol: float = 0.0) -> bool:
    return a[0] + tol < b[2] and b[0] + tol < a[2] and a[1] + tol < b[3] and b[1] + tol < a[3]


def resolver_rotulos_pilares(dwg: Any, na_estrutura) -> List[Dict[str, Any]]:
    """
    Afasta rótulos de pilar (nome no nível 9 + seção no nível 12 logo abaixo) que
    colidem com outro rótulo, outro texto ou outro pilar — caso típico dos pilares
    gêmeos de junta, em que o TQS põe os dois rótulos à direita de cada pilar e eles
    se sobrepõem. O grupo é levado para a primeira posição livre em volta do próprio
    pilar (esquerda-abaixo, direita-abaixo, esquerda-acima, direita-acima), com a
    mesma folga que o TQS usa. ``na_estrutura(x, y)`` restringe à planta (sem notas).
    Devolve a lista de rótulos movidos.
    """
    import re
    it = dwg.iterator
    it.Begin()
    textos = []
    pilares = []
    while True:
        pos = it.GetElementReadPosition()
        if pos:
            n = it.elementName
            if n == "Texto" and na_estrutura(it.x1, it.y1):
                textos.append({
                    "pos": pos, "level": it.level, "x": it.x1, "y": it.y1, "h": it.textHeight,
                    "ang": it.textAngle, "txt": it.text, "cor": _cor_crua(dwg, pos), "style": it.style,
                })
            elif n == "Polyline" and it.level in (2, 3, 4) and na_estrutura(it.x1, it.y1):
                pts = [it.GetPolylinePt(i) for i in range(it.xySize)]
                if len(pts) >= 4 and abs(pts[0][0] - pts[-1][0]) < 1e-6 and abs(pts[0][1] - pts[-1][1]) < 1e-6:
                    xs = [p[0] for p in pts]
                    ys = [p[1] for p in pts]
                    pilares.append((min(xs), min(ys), max(xs), max(ys)))
            elif n == "Circulo" and it.level in (3, 4) and na_estrutura(it.x1, it.y1):
                r = it.radius  # pilar circular
                pilares.append((it.x1 - r, it.y1 - r, it.x1 + r, it.y1 + r))
        if not it.Next():
            break

    for t in textos:
        t["caixa"] = _caixa_texto(t["x"], t["y"], t["h"], t["ang"], len(t["txt"]))

    # Grupos de rótulo de pilar
    grupos = []
    usados = set()
    for t in textos:
        if t["level"] == 9 and abs(t["ang"]) < 0.01 and re.fullmatch(r"P{1,2}\d+[A-Z]?", t["txt"].strip()):
            membros = [t] + [s for s in textos if s["level"] == 12 and abs(s["x"] - t["x"]) < 0.5
                             and 0 < t["y"] - s["y"] < 2.5 * t["h"] and abs(s["ang"]) < 0.01]
            cx = [m["caixa"] for m in membros]
            caixa = (min(c[0] for c in cx), min(c[1] for c in cx), max(c[2] for c in cx), max(c[3] for c in cx))
            # pilar do rótulo: o mais próximo da caixa
            def dist(p):
                ddx = max(p[0] - caixa[2], caixa[0] - p[2], 0.0)
                ddy = max(p[1] - caixa[3], caixa[1] - p[3], 0.0)
                return ddx * ddx + ddy * ddy
            # Posição padrão do TQS: rótulo começa FOLGA_ROTULO à direita do pilar, logo
            # abaixo dele. Só se nenhum pilar bater com isso vale o mais próximo.
            padrao = [p for p in pilares if abs(p[2] + FOLGA_ROTULO - t["x"]) < 0.5
                      and -3.0 * t["h"] < p[1] - caixa[3] < 3.0 * t["h"]]
            if padrao:
                pilar = min(padrao, key=dist)
            else:
                pilar = min(pilares, key=dist) if pilares else None
            grupos.append({"nome": t["txt"].strip(), "membros": membros, "caixa": caixa, "pilar": pilar})
            usados.update(id(m) for m in membros)

    outros = [t["caixa"] for t in textos if id(t) not in usados]

    def dist2(p, caixa):
        ddx = max(p[0] - caixa[2], caixa[0] - p[2], 0.0)
        ddy = max(p[1] - caixa[3], caixa[1] - p[3], 0.0)
        return ddx * ddx + ddy * ddy

    def com_quem(g, caixa):
        """Textos que se sobrepõem à caixa (contornos de pilar não contam)."""
        r = [t["txt"] for t in textos if id(t) not in usados and _sobrepoe(caixa, t["caixa"], TOLERANCIA_TOQUE)]
        return r + [o["nome"] for o in grupos if o is not g and _sobrepoe(caixa, o["caixa"], TOLERANCIA_TOQUE)]

    def em_conflito(g, caixa):
        return bool(com_quem(g, caixa))

    def aceitavel(g, caixa):
        """Posição nova: sem texto, sem pilar embaixo e mais perto do próprio pilar que de qualquer outro."""
        if em_conflito(g, caixa) or any(_sobrepoe(caixa, p) for p in pilares):
            return False
        d_proprio = dist2(g["pilar"], caixa)
        # compara por valor: o mesmo pilar pode ter contorno repetido em níveis diferentes
        return all(dist2(p, caixa) > d_proprio for p in pilares if p != g["pilar"])

    def candidatos(g):
        c, p = g["caixa"], g["pilar"]
        w, h = c[2] - c[0], c[3] - c[1]
        abaixo = c[1]                       # mantém a altura original
        acima = p[3] + FOLGA_ROTULO         # ou logo acima do pilar
        return [
            (p[0] - FOLGA_ROTULO - w, abaixo),
            (p[2] + FOLGA_ROTULO, abaixo),
            (p[0] - FOLGA_ROTULO - w, acima),
            (p[2] + FOLGA_ROTULO, acima),
        ]

    movidos = []
    # 1ª passada: só "à esquerda, embaixo", do pilar mais à esquerda para a direita —
    #   num par de gêmeos é o da esquerda que vai para o lado de fora.
    # 2ª passada: qualquer posição, para o que ainda estiver em conflito.
    ordem = sorted((g for g in grupos if g["pilar"] is not None), key=lambda g: g["pilar"][0])
    for passada in (1, 2):
        for g in ordem:
            if g.get("movido") or not em_conflito(g, g["caixa"]):
                continue
            c = g["caixa"]
            g["conflito"] = com_quem(g, c)
            cands = candidatos(g)[:1] if passada == 1 else candidatos(g)
            for nx, ny in cands:
                nova = (nx, ny, nx + (c[2] - c[0]), ny + (c[3] - c[1]))
                if abs(nx - c[0]) + abs(ny - c[1]) > DESLOCAMENTO_MAX_ROTULO:
                    continue  # pilar associado errado ou longe demais: não leva o rótulo para longe
                if aceitavel(g, nova):
                    ddx, ddy = nx - c[0], ny - c[1]
                    for m in g["membros"]:
                        m["nx"], m["ny"] = m["x"] + ddx, m["y"] + ddy
                    g["caixa"] = nova
                    g["movido"] = True
                    movidos.append({"pilar": g["nome"], "dx": round(ddx, 1), "dy": round(ddy, 1), "conflito": g["conflito"]})
                    break
    for g in ordem:
        if not g.get("movido") and em_conflito(g, g["caixa"]):
            movidos.append({"pilar": g["nome"], "dx": None, "dy": None, "sem_posicao_livre": True,
                            "conflito": com_quem(g, g["caixa"])})

    # Regrava os textos movidos (apaga do fim para o início: posições anteriores seguem válidas)
    mover = sorted((m for g in grupos for m in g["membros"] if "nx" in m), key=lambda m: m["pos"], reverse=True)
    for m in mover:
        dwg.edit.Erase(m["pos"])
    for m in mover:
        dwg.draw.level = m["level"]
        dwg.draw.color = m["cor"]
        dwg.draw.style = m["style"]
        dwg.draw.Text(m["nx"], m["ny"], m["h"], m["ang"], m["txt"])
    return movidos


# ------------------------------------------------- textos sobrepostos (vigas, lajes)
LARGURA_DETECCAO = 0.85   # largura média de caractere (em alturas) para detectar sobreposição visual
PASSO_AJUSTE = 4.0        # passo do deslizamento ao longo da linha de base do texto (cm)
ALCANCE_AJUSTE = 100.0    # deslizamento máximo (cm)
# Quem se move primeiro numa colisão (menor = mexe primeiro). Rótulos de pilar (9 e 12) ficam
# fixos aqui: quem cuida deles é resolver_rotulos_pilares.
PRIORIDADE_MOVER = {11: 0, 13: 1, 10: 1, 8: 2}


def _segmento_cruza_caixa(s, c) -> bool:
    """Segmento ``s = (x1, y1, x2, y2)`` toca o retângulo ``c`` (Liang-Barsky)."""
    x1, y1, x2, y2 = s
    t0, t1 = 0.0, 1.0
    for p, q in ((-(x2 - x1), x1 - c[0]), (x2 - x1, c[2] - x1), (-(y2 - y1), y1 - c[1]), (y2 - y1, c[3] - y1)):
        if abs(p) < 1e-12:
            if q < 0:
                return False
            continue
        r = q / p
        if p < 0:
            if r > t1:
                return False
            t0 = max(t0, r)
        else:
            if r < t0:
                return False
            t1 = min(t1, r)
    return True


def resolver_textos_sobrepostos(dwg: Any, na_estrutura) -> Dict[str, Any]:
    """
    Desfaz textos sobrepostos na planta que não são rótulos de pilar:
    - cópias idênticas (mesmo nível, texto, posição, altura e ângulo) perdem as repetições;
    - numa colisão, o texto de menor prioridade (seção da viga, nome de laje, nome de viga)
      desliza ao longo da própria linha de base (ou seja, ao longo da viga) até a primeira
      posição sem texto, sem pilar e sem linha de contorno (nível 235) por cima.
    Textos dentro de blocos (nível 0) só servem de obstáculo. Devolve o que foi movido,
    o que foi removido e o que ficou sem posição livre.
    """
    import math
    it = dwg.iterator
    it.Begin()
    textos, pilares, linhas = [], [], []
    while True:
        pos = it.GetElementReadPosition()
        if pos:
            n = it.elementName
            if n == "Texto" and na_estrutura(it.x1, it.y1):
                textos.append({"pos": pos, "level": it.level, "x": it.x1, "y": it.y1, "h": it.textHeight,
                               "ang": it.textAngle, "txt": it.text, "cor": _cor_crua(dwg, pos), "style": it.style})
            elif n == "Linha" and it.level == 235 and na_estrutura(it.x1, it.y1):
                linhas.append((it.x1, it.y1, it.x2, it.y2))
            elif n == "Polyline" and it.level in (2, 3, 4) and na_estrutura(it.x1, it.y1):
                pts = [it.GetPolylinePt(i) for i in range(it.xySize)]
                if len(pts) >= 4 and abs(pts[0][0] - pts[-1][0]) < 1e-6 and abs(pts[0][1] - pts[-1][1]) < 1e-6:
                    xs = [p[0] for p in pts]
                    ys = [p[1] for p in pts]
                    pilares.append((min(xs), min(ys), max(xs), max(ys)))
            elif n == "Circulo" and it.level in (3, 4) and na_estrutura(it.x1, it.y1):
                r = it.radius  # pilar circular
                pilares.append((it.x1 - r, it.y1 - r, it.x1 + r, it.y1 + r))
        if not it.Next():
            break

    fator =LARGURA_DETECCAO / LARGURA_CARACTERE

    def caixa(x, y, t):
        return _caixa_texto(x, y, t["h"], t["ang"], len(t["txt"]) * fator)

    # 1. repetições idênticas
    removidos, vistos = [], set()
    vivos = []
    for t in textos:
        k = (t["level"], t["txt"], round(t["x"], 1), round(t["y"], 1), round(t["h"], 1), round(t["ang"], 1))
        if k in vistos and t["level"] != 0:
            removidos.append(t)
        else:
            vistos.add(k)
            vivos.append(t)
    for t in vivos:
        t["caixa"] = caixa(t["x"], t["y"], t)

    def livre(t, nova):
        if any(o is not t and _sobrepoe(nova, o["caixa"], TOLERANCIA_TOQUE) for o in vivos):
            return False
        if any(_sobrepoe(nova, p) for p in pilares):
            return False
        miolo = (nova[0] + 1.0, nova[1] + 1.0, nova[2] - 1.0, nova[3] - 1.0)
        return not any(_segmento_cruza_caixa(s, miolo) for s in linhas)

    def conflitos(t):
        return [o for o in vivos if o is not t and _sobrepoe(t["caixa"], o["caixa"], TOLERANCIA_TOQUE)]

    movidos, sem_posicao = [], []
    ordem = sorted((t for t in vivos if t["level"] in PRIORIDADE_MOVER),
                   key=lambda t: (PRIORIDADE_MOVER[t["level"]], t["x"], t["y"]))
    for t in ordem:
        cs = conflitos(t)
        if not cs:
            continue
        # entre dois textos da mesma prioridade só o primeiro visitado se move: ao sair, o outro fica livre
        ux, uy = math.cos(math.radians(t["ang"])), math.sin(math.radians(t["ang"]))
        achou = False
        for k in range(1, int(ALCANCE_AJUSTE / PASSO_AJUSTE) + 1):
            for sinal in (1, -1):
                s = sinal * k * PASSO_AJUSTE
                nx, ny = t["x"] + s * ux, t["y"] + s * uy
                nova = caixa(nx, ny, t)
                if livre(t, nova):
                    movidos.append({"texto": t["txt"], "nivel": t["level"], "de": (round(t["x"], 1), round(t["y"], 1)),
                                    "para": (round(nx, 1), round(ny, 1)), "conflito": [o["txt"] for o in cs]})
                    t["nx"], t["ny"], t["caixa"] = nx, ny, nova
                    achou = True
                    break
            if achou:
                break
        if not achou:
            sem_posicao.append({"texto": t["txt"], "nivel": t["level"], "em": (round(t["x"], 1), round(t["y"], 1)),
                                "conflito": [o["txt"] for o in cs]})

    # 2. regrava (apaga do fim para o início: posições anteriores seguem válidas)
    apagar = sorted([t["pos"] for t in removidos] + [t["pos"] for t in vivos if "nx" in t], reverse=True)
    for p in apagar:
        dwg.edit.Erase(p)
    for t in vivos:
        if "nx" in t:
            dwg.draw.level = t["level"]
            dwg.draw.color = t["cor"]
            dwg.draw.style = t["style"]
            dwg.draw.Text(t["nx"], t["ny"], t["h"], t["ang"], t["txt"])
    return {"movidos": movidos, "repeticoes_removidas": len(removidos), "sem_posicao_livre": sem_posicao}


# ---------------------------------------------------------------- contrapiso
NIVEL_X_LAJE = 241        # X de laje na planta de formas
NIVEL_CA = 10             # "CA" (contrapiso armado), no lugar do nome da laje
NIVEL_CA_ESPESSURA = 13   # "h=10" logo abaixo
ALTURA_CA = 12.0
ALTURA_CA_ESPESSURA = 10.0
DY_CA = 3.0               # base do "CA" acima do cruzamento do X
DY_CA_ESPESSURA = -14.0   # base do "h=.." abaixo do cruzamento (17 cm abaixo do "CA", como na R01)


def _diagonais(segs, tol: float = 0.5):
    """
    Junta segmentos colineares (diagonal interrompida por viga, furo etc.) numa só diagonal.
    Cada diagonal vem como (x1, y1, x2, y2, [índices dos segmentos que a formam]).
    """
    import math
    norm = []
    for x1, y1, x2, y2 in segs:
        if (x2, y2) < (x1, y1):
            x1, y1, x2, y2 = x2, y2, x1, y1
        norm.append((x1, y1, x2, y2))
    usado = [False] * len(norm)
    out = []
    for i, s in enumerate(norm):
        if usado[i]:
            continue
        usado[i] = True
        grupo = [s]
        indices = [i]
        ux, uy = s[2] - s[0], s[3] - s[1]
        n = math.hypot(ux, uy)
        if n < 1e-9:
            continue
        ux, uy = ux / n, uy / n
        mudou = True
        while mudou:
            mudou = False
            for j, t in enumerate(norm):
                if usado[j]:
                    continue
                vx, vy = t[2] - t[0], t[3] - t[1]
                m = math.hypot(vx, vy)
                if m < 1e-9 or abs(ux * vy / m - uy * vx / m) > 2e-3:
                    continue
                if abs((t[0] - s[0]) * uy - (t[1] - s[1]) * ux) > tol or \
                        abs((t[2] - s[0]) * uy - (t[3] - s[1]) * ux) > tol:
                    continue
                usado[j] = True
                grupo.append(t)
                indices.append(j)
                mudou = True
        pts = [(g[0], g[1]) for g in grupo] + [(g[2], g[3]) for g in grupo]
        proj = [(q[0] - s[0]) * ux + (q[1] - s[1]) * uy for q in pts]
        a, b = pts[proj.index(min(proj))], pts[proj.index(max(proj))]
        out.append((a[0], a[1], b[0], b[1], indices))
    return out


def _cruzamento(a, b):
    """Ponto de cruzamento de dois segmentos e a posição relativa (t, u) em cada um."""
    x1, y1, x2, y2 = a[:4]
    x3, y3, x4, y4 = b[:4]
    den = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
    if abs(den) < 1e-9:
        return None
    t = ((x1 - x3) * (y3 - y4) - (y1 - y3) * (x3 - x4)) / den
    u = -((x1 - x2) * (y1 - y3) - (y1 - y2) * (x1 - x3)) / den
    return (x1 + t * (x2 - x1), y1 + t * (y2 - y1), t, u)


def detectar_x_lajes(dwg: Any, na_estrutura):
    """
    X de laje (nível 241) da planta: (cruzamento, retângulo envolvente, posições dos
    elementos que o desenham) de cada par de diagonais que se cruzam. Primeiro os X
    "cheios" (cruzam perto do meio das duas), depois os que sobraram com diagonal parcial.
    """
    it = dwg.iterator
    it.Begin()
    segs, pos_seg = [], []
    while True:
        pos = it.GetElementReadPosition()
        if pos and it.level == NIVEL_X_LAJE and na_estrutura(it.x1, it.y1):
            if it.elementName == "Linha":
                segs.append((it.x1, it.y1, it.x2, it.y2))
                pos_seg.append(pos)
            elif it.elementName == "Polyline":
                pts = [it.GetPolylinePt(i) for i in range(it.xySize)]
                for i in range(len(pts) - 1):
                    segs.append((pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1]))
                    pos_seg.append(pos)
        if not it.Next():
            break
    diag = [d for d in _diagonais(segs) if abs(d[2] - d[0]) > 5 and abs(d[3] - d[1]) > 5]
    xs, usados = [], set()
    for faixa in ((0.3, 0.7), (0.05, 0.95)):
        for i in range(len(diag)):
            for j in range(i + 1, len(diag)):
                if i in usados or j in usados:
                    continue
                c = _cruzamento(diag[i], diag[j])
                if c and faixa[0] < c[2] < faixa[1] and faixa[0] < c[3] < faixa[1]:
                    px = [diag[i][0], diag[i][2], diag[j][0], diag[j][2]]
                    py = [diag[i][1], diag[i][3], diag[j][1], diag[j][3]]
                    posicoes = sorted({pos_seg[k] for k in diag[i][4] + diag[j][4]})
                    xs.append(((c[0], c[1]), (min(px), min(py), max(px), max(py)), posicoes))
                    usados |= {i, j}
    return xs


def ler_marcas_contrapiso(TQSDwg: Any, caminho: str, caminho_for: str):
    """Marcas "CA"/"h=.." da planta de outra prancha, levadas para as coordenadas do FOR."""
    import tempfile
    fd, tmp = tempfile.mkstemp(suffix=".DWG", prefix="geocp_")
    os.close(fd)
    shutil.copy2(caminho, tmp)  # caminho longo é lido de forma inconsistente pelo TQSDwg
    try:
        ox, oy = _offset_moldura(TQSDwg, tmp)
        dx, dy, _ = calcular_deslocamento(TQSDwg, tmp, caminho_for, ox, oy)
        dwg = TQSDwg.Dwg()
        dwg.file.Open(tmp)
        it = dwg.iterator
        it.Begin()
        marcas = []
        while True:
            if it.GetElementReadPosition() and it.elementName == "Texto" \
                    and it.level in (NIVEL_CA, NIVEL_CA_ESPESSURA) \
                    and it.y1 < Y_ESTRUTURA + oy:
                marcas.append((it.level, it.x1 - dx, it.y1 - dy, it.text.strip()))
            if not it.Next():
                break
        dwg.file.Close()
        return marcas
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def inserir_contrapiso(dwg: Any, na_estrutura, marcas_ref, espessura: Optional[float]) -> Dict[str, Any]:
    """
    Troca o X de cada laje de contrapiso por "CA" e "h=..": apaga as diagonais do X
    (nível 241) e escreve os textos no cruzamento. Vale para os X que tinham "CA" na
    referência (ou todos, quando só a espessura é dada). Os textos ficam alinhados à
    esquerda, centrados pela largura do "h=..", como na prancha emitida.
    """
    cas = [(x, y) for lvl, x, y, t in marcas_ref if lvl == NIVEL_CA and t == "CA"]
    esp_ref = [t for lvl, x, y, t in marcas_ref if lvl == NIVEL_CA_ESPESSURA and t.lower().startswith("h=")]
    if not cas and espessura is None:
        return {"x_lajes": None, "marcados": 0}
    if espessura is not None:
        texto_esp = f"h={espessura:g}"
    else:
        texto_esp = max(set(esp_ref), key=esp_ref.count) if esp_ref else None

    xs = detectar_x_lajes(dwg, na_estrutura)

    def contem(x, p):
        return x[1][0] < p[0] < x[1][2] and x[1][1] < p[1] < x[1][3]

    alvo = [x for x in xs if any(contem(x, p) for p in cas)] if cas else xs
    sem_x = [[round(p[0], 1), round(p[1], 1)] for p in cas if not any(contem(x, p) for x in xs)]

    # apaga do fim para o início: as posições anteriores continuam válidas
    for p in sorted({p for x in alvo for p in x[2]}, reverse=True):
        dwg.edit.Erase(p)

    largura = max(LARGURA_CARACTERE * ALTURA_CA * 2,
                  LARGURA_CARACTERE * ALTURA_CA_ESPESSURA * len(texto_esp or ""))
    dwg.draw.color = -1  # cor do nível
    dwg.draw.style = 0
    for (cx, cy), _, _ in alvo:
        x0 = cx - largura / 2.0
        dwg.draw.level = NIVEL_CA
        dwg.draw.Text(x0, cy + DY_CA, ALTURA_CA, 0.0, "CA")
        if texto_esp:
            dwg.draw.level = NIVEL_CA_ESPESSURA
            dwg.draw.Text(x0, cy + DY_CA_ESPESSURA, ALTURA_CA_ESPESSURA, 0.0, texto_esp)
    return {
        "x_lajes": len(xs),
        "marcados": len(alvo),
        "espessura": texto_esp,
        "x_apagados": len(alvo),
        "x_sem_marca": [[round(x[0][0], 1), round(x[0][1], 1)] for x in xs if all(x[0] != a[0] for a in alvo)],
        "marcas_sem_x": sem_x,
    }


# ------------------------------------------------- várias plantas na mesma prancha
NIVEIS_PILAR = (2, 3, 4)   # contorno dos pilares que nascem / continuam / morrem (DESFOR.DAT)
NIVEL_LIGACAO = 211        # tracejado (estilo 1) na tabela de níveis e sem uso no DESFOR.DAT
FOLGA_PLANTAS = 400.0      # espaço entre plantas empilhadas (cm; 8 mm na escala 1:50)


def _cabecalho_tqs(textos) -> set:
    """Índices do cabeçalho provisório: "Planta <pav>" (222) e o "Escala 1:nn" (221) logo abaixo."""
    idx = set()
    for i, t in textos:
        if t["l"] == 222 and t["g"][4].startswith("Planta "):
            idx.add(i)
            for j, s in textos:
                if s["l"] == 221 and s["g"][4].startswith("Escala 1:") and \
                        abs(s["g"][0] - t["g"][0]) < 1.0 and 0.0 < t["g"][1] - s["g"][1] < 60.0:
                    idx.add(j)
    return idx


def _pilares_da_planta(itens) -> Dict[str, Tuple[float, float, float, float]]:
    """Contorno de cada pilar pelo nome, associando o título (nível 9) à posição padrão do TQS."""
    import re
    rects = []
    for e in itens:
        if e["t"] == "Polyline" and e["l"] in NIVEIS_PILAR and len(e["g"]) >= 4:
            p = e["g"]
            if abs(p[0][0] - p[-1][0]) < 1e-6 and abs(p[0][1] - p[-1][1]) < 1e-6:
                xs = [q[0] for q in p]
                ys = [q[1] for q in p]
                rects.append((min(xs), min(ys), max(xs), max(ys)))
    pilares: Dict[str, Tuple[float, float, float, float]] = {}
    for e in itens:
        if e["t"] != "Texto" or e["l"] != 9 or abs(e["g"][3]) > 0.01:
            continue
        nome = e["g"][4].strip()
        if not re.fullmatch(r"P\d+[A-Z]?", nome) or nome in pilares or not rects:
            continue
        x, y, h = e["g"][0], e["g"][1], e["g"][2]
        topo = y + ALTURA_UTIL * h
        padrao = [r for r in rects if abs(r[2] + FOLGA_ROTULO - x) < 0.5 and -3.0 * h < r[1] - topo < 3.0 * h]
        cands = padrao or rects
        pilares[nome] = min(cands, key=lambda r: (max(r[0] - x, x - r[2], 0.0) ** 2 + max(r[1] - topo, y - r[3], 0.0) ** 2))
    return pilares


def ler_planta(TQSDwg: Any, caminho: str) -> Dict[str, Any]:
    """
    Planta de um FOR para pôr em outra prancha: primitivas com nível, cor e estilo crus
    (blocos percorridos por dentro, em coordenadas globais), inserções de bloco de 1º nível,
    extensão sem o cabeçalho provisório e contornos dos pilares por nome.
    """
    import tempfile
    fd, tmp = tempfile.mkstemp(suffix=".DWG", prefix="geopl_")
    os.close(fd)
    shutil.copy2(caminho, tmp)  # caminho longo é lido de forma inconsistente pelo TQSDwg
    itens: List[Dict[str, Any]] = []
    blocos: List[Dict[str, Any]] = []
    try:
        dwg = TQSDwg.Dwg()
        dwg.file.Open(tmp)
        it = dwg.iterator
        it.blockReadDelimiterMode = 1
        it.Begin()
        pilha: List[str] = []
        while True:
            pos = it.GetElementReadPosition()
            if pos:
                el = it.elementName
                if el == "Bloco":
                    if not pilha:
                        blocos.append({"nome": it.blockName, "l": it.level, "cor": _cor_crua(dwg, pos),
                                       "x": it.x1, "y": it.y1, "ex": it.xScale, "ey": it.yScale,
                                       "ang": it.insertAngle})
                    pilha.append(it.blockName)
                elif el == "Fim de bloco":
                    if pilha:
                        pilha.pop()
                elif el in ("Linha", "Polyline", "Texto", "Circulo", "Arco"):
                    try:
                        cor, _, est, _ = dwg.edit._Edit__LerAtribElem(pos)
                    except Exception:
                        cor, est = -1, -1
                    e = {"t": el, "l": it.level, "cor": cor, "est": est,
                         "bloco": len(blocos) - 1 if pilha else None}
                    if el == "Linha":
                        e["g"] = (it.x1, it.y1, it.x2, it.y2)
                    elif el == "Polyline":
                        e["g"] = [it.GetPolylinePt(i) for i in range(it.xySize)]
                        e["fill"] = it.isFilled
                    elif el == "Texto":
                        # textAlignment não é lido ("ialintxt indefinido" no TQS aberto): o FOR usa à esquerda
                        e["g"] = (it.x1, it.y1, it.textHeight, it.textAngle, it.text)
                    elif el == "Circulo":
                        e["g"] = (it.xc, it.yc, it.radius)
                    else:
                        e["g"] = (it.xc, it.yc, it.radius, it.startAngle, it.endAngle)
                    itens.append(e)
            if not it.Next():
                break
        dwg.file.Close()
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass

    cab = _cabecalho_tqs([(i, e) for i, e in enumerate(itens) if e["t"] == "Texto"])
    for i in cab:
        itens[i]["cabecalho"] = True
    ext = [1e18, 1e18, -1e18, -1e18]
    for e in itens:
        if e.get("cabecalho"):
            continue
        for x0, y0, x1, y1 in _caixas_elemento(e):
            ext = [min(ext[0], x0), min(ext[1], y0), max(ext[2], x1), max(ext[3], y1)]
    return {"caminho": caminho, "itens": itens, "blocos": blocos, "extensao": tuple(ext),
            "pilares": _pilares_da_planta([e for e in itens if not e.get("cabecalho")]),
            "cabecalho": [itens[i]["g"][4] for i in sorted(cab)]}


def _caixas_elemento(e, dx: float = 0.0, dy: float = 0.0) -> List[Tuple[float, float, float, float]]:
    """Retângulos que o elemento ocupa (segmentos de linha viram retângulos achatados)."""
    g = e["g"]
    if e["t"] == "Linha":
        return [(min(g[0], g[2]) + dx, min(g[1], g[3]) + dy, max(g[0], g[2]) + dx, max(g[1], g[3]) + dy)]
    if e["t"] == "Polyline":
        return [(min(a[0], b[0]) + dx, min(a[1], b[1]) + dy, max(a[0], b[0]) + dx, max(a[1], b[1]) + dy)
                for a, b in zip(g, g[1:])] or [(g[0][0] + dx, g[0][1] + dy, g[0][0] + dx, g[0][1] + dy)]
    if e["t"] in ("Circulo", "Arco"):
        return [(g[0] - g[2] + dx, g[1] - g[2] + dy, g[0] + g[2] + dx, g[1] + g[2] + dy)]
    c = _caixa_texto(g[0], g[1], g[2], g[3], len(g[4]))
    return [(c[0] + dx, c[1] + dy, c[2] + dx, c[3] + dy)]


def desenhar_planta(dwg: Any, planta: Dict[str, Any], dx: float, dy: float) -> Dict[str, int]:
    """
    Copia a planta transladada de (dx, dy), sem o cabeçalho provisório, com os blocos
    explodidos: um bloco de mesmo nome na prancha pode ter outro conteúdo (ex.: o $DESNIV
    traz a cota do nível). Nível, cor e estilo crus do FOR (-1 = do nível); poligonal
    preenchida continua preenchida.
    """
    n = 0
    for e in planta["itens"]:
        if e.get("cabecalho"):
            continue
        g = e["g"]
        dwg.draw.level = e["l"]
        dwg.draw.color = e["cor"]
        dwg.draw.style = e["est"]
        if e["t"] == "Linha":
            dwg.draw.Line(g[0] + dx, g[1] + dy, g[2] + dx, g[3] + dy)
        elif e["t"] == "Polyline":
            if len(g) < 2:
                continue
            dwg.draw.PolyEnterXY([[p[0] + dx, p[1] + dy] for p in g])
            if e.get("fill"):
                dwg.draw.PolylineFilled()
            else:
                dwg.draw.Polyline()
        elif e["t"] == "Texto":
            dwg.draw.Text(g[0] + dx, g[1] + dy, g[2], g[3], g[4])
        elif e["t"] == "Circulo":
            dwg.draw.Circle(g[0] + dx, g[1] + dy, g[2])
        else:
            dwg.draw.Arc(g[0] + dx, g[1] + dy, g[2], g[3], g[4])
        n += 1
    return {"elementos": n, "blocos_explodidos": len(planta["blocos"])}


def ligacoes_pilares(planta_a: Dict[str, Any], dya: float, planta_b: Dict[str, Any], dyb: float,
                     tol: float = 1.0) -> List[Dict[str, Any]]:
    """
    Linhas verticais que ligam, entre duas plantas empilhadas (A acima de B, mesmas
    coordenadas X), os pilares que existem nas duas na mesma posição. Uma linha por
    prumada: da face inferior do pilar mais baixo da prumada em A à face superior do
    mais alto em B. A prumada só é ligada se a linha não cruza nenhum outro elemento
    das plantas (descontados os dois pilares das pontas).
    """
    comuns = []
    for nome, ra in planta_a["pilares"].items():
        rb = planta_b["pilares"].get(nome)
        if rb and all(abs(u - v) < tol for u, v in zip(ra, rb)):
            comuns.append((nome, ra))
    prumadas: List[List[Tuple[str, Tuple[float, float, float, float]]]] = []
    for nome, r in sorted(comuns, key=lambda c: (c[1][0] + c[1][2]) / 2.0):
        xc = (r[0] + r[2]) / 2.0
        if prumadas and abs((prumadas[-1][0][1][0] + prumadas[-1][0][1][2]) / 2.0 - xc) < tol:
            prumadas[-1].append((nome, r))
        else:
            prumadas.append([(nome, r)])

    # (caixa, é contorno de pilar?): encostar na face de um pilar vizinho não é cruzar
    obst = [(c, e["l"] in NIVEIS_PILAR) for e in planta_a["itens"] if not e.get("cabecalho")
            for c in _caixas_elemento(e, 0.0, dya)] + \
           [(c, e["l"] in NIVEIS_PILAR) for e in planta_b["itens"] if not e.get("cabecalho")
            for c in _caixas_elemento(e, 0.0, dyb)]
    encosto = 0.5  # cm

    linhas = []
    for pr in prumadas:
        xc = sum((r[0] + r[2]) / 2.0 for _, r in pr) / len(pr)
        na, ra = min(pr, key=lambda c: c[1][1])   # mais baixo em A
        nb, rb = max(pr, key=lambda c: c[1][3])   # mais alto em B
        y1, y2 = ra[1] + dya, rb[3] + dyb
        if y1 <= y2:
            continue
        pa = (ra[0], ra[1] + dya, ra[2], ra[3] + dya)
        pb = (rb[0], rb[1] + dyb, rb[2], rb[3] + dyb)
        cruza = []
        for c, de_pilar in obst:
            if de_pilar:
                na_faixa = c[0] + encosto < xc < c[2] - encosto
            else:
                na_faixa = c[0] - encosto <= xc <= c[2] + encosto  # linha sobre linha também conta
            if na_faixa and c[1] < y1 - tol and c[3] > y2 + tol:
                dentro = lambda p: p[0] - tol <= c[0] and c[2] <= p[2] + tol and p[1] - tol <= c[1] and c[3] <= p[3] + tol
                if not (dentro(pa) or dentro(pb)):
                    cruza.append(c)
        linhas.append({"x": round(xc, 1), "y1": round(y1, 1), "y2": round(y2, 1), "de": na, "ate": nb,
                       "pilares": [n for n, _ in pr], "ligada": not cruza})
    return linhas


class CAGeometryBuilder:
    """
    Construtor e montador executivo de pranchas de Geometria de Concreto Armado (TQS CA).
    Combina a forma estrutural recém-processada (FOR000x.DWG) com a prancha executiva
    (Moldura ABNT Nível 100, Título Executivo Níveis 222/250 e Notas/Legendas Técnicas),
    gerando o GEO_<PAVIMENTO>.DWG final com fidelidade estrutural de 100%.
    """

    def __init__(self):
        configurar_ambiente_tqs_64()
        from TQS import TQSDwg
        self.TQSDwg = TQSDwg

    def montar_geometria(
        self,
        pasta_pavimento: str,
        nome_pavimento: str,
        nome_edificio: str = "",
        for_dwg_nome: Optional[str] = None,
        geo_dwg_nome: Optional[str] = None,
        escala: float = 50.0,
        caminho_referencia: Optional[str] = None,
        deslocamento: Optional[Tuple[float, float]] = None,
        contrapiso_referencia: Optional[str] = None,
        contrapiso_espessura: Optional[float] = None,
        titulo: Optional[str] = None,
        plantas_adicionais: Optional[List[Dict[str, Any]]] = None,
        ligar_pilares: bool = True,
        nivel_ligacao: int = NIVEL_LIGACAO,
        folga_plantas: float = FOLGA_PLANTAS,
    ) -> Dict[str, Any]:
        """
        Executa a montagem completa da geometria executiva do pavimento:
        1. Localiza FOR000x.DWG e GEO_*.DWG na pasta do pavimento.
        2. Realiza backup preventivo de GEO_*.DWG.
        3. Extrai moldura, título e notas técnicas da prancha de referência existente.
        4. Clona a base pura de FOR000x.DWG para GEO_*.DWG.
        5. Purga os cabeçalhos provisórios do TQS.
        6. Insere a moldura, o título executivo e as notas/legendas técnicas.
        7. Ajusta a escala e audita a integridade geométrica.

        Contrapiso: os X de laje (nível 241) que tinham "CA" na prancha de referência
        recebem de novo "CA" / "h=..". ``contrapiso_referencia`` usa outra prancha (ex.: a
        última revisão) como fonte dessas marcas; ``contrapiso_espessura`` sem marcas na
        referência põe "CA" / "h=<esp>" em todos os X.

        ``titulo`` troca o texto do título executivo (nível 222) copiado da referência, para
        quando a referência é a prancha de outro pavimento (ex.: "GEOMETRIA - COBERTURA").

        ``plantas_adicionais`` (``[{"caminho_for": ..., "titulo": ...}, ...]``) põe outras
        plantas na mesma prancha, empilhadas logo abaixo da planta do pavimento, com as mesmas
        coordenadas X (o modelo do edifício é um só). A planta do pavimento fica intacta; as
        adicionais entram copiadas (blocos já conhecidos reinseridos, os demais explodidos).
        A pilha é centrada na altura da moldura (``deslocamento`` só define o X), cada planta
        recebe o título da referência alinhado ao seu topo e, com ``ligar_pilares``, uma linha
        tracejada (nível ``nivel_ligacao``, estilo e cor do nível) liga cada prumada de
        pilares comuns entre plantas vizinhas quando o caminho entre elas está livre.
        """
        if not os.path.exists(pasta_pavimento):
            raise FileNotFoundError(f"Pasta do pavimento não encontrada: {pasta_pavimento}")

        # Localiza arquivo FOR*.DWG
        if not for_dwg_nome:
            cand_for = [f for f in os.listdir(pasta_pavimento) if f.upper().startswith("FOR") and f.upper().endswith(".DWG") and not f.upper().endswith("M.DWG")]
            if not cand_for:
                raise FileNotFoundError(f"Nenhum arquivo FOR*.DWG encontrado em {pasta_pavimento}")
            for_dwg_nome = sorted(cand_for)[0]
        
        caminho_for = os.path.join(pasta_pavimento, for_dwg_nome)
        if not os.path.exists(caminho_for):
            raise FileNotFoundError(f"Arquivo FOR não encontrado: {caminho_for}")

        # Determina candidatos de GEO_*.DWG na pasta
        cand_geo = [f for f in os.listdir(pasta_pavimento) if f.upper().startswith("GEO") and f.upper().endswith(".DWG") and "BKP" not in f.upper() and "TEST" not in f.upper()]
        ativos = [f for f in cand_geo if not any(r in f.upper() for r in ["-R", "_R"])]

        # Determina arquivo de referência existente para extrair Moldura, Título e Notas
        caminho_ref = None
        if ativos:
            caminho_ref = os.path.join(pasta_pavimento, ativos[0])
        elif cand_geo:
            caminho_ref = os.path.join(pasta_pavimento, cand_geo[0])

        if not geo_dwg_nome:
            if ativos:
                geo_dwg_nome = ativos[0]
            elif cand_geo:
                geo_dwg_nome = cand_geo[0]
            else:
                geo_dwg_nome = f"GEO_{nome_pavimento.replace('PISO DO ', '')}.DWG"

        caminho_geo = os.path.join(pasta_pavimento, geo_dwg_nome)
        if caminho_referencia:
            if not os.path.isfile(caminho_referencia):
                raise FileNotFoundError(f"GEO de referência não encontrado: {caminho_referencia}")
            caminho_ref = caminho_referencia
        if not caminho_ref:
            caminho_ref = caminho_geo

        # 1. Backup Preventivo
        from src.core.backup import criar_backup
        bkp_path = criar_backup(caminho_geo)
        backup_criado = bkp_path is not None

        # A referência é lida de uma cópia temporária: caminhos longos (ex.: dentro de
        # backup_claude) são lidos de forma inconsistente pelo TQSDwg.
        import tempfile
        tmp_ref = None
        if os.path.exists(caminho_ref):
            fd, tmp_ref = tempfile.mkstemp(suffix=".DWG", prefix="georef_")
            os.close(fd)
            shutil.copy2(caminho_ref, tmp_ref)

        # Deslocamento entre a estrutura da prancha de referência e o FOR atual
        # (muda quando a origem do modelo é alterada).
        # ``deslocamento`` (ponto_ref = ponto_for + d) força o valor quando a estrutura da
        # referência já não está nas coordenadas da moldura (ex.: GEO montado antes da correção).
        dx, dy, pontos_casados = 0.0, 0.0, 0
        ox, oy = _offset_moldura(self.TQSDwg, tmp_ref) if tmp_ref else (0.0, 0.0)
        if deslocamento is not None:
            dx, dy = float(deslocamento[0]), float(deslocamento[1])
            pontos_casados = -1
        elif tmp_ref:
            dx, dy, pontos_casados = calcular_deslocamento(self.TQSDwg, tmp_ref, caminho_for, ox, oy)

        # 1a. Várias plantas: a do pavimento no topo e as adicionais logo abaixo, a pilha
        #     centrada na altura da moldura da referência.
        plantas: List[Dict[str, Any]] = []
        if plantas_adicionais:
            if not tmp_ref:
                raise FileNotFoundError("Várias plantas na prancha exigem uma prancha de referência (moldura).")
            mold = _extensao_moldura(self.TQSDwg, tmp_ref)
            if mold is None:
                raise ValueError(f"A referência não tem moldura (nível 100): {caminho_ref}")
            base = ler_planta(self.TQSDwg, caminho_for)
            base["titulo"] = titulo
            plantas = [base]
            for pa in plantas_adicionais:
                if not os.path.isfile(pa["caminho_for"]):
                    raise FileNotFoundError(f"FOR da planta adicional não encontrado: {pa['caminho_for']}")
                p = ler_planta(self.TQSDwg, pa["caminho_for"])
                p["titulo"] = pa.get("titulo")
                plantas.append(p)
            alturas = [p["extensao"][3] - p["extensao"][1] for p in plantas]
            altura_pilha = sum(alturas) + folga_plantas * (len(plantas) - 1)
            topo_ref = mold[3] - ((mold[3] - mold[1]) - altura_pilha) / 2.0
            dx = float(deslocamento[0]) if deslocamento is not None else 0.0
            dy = topo_ref - base["extensao"][3]
            pontos_casados = -1
            topo = base["extensao"][3]  # coordenadas do GEO = do FOR do pavimento
            for p, h in zip(plantas, alturas):
                p["dy"] = topo - p["extensao"][3]
                p["topo"] = topo
                topo -= h + folga_plantas

        # Planta (sem notas, título e moldura): numa prancha só a faixa abaixo das notas;
        # com várias plantas, tudo à esquerda da coluna de notas.
        if plantas:
            def na_estrutura(x, y):
                return x + dx < X_NOTAS + ox
        else:
            def na_estrutura(x, y):
                return y + dy < Y_ESTRUTURA + oy

        # 2. Coleta de elementos de prancha (Moldura, Título, Notas) da prancha de referência
        moldura_elems = []
        title_elems = []
        notes_elems = []
        marcas_ref = []  # textos de contrapiso da referência, já em coordenadas do FOR

        if tmp_ref:
            dwg_src = self.TQSDwg.Dwg()
            dwg_src.file.Open(tmp_ref)
            it = dwg_src.iterator
            it.Begin()
            vistos = set()  # chaves de elementos de nota já coletados (descarta duplicatas exatas)

            while True:
                pos_src = it.GetElementReadPosition()
                if pos_src:
                    cor = _cor_crua(dwg_src, pos_src)  # pos só vale dentro deste Open
                    lvl = it.level
                    name = it.elementName
                    # Blocos são explodidos: o iterador percorre os elementos internos já em
                    # coordenadas globais, e eles são copiados soltos. Reinserir o bloco também
                    # duplicaria esses elementos a cada execução (e nem todo bloco existe no FOR).
                    # "Indefinido" é o 1º elemento do DWG lido com o buffer de polilinha de outro
                    # elemento; copiá-lo criava uma polilinha repetida a cada execução.
                    if name in ("Bloco", "Fim de bloco", "Indefinido"):
                        if not it.Next():
                            break
                        continue
                    x = it.x1
                    y = it.y1
                    is_zero = (x == 0.0 and y == 0.0 and name in ["Fim de bloco", "Fim de objeto", "Objeto"])

                    # Moldura 180-70 (Nível 100)
                    if lvl == 100:
                        if name == "Linha":
                            moldura_elems.append(("Linha", cor, it.style, it.x1, it.y1, it.x2, it.y2))
                        elif name == "Texto":
                            moldura_elems.append(("Texto", cor, it.style, it.x1, it.y1, it.textHeight, it.textAngle, it.text))

                    # Título Executivo
                    elif lvl in [222, 250] and x <= 11000 + ox and y >= -2300 + oy:
                        if name == "Texto":
                            title_elems.append(("Texto", lvl, cor, it.style, it.x1, it.y1, it.textHeight, it.textAngle, it.text))

                    # Notas Técnicas e Legendas (X >= 16200 e Y >= -2350 na prancha padrão)
                    elif x >= X_NOTAS + ox and y >= Y_ESTRUTURA + oy and lvl != 100 and not is_zero:
                        item = {"name": name, "level": lvl, "color": cor, "style": it.style}
                        geom = _geom_elemento(it, name)
                        if name == "Linha":
                            item["coords"] = (it.x1, it.y1, it.x2, it.y2)
                        elif name == "Texto":
                            item["coords"] = (it.x1, it.y1, it.textHeight, it.textAngle, it.text)
                        elif name == "Circulo":
                            item["coords"] = (it.xc, it.yc, it.radius)
                        elif name == "Polyline":
                            item["pts"] = [it.GetPolylinePt(i) for i in range(it.xySize)]
                        if geom is not None:
                            # chave em coordenadas do FOR, para comparar com o que o FOR já tem
                            chave = (name, lvl, cor, _geom_transladada(name, geom, dx, dy))
                            item["chave"] = chave
                            if chave not in vistos:
                                vistos.add(chave)
                                notes_elems.append(item)

                    # Marcas de contrapiso na planta ("CA" no nível 10 + "h=.." no nível 13)
                    elif name == "Texto" and lvl in (NIVEL_CA, NIVEL_CA_ESPESSURA) and \
                            y < Y_ESTRUTURA + oy:
                        marcas_ref.append((lvl, it.x1 - dx, it.y1 - dy, it.text.strip()))
                if not it.Next():
                    break
            dwg_src.file.Close()
            try:
                os.remove(tmp_ref)
            except OSError:
                pass

        # 3. Base pura a partir do FOR000x.DWG
        shutil.copy2(caminho_for, caminho_geo)
        dwg_geo = self.TQSDwg.Dwg()
        dwg_geo.file.Open(caminho_geo)

        # 4. Purgar cabeçalho provisório do TQS (limites em coordenadas da referência,
        #    convertidos para as do FOR pelo deslocamento)
        it_g = dwg_geo.iterator
        it_g.Begin()
        to_erase = []
        ja_no_for = set()  # elementos do FOR que caem na faixa de notas não são recopiados
        planta_hdr, escala_hdr = [], []  # cabeçalho do TQS: "Planta <pav>" (222) + "Escala 1:nn" (221)
        while True:
            pos = it_g.GetElementReadPosition()
            if pos:
                nome_g = it_g.elementName
                if nome_g in ("Linha", "Texto", "Circulo", "Polyline"):
                    g = _geom_elemento(it_g, nome_g)
                    if g is not None:
                        ja_no_for.add((nome_g, it_g.level, _cor_crua(dwg_geo, pos), g))
                # `text` fica com o valor do último Texto lido: só vale para elementos Texto
                # (senão linhas/blocos herdam "Escala 1:50" e são apagados junto com o cabeçalho).
                txt = getattr(it_g, "text", "") if nome_g == "Texto" else ""
                if nome_g == "Texto":
                    if it_g.level == 222 and txt.startswith("Planta "):
                        planta_hdr.append((pos, it_g.x1, it_g.y1))
                    elif it_g.level == 221 and txt.startswith("Escala 1:"):
                        escala_hdr.append((pos, it_g.x1, it_g.y1))
                xr, yr = it_g.x1 + dx, it_g.y1 + dy
                if plantas:
                    pass  # com várias plantas o cabeçalho sai só pelo par "Planta"/"Escala" abaixo
                elif any(k in txt for k in ["Planta PISO", "Escala 1:50", "00-PISO", "01-PISO", "02-PISO", "03-PISO"]) and xr < 11000 + ox and yr >= -2450 + oy:
                    to_erase.append(pos)
                elif 8600 + ox <= xr <= 9250 + ox and -3360 + oy <= yr <= -3200 + oy:
                    to_erase.append(pos)
            if not it_g.Next():
                break

        # O cabeçalho provisório do FOR sai em qualquer posição (os limites acima só pegam o
        # dos pavimentos "PISO ..." na posição da prancha padrão): "Planta <pav>" no nível 222
        # e o "Escala 1:nn" do nível 221 logo abaixo dele.
        for p_pl, x_pl, y_pl in planta_hdr:
            to_erase.append(p_pl)
            for p_es, x_es, y_es in escala_hdr:
                if abs(x_es - x_pl) < 1.0 and 0.0 < y_pl - y_es < 60.0:
                    to_erase.append(p_es)
        to_erase = sorted(set(to_erase))

        for p in reversed(to_erase):
            dwg_geo.edit.Erase(p)

        # 5. Inserir elementos de prancha, transladados para as coordenadas do FOR.
        # Cor igual à do nível na tabela do GEO é a cor do nível "congelada" (uma execução
        # antiga gravava iterator.color): volta a ser -1, que é o mesmo visual.
        _tab_cores: Dict[int, int] = {}

        def _cor(nivel: int, cor: int) -> int:
            if cor == -1:
                return -1
            if nivel not in _tab_cores:
                try:
                    _tab_cores[nivel] = dwg_geo.levelstable.GetColor(nivel)
                except Exception:
                    _tab_cores[nivel] = None
            return -1 if cor == _tab_cores[nivel] else cor

        if moldura_elems:
            dwg_geo.draw.level = 100
            for m in moldura_elems:
                dwg_geo.draw.color = _cor(100, m[1])
                dwg_geo.draw.style = m[2]
                if m[0] == "Linha":
                    dwg_geo.draw.Line(m[3] - dx, m[4] - dy, m[5] - dx, m[6] - dy)
                elif m[0] == "Texto":
                    dwg_geo.draw.Text(m[3] - dx, m[4] - dy, m[5], m[6], m[7])

        # Título: uma vez (prancha de uma planta) ou um por planta, com o topo das letras do
        # título (nível 222) no topo da planta e o resto do bloco (ESCALA...) junto.
        grupos_titulo = [(0.0, titulo)]
        if plantas and title_elems:
            t222 = next((t for t in title_elems if t[1] == 222), None)
            if t222 is not None:
                y222 = t222[5] - dy
                grupos_titulo = [(p["topo"] - ALTURA_UTIL * t222[6] - y222, p.get("titulo")) for p in plantas]
        if title_elems:
            for ty, texto_222 in grupos_titulo:
                for t in title_elems:
                    dwg_geo.draw.level = t[1]
                    dwg_geo.draw.color = _cor(t[1], t[2])
                    dwg_geo.draw.style = t[3]
                    texto = texto_222 if (texto_222 and t[1] == 222) else t[8]
                    dwg_geo.draw.Text(t[4] - dx, t[5] - dy + ty, t[6], t[7], texto)

        # Plantas adicionais e linhas de ligação entre as prumadas de pilares
        copia_plantas, ligacoes = [], []
        for p in plantas[1:]:
            r = desenhar_planta(dwg_geo, p, 0.0, p["dy"])
            r.update({"for": p["caminho"], "dy": round(p["dy"], 1), "titulo": p.get("titulo"),
                      "cabecalho_removido": p["cabecalho"]})
            copia_plantas.append(r)
        if plantas and ligar_pilares:
            try:
                estilo_nivel = dwg_geo.levelstable.GetStyle(nivel_ligacao)
            except Exception:
                estilo_nivel = -1
            dwg_geo.draw.level = nivel_ligacao
            dwg_geo.draw.color = -1
            # estilo do nível quando ele já é tracejado; senão, tracejado (1) no elemento
            dwg_geo.draw.style = -1 if estilo_nivel not in (-1, 0) else 1
            for a, b in zip(plantas, plantas[1:]):
                for ln in ligacoes_pilares(a, a["dy"], b, b["dy"]):
                    if ln["ligada"]:
                        dwg_geo.draw.Line(ln["x"], ln["y1"], ln["x"], ln["y2"])
                    ligacoes.append(ln)

        notes_elems = [n for n in notes_elems if n.get("chave") not in ja_no_for]
        if notes_elems:
            for n in notes_elems:
                dwg_geo.draw.level = n["level"]
                dwg_geo.draw.color = _cor(n["level"], n["color"])
                dwg_geo.draw.style = n["style"]
                if n["name"] == "Linha":
                    x1, y1, x2, y2 = n["coords"]
                    dwg_geo.draw.Line(x1 - dx, y1 - dy, x2 - dx, y2 - dy)
                elif n["name"] == "Texto":
                    x, y, h, ang, txt = n["coords"]
                    dwg_geo.draw.Text(x - dx, y - dy, h, ang, txt)
                elif n["name"] == "Circulo":
                    xc, yc, r = n["coords"]
                    dwg_geo.draw.Circle(xc - dx, yc - dy, r)
                elif n["name"] == "Polyline":
                    dwg_geo.draw.PolyStart()
                    dwg_geo.draw.PolyEnterXY([[p[0] - dx, p[1] - dy] for p in n["pts"]])
                    dwg_geo.draw.Polyline()
                elif n["name"] == "Bloco":
                    bname, bx, by, escx, escy, bang = n["block"]
                    dwg_geo.draw.BlockInsert(bname, bx, by, escx, escy, bang)

        # 5a. Contrapiso: "CA" / "h=.." nos X de laje
        if contrapiso_referencia:
            if not os.path.isfile(contrapiso_referencia):
                raise FileNotFoundError(f"Prancha de referência do contrapiso não encontrada: {contrapiso_referencia}")
            marcas_ref = ler_marcas_contrapiso(self.TQSDwg, contrapiso_referencia, caminho_for)
        contrapiso = inserir_contrapiso(dwg_geo, na_estrutura, marcas_ref, contrapiso_espessura)

        # 5b. Anticolisão dos rótulos de pilar (pilares gêmeos de junta etc.)
        rotulos_movidos = resolver_rotulos_pilares(dwg_geo, na_estrutura)
        textos_ajustados = resolver_textos_sobrepostos(dwg_geo, na_estrutura)

        # Garante propriedades do desenho: Formas -> Planta de formas
        dwg_geo.settings.systemId = 2  # Formas (IEDFOR)
        dwg_geo.settings.subSystemId = 2  # Planta de formas
        dwg_geo.settings.scale = escala
        dwg_geo.file.Save()
        dwg_geo.file.Close()

        # 6. Auditoria de Integridade e Qualidade
        dwg_chk = self.TQSDwg.Dwg()
        dwg_chk.file.Open(caminho_geo)
        it_chk = dwg_chk.iterator
        it_chk.Begin()

        tot_elems = 0
        lvls_cnt = {}
        vigas_labels = []
        dim_labels = []
        form_lines = []
        ext_moldura = [1e18, 1e18, -1e18, -1e18]
        ext_estrutura = [1e18, 1e18, -1e18, -1e18]

        def _estende(e, x, y):
            e[0] = min(e[0], x); e[1] = min(e[1], y); e[2] = max(e[2], x); e[3] = max(e[3], y)

        while True:
            if it_chk.GetElementReadPosition():
                tot_elems += 1
                lvl = it_chk.level
                lvls_cnt[lvl] = lvls_cnt.get(lvl, 0) + 1
                if it_chk.elementName == "Linha":
                    if lvl == 100:
                        _estende(ext_moldura, it_chk.x1, it_chk.y1)
                        _estende(ext_moldura, it_chk.x2, it_chk.y2)
                    elif lvl == 235:
                        _estende(ext_estrutura, it_chk.x1, it_chk.y1)
                        _estende(ext_estrutura, it_chk.x2, it_chk.y2)

                if na_estrutura(it_chk.x1, it_chk.y1) and lvl != 100:
                    if it_chk.elementName == "Linha":
                        p1 = (round(it_chk.x1, 1), round(it_chk.y1, 1))
                        p2 = (round(it_chk.x2, 1), round(it_chk.y2, 1))
                        form_lines.append((min(p1, p2), max(p1, p2)))
                    elif it_chk.elementName == "Texto":
                        if lvl == 8:
                            vigas_labels.append(it_chk.text)
                        elif lvl == 11:
                            dim_labels.append(it_chk.text)
            if not it_chk.Next():
                break
        dwg_chk.file.Close()

        c_lines = Counter(form_lines)
        dups_lines = [k for k, v in c_lines.items() if v > 1]
        tem_moldura = ext_moldura[0] < ext_moldura[2]
        estrutura_na_moldura = (
            tem_moldura and ext_estrutura[0] < ext_estrutura[2]
            and ext_moldura[0] <= ext_estrutura[0] and ext_estrutura[2] <= ext_moldura[2]
            and ext_moldura[1] <= ext_estrutura[1] and ext_estrutura[3] <= ext_moldura[3]
        )

        return {
            "status": "sucesso",
            "sucesso": True,
            "caminho_geo": caminho_geo,
            "caminho_for": caminho_for,
            "caminho_referencia": caminho_ref,
            "backup_criado": bkp_path if backup_criado else None,
            "escala": escala,
            "deslocamento_prancha": {"dx": -dx, "dy": -dy, "pontos_casados": pontos_casados},
            "titulo": titulo or next((t[8] for t in title_elems if t[1] == 222), None),
            "cabecalho_for_removido": len(to_erase),
            "plantas_adicionais": copia_plantas,
            "ligacoes_pilares": ligacoes,
            "rotulos_pilares_movidos": rotulos_movidos,
            "textos_ajustados": textos_ajustados,
            "contrapiso": contrapiso,
            "auditoria": {
                "estrutura_dentro_da_moldura": estrutura_na_moldura,
                "extensao_moldura": [round(v, 1) for v in ext_moldura] if tem_moldura else None,
                "extensao_estrutura": [round(v, 1) for v in ext_estrutura],
                "total_elementos": tot_elems,
                "niveis": lvls_cnt,
                "total_vigas": len(vigas_labels),
                "vigas_amostra": sorted(vigas_labels)[:15],
                "total_dimensoes": len(dim_labels),
                "linhas_estruturais": len(form_lines),
                "linhas_duplicadas": len(dups_lines),
                "moldura_elementos": lvls_cnt.get(100, 0),
                "notas_elementos": len(notes_elems),
            }
        }
