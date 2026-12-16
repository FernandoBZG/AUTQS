"""
Plotagem em PDF de uma prancha do Editor de Plantas sem abrir o TQS.

O Editor de Plantas (e o TQSDwg.file.SaveAs(".PDF")) plota com o NCVRPLD.EXE, o motor
de plotagem do TQS: ele roda na pasta de trabalho e lê nela o SELDWG.TMP (lista de
plantas a plotar) e o NCVRPLD.TMP; ao terminar, grava "OK" no EXTDWG.TMP e o PDF
<ID>-Rnn.PDF ao lado do .CPL. O NCVRPLD.TMP escolhe o formato (FORMATOS_MOTOR): o motor
roda uma vez por formato (PDF e DXF por padrão, como o Editor de Plantas grava). O motor não preenche as variáveis da moldura: o carimbo
<ID>_CR.DWG precisa estar preenchido antes (o botão "Preencher" do editor), o que aqui é
feito por carimbo.preencher_carimbo.

Para não tocar no edifício, tudo acontece numa pasta temporária:
    <trabalho>\\edif\\PLANTAS\\<ID>.CPL      cópia do .CPL com caminhos absolutos
    <trabalho>\\edif\\PLANTAS\\<ID>_CR.DWG   carimbo preenchido pelo AUTQS
    <trabalho>\\edif\\desenho\\              pasta de trabalho do motor (*.TMP)
Os desenhos do edifício são só lidos. Na R05 da 054-EST-PB-0601-TP-1FIA o PDF gerado
assim ficou idêntico ao do Editor de Plantas (1200 dpi), exceto a hora no carimbo de plotagem.
"""
import os
import re
import shutil
import subprocess
import tempfile
import unicodedata
import winreg
from typing import Any, Dict, List, Optional

from src.skills.case_15_revisao_plantas.cpl import TIPO_CARIMBO, PlantaCPL, _para_arquivo
from src.skills.case_15_revisao_plantas.nomenclatura import RegrasNomenclatura

EXECUTAVEL_MOTOR = "NCVRPLD.EXE"
ARQUIVOS_CONFIG_EDIFICIO = ("PLANTAS.DAT", "NMCARQ.DAT")
TIMEOUT_PADRAO_S = 600
# NCVRPLD.TMP: 1ª linha 0 = DXF, 1 = dispositivo; 2ª linha (dispositivo) 0 = PLT/PLW, 1 = PDF, 2 = DWF, 3 = SVG.
FORMATOS_MOTOR = {"PDF": "1\n1\n", "DXF": "0\n1\n", "PLW": "1\n0\n", "DWF": "1\n2\n", "SVG": "1\n3\n"}
FORMATOS_PADRAO = ("PDF", "DXF")
CM = 72 / 2.54
TOLERANCIA_PAGINA_CM = 0.1


class ErroPlotagem(Exception):
    """Falha ao plotar a prancha com o motor do TQS."""


def _norm(texto: str) -> str:
    sem_acento = "".join(c for c in unicodedata.normalize("NFD", texto or "") if unicodedata.category(c) != "Mn")
    return " ".join(sem_acento.upper().split())


