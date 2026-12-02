import os
import unittest
from src.skills.case_06_analise_vigas.skill import AnaliseVigasSkill
from src.skills.case_06_analise_vigas.beam_analyzer import (
    TQSBeamAnalyzer,
    VigaVao,
    VigaDiagnostico,
    AuditoriaVigasResultado,
)
from src.agent.tools import ToolsRegistry
from src.skills.case_06_analise_vigas import secao


class TestAnaliseVigas(unittest.TestCase):
    def setUp(self):
        self.skill = AnaliseVigasSkill()

    def test_skill_metadata(self):
        self.assertEqual(self.skill.nome, "analisar_vigas_pavimento")
        self.assertIn("vigas", self.skill.descricao.lower())
        self.assertIn("biela", self.skill.descricao.lower())
        self.assertIn("vrd2", self.skill.descricao.lower())

    def test_registry_contains_skill(self):
        reg = ToolsRegistry()
        self.assertIn("analisar_vigas_pavimento", reg._skills)
        tools = reg.listar_ferramentas_para_llm()
        tool_names = [t["function"]["name"] for t in tools]
        self.assertIn("analisar_vigas_pavimento", tool_names)

    def test_consolidacao_viga_critica_esmagamento(self):
        analyzer = TQSBeamAnalyzer("054")
        # Simula viga com biela excedida (V21)
        v_estrib = {
            "num": 21,
            "nome": "V21",
            "vaos": [
                {
                    "vao_id": "1",
                    "comp_m": 2.23,
                    "bw_cm": 19.0,
                    "h_cm": 50.0,
                    "vsd_max": 85.06,
                    "vrd2": 44.14,
                    "biela_ratio": 1.927,
                    "bitola_estribo": 50.0,
                    "espacamento_estribo": 14.0,
                    "ramos_estribo": 2,
                    "eh_biela_excedida": True,
                    "eh_bitola_invalida": True,
                    "eh_vao_curto_espurio": False,
                }
            ]
        }
        v_relger = {
            "num": 21,
            "nome": "V21",
            "vaos": [{"vao_id": "1", "comp_m": 2.23, "bw_cm": 19.0, "h_cm": 50.0}],
            "m_neg_max": 0.8,
            "m_pos_max": 20.1,
            "as_max": 17.8,
            "detalhes_barras": "6 B 20.0mm",
        }

        diag = analyzer._consolidar_viga(21, v_estrib, v_relger, fck_kgf_cm2=300.0)
        self.assertEqual(diag.nome, "V21")
        self.assertEqual(diag.status, "CRITICO")
        self.assertAlmostEqual(diag.vsd_max_tf, 85.06, places=1)
        self.assertAlmostEqual(diag.vrd2_tf, 44.14, places=1)
        self.assertTrue(any("biela comprimida" in f.lower() for f in diag.falhas))
        self.assertTrue(any("50.0mm" in f.lower() for f in diag.falhas))
        self.assertIsNotNone(diag.sugestao_correcao)
        self.assertIn("Alargar", diag.sugestao_correcao)

    def test_consolidacao_viga_vao_curto(self):
        analyzer = TQSBeamAnalyzer("054")
        # Simula viga com vão de 10cm (V1)
        v_estrib = {
            "num": 1,
            "nome": "V1",
            "vaos": [
                {
                    "vao_id": "1",
                    "comp_m": 6.07,
                    "bw_cm": 19.0,
                    "h_cm": 50.0,
                    "vsd_max": 4.33,
                    "vrd2": 44.74,
                    "biela_ratio": 0.09,
                    "bitola_estribo": 5.0,
                    "espacamento_estribo": 17.0,
                    "ramos_estribo": 2,
                    "eh_biela_excedida": False,
                    "eh_bitola_invalida": False,
                    "eh_vao_curto_espurio": False,
                },
                {
                    "vao_id": "2",
                    "comp_m": 0.10,
                    "bw_cm": 19.0,
                    "h_cm": 50.0,
                    "vsd_max": 3.43,
                    "vrd2": 44.74,
                    "biela_ratio": 0.08,
                    "bitola_estribo": 50.0,
                    "espacamento_estribo": 1.0,
                    "ramos_estribo": 2,
                    "eh_biela_excedida": False,
                    "eh_bitola_invalida": True,
                    "eh_vao_curto_espurio": True,
                }
            ]
        }
        v_relger = {
            "num": 1,
            "nome": "V1",
            "vaos": [],
            "m_neg_max": 3.3,
            "m_pos_max": 3.4,
            "as_max": 2.4,
            "detalhes_barras": "2 B 12.5mm",
        }

        diag = analyzer._consolidar_viga(1, v_estrib, v_relger, fck_kgf_cm2=300.0)
        self.assertEqual(diag.nome, "V1")
        self.assertEqual(diag.num_vaos, 2)
        self.assertTrue(any("espurio" in f.lower() for f in diag.falhas))

    def test_execucao_real_054_piso2(self):
        caminho_054 = r"C:\TQS\Flexinc - [054] Visconde do Herval CA"
        if not os.path.exists(caminho_054):
            self.skipTest("Pasta do edifício 054 não acessível no ambiente.")

        res = self.skill.executar("054", pavimento="2", formato="resumo")
        self.assertTrue(res["sucesso"])
        self.assertEqual(res["status"], "critico")
        self.assertIn("PISO DO 2^PAVIMENTO", res["pavimentos_analisados"])

        metricas = res["metricas"]
        self.assertEqual(metricas["total_vigas"], 66)
        self.assertGreaterEqual(metricas["vigas_criticas"], 3)

        # Verifica vigas críticas identificadas (cisalhamento e ELS)
        dados = res["dados_completos"][0]["vigas"]
        mapa_v = {v["nome"]: v for v in dados}

        self.assertIn("V3", mapa_v)
        self.assertIn(mapa_v["V3"]["status"], ["ALERTA", "CRITICO"])
        self.assertGreater(mapa_v["V3"]["vsd_max_tf"], 300.0)

        self.assertIn("V2", mapa_v)
        self.assertEqual(mapa_v["V2"]["status"], "CRITICO")

        # Vigas com flecha excessiva em ELS
        self.assertIn("V56", mapa_v)
        self.assertEqual(mapa_v["V56"]["status"], "CRITICO")
        self.assertTrue(mapa_v["V56"]["tem_flecha_excessiva"])
        self.assertGreater(mapa_v["V56"]["flecha_max_cm"], 6.0)

        self.assertIn("V55", mapa_v)
        self.assertEqual(mapa_v["V55"]["status"], "CRITICO")
        self.assertTrue(mapa_v["V55"]["tem_flecha_excessiva"])

        # Viga com armadura pesada
        self.assertIn("V10", mapa_v)
        self.assertGreater(mapa_v["V10"]["m_neg_max_tfm"], 290.0)
        self.assertGreater(mapa_v["V10"]["as_max_cm2"], 100.0)

    def test_consolidacao_els_flecha_excessiva(self):
        analyzer = TQSBeamAnalyzer("054")
        v_estrib = {
            "num": 99,
            "nome": "V99",
            "vaos": [
                {
                    "vao_id": "1",
                    "comp_m": 8.0,
                    "bw_cm": 14.0,
                    "h_cm": 30.0,
                    "vsd_max": 5.0,
                    "vrd2": 25.0,
                    "biela_ratio": 0.20,
                    "bitola_estribo": 5.0,
                    "espacamento_estribo": 15.0,
                    "ramos_estribo": 2,
                    "eh_biela_excedida": False,
                    "eh_bitola_invalida": False,
                    "eh_vao_curto_espurio": False,
                }
            ],
        }
        v_relger = {
            "num": 99,
            "nome": "V99",
            "vaos": [
                {
                    "vao_id": "1",
                    "comp_m": 8.0,
                    "bw_cm": 14.0,
                    "h_cm": 30.0,
                    "flecha_cm": 6.7,
                    "flecha_adm_cm": 2.7,
                    "flecha_ratio": 2.48,
                    "relacao_l_f": 119.4,
                    "eh_flecha_excessiva": True,
                    "eh_flecha_alerta": False,
                    "contra_flecha_sugerida": 4.0,
                }
            ],
            "m_neg_max": 2.0,
            "m_pos_max": 5.0,
            "as_max": 3.0,
            "detalhes_barras": "2 B 10.0mm",
        }

        diag = analyzer._consolidar_viga(99, v_estrib, v_relger, fck_kgf_cm2=300.0)
        self.assertEqual(diag.nome, "V99")
        self.assertEqual(diag.status, "CRITICO")
        self.assertTrue(diag.tem_flecha_excessiva)
        self.assertEqual(diag.flecha_max_cm, 6.7)
        self.assertEqual(diag.flecha_adm_cm, 2.7)
        self.assertTrue(any("flecha excessiva" in f.lower() for f in diag.falhas))
        self.assertIsNotNone(diag.sugestao_correcao)
        self.assertIn("altura", diag.sugestao_correcao.lower())


BLOCO_VAO = """Vao= 1  /L=  4.17 /B= 0.19 /H=  0.50  /BCs= 0.00 /BCi= 0.00 /TpS=  1 /Esp.LS= 0.00
FLEXAO-| E S Q U E R D A                         | M E I O   D O    V A O                     | D I R E I T A
       | M.[-] =      3.6 tf* m                  | M.[+] Max=      1.7 tf* m - Abcis.= 211    | M.[-] =      2.2  tf* m
[tf,cm]| As =   2.61  -SRAS-   [  3 B 12.5mm]    | AsL=   0.00   ------     Flecha=  0.4      | As =   1.60  -SRAS- [  2 B 10.0mm]
       | AsL=   0.00  ------       x/d  =0.09    | As =   1.43   -SRAS-  [  2 B 10.0mm ]      | AsL=   0.00  ------     x/d  =0.05
       |                           x/dMx=0.45    | Arm.Lat.=[2 X -- B --- mm] - LN=  2.1      |                         x/dMx=0.45
       |                             CG=  3.6    |                         Fle.Adm.= 1.4      |                           CG=  3.5
[cm2  ]| Asmn,sup=   1.4                         | Asmn,inf =  1.4                            | Asmn,sup=   1.4

CISALHAMENTO-  Xi    Xf    Vsd   VRd2
"""