def localizar_motor() -> str:
    """Caminho do NCVRPLD.EXE (64 bits) da instalação do TQS."""
    pastas = []
    for hroot in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for fv in (winreg.KEY_READ | winreg.KEY_WOW64_64KEY, winreg.KEY_READ | winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(hroot, r"SOFTWARE\TQS", 0, fv) as chave:
                    pastas.append(winreg.QueryValueEx(chave, "Programas")[0])
            except OSError:
                pass
    pastas += [fr"{d}:\TQSW\EXEC" for d in "CDEF"]
    for pasta in pastas:
        for cand in (os.path.join(pasta, "X64", EXECUTAVEL_MOTOR), os.path.join(pasta, EXECUTAVEL_MOTOR)):
            if os.path.isfile(cand):
                return cand
    raise ErroPlotagem(f"{EXECUTAVEL_MOTOR} (motor de plotagem do TQS) não encontrado na instalação do TQS.")


def _dimensoes_folha(pl: PlantaCPL) -> Optional[tuple]:
    toks = pl.linhas[0].split()
    try:
        return float(toks[7]), float(toks[8])
    except (IndexError, ValueError):
        return None


def montar_pasta_plotagem(pl: PlantaCPL, regras: RegrasNomenclatura, caminho_edificio: str,
                          pasta_trabalho: str, variaveis: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Monta a cópia da prancha (carimbo preenchido + .CPL com caminhos absolutos) na pasta de trabalho."""
    from src.skills.case_15_revisao_plantas import carimbo as cb

    desenho = os.path.join(pasta_trabalho, "edif", "desenho")
    plantas = os.path.join(pasta_trabalho, "edif", "PLANTAS")
    os.makedirs(desenho, exist_ok=True)
    os.makedirs(plantas, exist_ok=True)
    for nome in ARQUIVOS_CONFIG_EDIFICIO:
        origem = os.path.join(caminho_edificio, nome)
        if os.path.isfile(origem):
            shutil.copy2(origem, os.path.join(pasta_trabalho, "edif", nome))

    copia = pl.copiar_para(os.path.join(plantas, pl.id + ".CPL"))
    carimbo = None
    faltando = []
    for d in pl.desenhos():
        alvo = d.caminho_absoluto(pl.pasta)
        if d.tipo == TIPO_CARIMBO:
            carimbo = cb.preencher_carimbo(pl, regras, caminho_edificio, os.path.join(plantas, os.path.basename(alvo)),
                                         sobrescrever=variaveis)
            alvo = carimbo["caminho"]
        elif not os.path.isfile(alvo):
            faltando.append(alvo)
        copia.linhas[d.indice_linha] = _para_arquivo(os.path.splitext(alvo)[0])
    if faltando:
        raise ErroPlotagem("Desenho(s) da prancha não encontrado(s): " + "; ".join(faltando))
    copia.salvar()
    return {"pasta_trabalho": pasta_trabalho, "pasta_desenho": desenho, "pasta_plantas": plantas,
            "cpl": copia.caminho, "carimbo": carimbo}


def executar_motor(cpl: str, pasta_desenho: str, timeout: int = TIMEOUT_PADRAO_S, formato: str = "PDF") -> str:
    """Roda o NCVRPLD.EXE sobre um .CPL no formato pedido (FORMATOS_MOTOR); devolve o EXTDWG.TMP ("OK" = sucesso)."""
    if formato not in FORMATOS_MOTOR:
        raise ErroPlotagem(f"Formato de plotagem desconhecido: {formato} (use {', '.join(FORMATOS_MOTOR)}).")
    nome = os.path.splitext(cpl)[0]
    sel = f"{1:>10}\n{1.0:>10.3f}\n{nome}\n*{nome}\n\n{0:>10}\n{1:>10}\n\n{1:>10}\n"
    with open(os.path.join(pasta_desenho, "SELDWG.TMP"), "w", encoding="cp1252") as f:
        f.write(sel)
    with open(os.path.join(pasta_desenho, "NCVRPLD.TMP"), "w", encoding="cp1252") as f:
        f.write(FORMATOS_MOTOR[formato])
    status_arq = os.path.join(pasta_desenho, "EXTDWG.TMP")
    if os.path.exists(status_arq):
        os.remove(status_arq)
    try:
        subprocess.run([localizar_motor()], cwd=pasta_desenho, capture_output=True, timeout=timeout,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise ErroPlotagem(f"O motor de plotagem não terminou em {timeout} s.")
    if not os.path.exists(status_arq):
        return ""
    with open(status_arq, encoding="cp1252", errors="replace") as f:
        return f.read().strip()


def _textos_pdf(caminho: str) -> List[Dict[str, Any]]:
    import fitz
    with fitz.open(caminho) as doc:
        pg = doc[0]
        spans = [{"texto": s["text"], "origem": s["origin"]}
                 for b in pg.get_text("dict")["blocks"] for l in b.get("lines", []) for s in l["spans"]]
        return [{"pagina_cm": (pg.rect.width / CM, pg.rect.height / CM)}] + spans


# Fora do Editor de Plantas o NCVRPLD.EXE ignora o prefixo de revisão do NMCARQ.DAT do edifício
# e grava sempre <ID>-Rnn (validado no 055 CA, que usa "_R": o editor grava _R00, o motor -R00).
PREFIXO_REVISAO_MOTOR = "-R"


def nome_saida_motor(id_prancha: str, numero: int, regras: RegrasNomenclatura) -> str:
    return f"{id_prancha}{PREFIXO_REVISAO_MOTOR}{numero:0{regras.digitos_revisao}d}"


def verificar_pdf(pdf: str, pl: PlantaCPL, regras: RegrasNomenclatura, numero: int) -> List[Dict[str, Any]]:
    """Checagens do PDF plotado: carimbo de plotagem, tamanho da folha, variáveis e tabela de revisões."""
    try:
        dados = _textos_pdf(pdf)
    except ImportError:
        # Sem PyMuPDF não há como conferir o PDF: falha a checagem (gravar exige forcar=True)
        return [{"item": "Leitura do PDF", "ok": False,
                 "detalhe": "PyMuPDF não instalado (pip install PyMuPDF); conteúdo do PDF não conferido"}]
    pagina, spans = dados[0]["pagina_cm"], dados[1:]
    textos = [s["texto"] for s in spans]
    normal = {_norm(t) for t in textos}
    checagens = []

    def checar(item: str, ok: bool, detalhe: str):
        checagens.append({"item": item, "ok": bool(ok), "detalhe": detalhe})

    nome = regras.nome_arquivo_revisao(pl.id, numero)
    nome_motor = nome_saida_motor(pl.id, numero, regras)
    carimbo_plot = next((t for t in textos if ".PLT" in t.upper()), "")
    if f"{nome}.PLT".upper() in carimbo_plot.upper():
        checar("Carimbo de plotagem", True, carimbo_plot)
    elif nome_motor != nome and f"{nome_motor}.PLT".upper() in carimbo_plot.upper():
        checar("Carimbo de plotagem", True, f"{carimbo_plot} (fora do Editor de Plantas o motor usa o prefixo "
               f"'{PREFIXO_REVISAO_MOTOR}' em vez de '{regras.prefixo_revisao}')")
    else:
        checar("Carimbo de plotagem", False, carimbo_plot or "(não encontrado)")
    folha = _dimensoes_folha(pl)
    if folha:
        ok = all(abs(a - b) <= TOLERANCIA_PAGINA_CM for a, b in zip(pagina, folha))
        checar("Tamanho da página", ok, f"{pagina[0]:.2f} x {pagina[1]:.2f} cm / folha {folha[0]:.2f} x {folha[1]:.2f} cm")
    variaveis = sorted({t.strip() for t in textos if re.match(r"\s*%[A-Z_]", t)})
    checar("Variáveis da moldura substituídas", not variaveis, ", ".join(variaveis[:8]) or "nenhuma %VARIÁVEL no PDF")
    faltam = [r for r in pl.revisoes if _norm(r.descricao) not in normal or r.data not in textos]
    checar("Tabela de revisões", not faltam,
           f"{len(pl.revisoes)} linha(s) no PDF" if not faltam else
           "faltam: " + ", ".join(regras.rotulo_revisao(r.numero) for r in faltam))
    return checagens


def verificar_janelas(pl: PlantaCPL) -> Dict[str, Any]:
    """
    Cada desenho da prancha cai dentro da folha: o título do desenho (nível 222), levado para a
    folha pela janela do .CPL, precisa estar dentro do formato. Pega o caso em que o desenho mudou
    de origem depois de entrar na prancha e a plotagem sai só com moldura e carimbo.
    """
    from src.skills.case_15_revisao_plantas import carimbo as cb
    folha = _dimensoes_folha(pl)
    if not folha:
        return {"item": "Desenhos dentro da folha", "ok": True, "detalhe": "formato da folha não identificado"}
    fora, conferidos = [], 0
    for d in pl.desenhos_conteudo():
        caminho = d.caminho_absoluto(pl.pasta)
        if not os.path.isfile(caminho):
            continue
        titulos = [t for t in cb._ler_textos(caminho) if t[5] == cb.NIVEL_TITULO_DESENHO and t[7].strip()]
        if not titulos:
            continue
        conferidos += 1
        x, y = d.para_folha(titulos[0][1], titulos[0][2])
        if not (0 <= x <= folha[0] and 0 <= y <= folha[1]):
            fora.append(f"{os.path.basename(caminho)} (título em {x:.0f}, {y:.0f} cm)")
    return {"item": "Desenhos dentro da folha", "ok": not fora,
            "detalhe": ("fora da janela do .CPL: " + "; ".join(fora)) if fora else
                       f"{conferidos} desenho(s) com título dentro da folha"}


def verificar_dxf(dxf: str) -> Dict[str, Any]:
    """Checagem leve do DXF plotado: arquivo DXF completo (HEADER ... ENTITIES ... EOF)."""
    with open(dxf, "rb") as f:
        inicio = f.read(4096)
        f.seek(max(0, os.path.getsize(dxf) - 64))
        fim = f.read()
    ok = b"HEADER" in inicio and b"EOF" in fim
    return {"item": "DXF da plotagem", "ok": ok,
            "detalhe": f"{os.path.getsize(dxf) / 1e6:.1f} MB" if ok else "DXF incompleto"}


def plotar_prancha(pl: PlantaCPL, regras: RegrasNomenclatura, caminho_edificio: str,
                   pasta_trabalho: Optional[str] = None, timeout: int = TIMEOUT_PADRAO_S,
                   formatos=FORMATOS_PADRAO, variaveis: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Plota a revisão atual da prancha (PDF e DXF por padrão) numa pasta temporária (nada é gravado no edifício)."""
    numero = pl.revisao_atual
    if numero is None:
        raise ErroPlotagem(f"{pl.id} não tem revisões registradas; emita a R00 antes de plotar.")
    formatos = [f.upper().lstrip(".") for f in formatos]
    if "PDF" not in formatos:
        formatos.insert(0, "PDF")
    trabalho = pasta_trabalho or tempfile.mkdtemp(prefix="AUTQS_plot_")
    montagem = montar_pasta_plotagem(pl, regras, caminho_edificio, trabalho, variaveis)
    nome = regras.nome_arquivo_revisao(pl.id, numero)
    arquivos: Dict[str, str] = {}
    for formato in formatos:
        status = executar_motor(montagem["cpl"], montagem["pasta_desenho"], timeout, formato)
        extensoes = (".PLT", ".PLW") if formato == "PLW" else ("." + formato,)
        for ext in extensoes:
            saida = os.path.join(montagem["pasta_plantas"], nome + ext)
            do_motor = os.path.join(montagem["pasta_plantas"], nome_saida_motor(pl.id, numero, regras) + ext)
            if status.upper() == "OK" and not os.path.isfile(saida) and os.path.isfile(do_motor):
                os.replace(do_motor, saida)   # prefixo do edifício (ex.: _R00) no lugar do -R00 do motor
            if status.upper() != "OK" or not os.path.isfile(saida):
                gerados = [f for f in os.listdir(montagem["pasta_plantas"]) if f.upper().endswith(ext)]
                raise ErroPlotagem(f"O motor de plotagem do TQS não gerou {nome}{ext} (status: {status or 'vazio'}; "
                                   f"gerados: {', '.join(gerados) or 'nenhum'}). Pasta de trabalho: {trabalho}")
            arquivos[ext] = saida
    pdf = arquivos[".PDF"]
    checagens = verificar_pdf(pdf, pl, regras, numero)
    checagens.append(verificar_janelas(pl))
    if ".DXF" in arquivos:
        checagens.append(verificar_dxf(arquivos[".DXF"]))
    return {"pdf": pdf, "arquivos": arquivos, "nome_saida": nome, "numero": numero, "checagens": checagens,
            **montagem}