def _vao_relger(mk_neg, mk_pos, bw=19.0, h=50.0, comp=4.0, vsd=5.0, vrd2=44.0, flecha=0.5, adm=1.6):
    return {
        "vao_id": "1", "comp_m": comp, "bw_cm": bw, "h_cm": h,
        "flecha_cm": flecha, "flecha_adm_cm": adm,
        "flecha_ratio": flecha / adm, "relacao_l_f": comp * 100 / flecha,
        "eh_flecha_excessiva": flecha > adm,
        "flexao": [
            {"apoio": "esq", "sinal": "-", "mk_tfm": mk_neg, "as_cm2": 2.0, "tipo": "SRAS", "asl_cm2": 0.0,
             "xd": 0.0, "xd_max": 0.45, "cg_cm": 4.0, "asmin_cm2": 1.4},
            {"apoio": "vao", "sinal": "+", "mk_tfm": mk_pos, "as_cm2": 2.0, "tipo": "SRAS", "asl_cm2": 0.0,
             "xd": 0.0, "xd_max": 0.0, "cg_cm": 4.0, "asmin_cm2": 1.4},
        ],
    }


class TestSecaoVigas(unittest.TestCase):
    def setUp(self):
        self.analyzer = TQSBeamAnalyzer("054")

    def _viga(self, vao_relger, vsd=5.0, vrd2=44.0):
        v_estrib = {"num": 1, "nome": "V1", "vaos": [{
            "vao_id": "1", "comp_m": vao_relger["comp_m"], "bw_cm": vao_relger["bw_cm"], "h_cm": vao_relger["h_cm"],
            "vsd_max": vsd, "vrd2": vrd2, "biela_ratio": vsd / vrd2, "bitola_estribo": 5.0,
            "espacamento_estribo": 15.0, "ramos_estribo": 2, "eh_biela_excedida": False,
            "eh_bitola_invalida": False, "eh_vao_curto_espurio": False}]}
        v_relger = {"num": 1, "nome": "V1", "vaos": [vao_relger], "m_neg_max": 0, "m_pos_max": 0,
                    "as_max": 2.0, "detalhes_barras": ""}
        return self.analyzer._consolidar_viga(1, v_estrib, v_relger, 300.0)

    def test_parse_flexao_vao(self):
        sec = TQSBeamAnalyzer._parse_flexao_vao(BLOCO_VAO)
        self.assertEqual([s["apoio"] for s in sec], ["esq", "vao", "dir"])
        self.assertEqual(sec[0]["mk_tfm"], 3.6)
        self.assertEqual(sec[1]["mk_tfm"], 1.7)
        self.assertEqual(sec[2]["mk_tfm"], 2.2)
        self.assertEqual(sec[0]["as_cm2"], 2.61)
        self.assertEqual(sec[0]["tipo"], "SRAS")
        self.assertEqual(sec[0]["cg_cm"], 3.6)
        self.assertEqual(sec[0]["xd_max"], 0.45)
        self.assertEqual(sec[1]["as_cm2"], 1.43)
        self.assertEqual(sec[2]["asmin_cm2"], 1.4)

    def test_x_sobre_d_confere_com_tqs(self):
        # V1 do RELGER: Mk=3,6 tf.m, 19x50, CG=3,6 -> TQS informa x/d = 0,09
        xi = secao.x_sobre_d(1.4 * 3.6e5, 19.0, 50.0 - 3.6, 300.0 / 1.4)
        self.assertAlmostEqual(xi, 0.09, places=2)

    def test_secao_adequada(self):
        d = self._viga(_vao_relger(6.0, 8.0))
        self.assertEqual(d.classificacao_secao, "ADEQUADA")
        self.assertEqual(d.secoes_sugeridas, [])

    def test_secao_hiperdimensionada_sugere_reduzir_altura(self):
        d = self._viga(_vao_relger(1.0, 1.0, h=60.0, flecha=0.2, adm=1.6))
        self.assertEqual(d.classificacao_secao, "HIPERDIMENSIONADA")
        self.assertTrue(d.secoes_sugeridas)
        op = d.secoes_sugeridas[0]
        self.assertLess(op["h_cm"], 60.0)
        self.assertEqual(op["bw_cm"], 19.0)
        self.assertLessEqual(op["util_flecha"], secao.FLECHA_ALVO)
        self.assertLessEqual(op["xd_max"], secao.XD_ALVO)
        self.assertIn("economia", d.sugestao_correcao.lower())

    def test_secao_subdimensionada_flexao_sugere_nova_secao(self):
        d = self._viga(_vao_relger(2.0, 22.0, flecha=0.5))
        self.assertEqual(d.classificacao_secao, "SUBDIMENSIONADA")
        self.assertGreater(d.util_flexao, 1.0)
        self.assertEqual(d.status, "ALERTA")
        self.assertTrue(d.secoes_sugeridas)
        for op in d.secoes_sugeridas:
            self.assertLessEqual(op["xd_max"], secao.XD_ALVO)
        self.assertIn("nova secao", d.sugestao_correcao.lower())

    def test_subdimensionada_por_flecha(self):
        d = self._viga(_vao_relger(4.0, 5.0, comp=6.0, flecha=3.5, adm=2.4))
        self.assertEqual(d.classificacao_secao, "SUBDIMENSIONADA")
        self.assertTrue(d.tem_flecha_excessiva)
        self.assertTrue(d.secoes_sugeridas)
        self.assertLessEqual(d.secoes_sugeridas[0]["util_flecha"], secao.FLECHA_ALVO)
        self.assertIn("L/f", d.resumo_flecha)

    def test_sem_solucao_dentro_dos_limites(self):
        d = self._viga(_vao_relger(2.0, 120.0, comp=2.0), vsd=90.0, vrd2=44.0)
        self.assertEqual(d.classificacao_secao, "SUBDIMENSIONADA")
        self.assertEqual(d.secoes_sugeridas, [])
        self.assertIn("nenhuma secao", d.sugestao_correcao.lower())

    def test_resumo_lista_sub_e_hiper(self):
        sub = self._viga(_vao_relger(2.0, 22.0))
        hip = self._viga(_vao_relger(1.0, 1.0, h=60.0, flecha=0.2))
        hip.nome = "V2"
        res = AuditoriaVigasResultado("054", "TERREO", "x", vigas=[sub, hip])
        txt = res.para_resumo_executivo()
        self.assertIn("Analise de Secao: 1 subdimensionadas", txt)
        self.assertIn("HIPER [V2]", txt)
        self.assertIn("Nova secao", txt)
        self.assertIn("Flechas", txt)
        self.assertIn("Secao: SUBDIMENSIONADA", res.para_tabela_terminal())


if __name__ == "__main__":
    unittest.main()

