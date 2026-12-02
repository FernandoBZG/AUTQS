import unittest
import os

from src.skills.case_04_otimizacao_pilares.pilar_analyzer import TQSColumnAnalyzer, EdificioPilaresResumo
from src.skills.case_04_otimizacao_pilares.skill import OtimizacaoPilaresSkill
from src.agent.tools import ToolsRegistry

class TestPilarAnalyzer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.edificio = "054"
        cls.analyzer = TQSColumnAnalyzer(cls.edificio)

    def test_analise_completa_edificio_054(self):
        """Testa o processamento integral dos pilares do edificio 054."""
        resumo = self.analyzer.analisar()
        self.assertIsInstance(resumo, EdificioPilaresResumo)
        self.assertEqual(resumo.total_pilares, 66)
        self.assertEqual(resumo.total_lances, 66)
        self.assertGreaterEqual(resumo.total_nao_dimensionados, 1)

        # Verifica pilares criticos nao dimensionados
        pilares_nao_dim = {l.pilar for l in resumo.lances_nao_dimensionados}
        self.assertTrue("P25" in pilares_nao_dim or "P52" in pilares_nao_dim or "P66" in pilares_nao_dim)

        # Verifica identificacao de hiper-armados e superdimensionados
        self.assertGreaterEqual(resumo.total_hiper_armados, 5)
        self.assertGreaterEqual(resumo.total_superdimensionados, 5)
        self.assertGreater(resumo.economia_potencial_aco_kg, 100.0)
        self.assertGreater(resumo.economia_potencial_concreto_m3, 0.5)

    def test_filtro_pilar_individual(self):
        """Testa a analise filtrada para um unico pilar (P8)."""
        resumo = self.analyzer.analisar(pilar_filtro="P8")
        self.assertEqual(resumo.total_pilares, 1)
        self.assertEqual(resumo.total_lances, 1)
        self.assertEqual(resumo.total_calculados, 1)
        self.assertTrue(all(l.pilar == "P8" for l in resumo.todos_pilares["P8"].lances))

    def test_exportacao_dict_e_resumo_executivo(self):
        """Testa a geracao do dicionario serializavel e do texto executivo."""
        resumo = self.analyzer.analisar(pilar_filtro="P4")
        d = resumo.para_dict()
        self.assertIn("edificio_nome", d)
        self.assertIn("metricas", d)
        self.assertEqual(d["metricas"]["calculados"], 1)

        texto = resumo.para_resumo_executivo()
        self.assertIn("RELATORIO EXECUTIVO DE PILARES", texto)
        self.assertIn("P4", texto)

        terminal = resumo.para_tabela_terminal()
        self.assertIn("DIAGNOSTICO E OTIMIZACAO DE PILARES TQS", terminal)

    def test_skill_otimizacao_pilares(self):
        """Testa a execucao e validacao da OtimizacaoPilaresSkill."""
        skill = OtimizacaoPilaresSkill()
        self.assertEqual(skill.nome, "analisar_pilares_edificio")

        res = skill.executar(edificio_nome=self.edificio, formato="resumo")
        self.assertEqual(res["status"], "sucesso")
        self.assertTrue(skill.validar(res))
        self.assertIn("resumo_executivo", res)
        self.assertIn("metricas", res)

    def test_tools_registry_integration(self):
        """Testa a integracao da ferramenta no catálogo de Function Calling do Agente."""
        registry = ToolsRegistry()
        catalogo = registry.listar_ferramentas_para_llm()
        nomes = [f["function"]["name"] for f in catalogo]
        self.assertIn("analisar_pilares_edificio", nomes)

        res = registry.executar_ferramenta("analisar_pilares_edificio", {"edificio_nome": self.edificio})
        self.assertEqual(res["status"], "sucesso")
        self.assertEqual(res["metricas"]["total_pilares"], 66)

if __name__ == "__main__":
    unittest.main()


class TestAnaliseSecaoPilares(unittest.TestCase):
    """Esforcos x capacidade, classificacao de secao e nova secao (dados sinteticos e 054)."""

    @staticmethod
    def _lance(**kw):
        from src.skills.case_04_otimizacao_pilares.pilar_analyzer import LanceAnalise
        base = dict(pilar="P1", lance=1, pavimento="Teste", b_cm=19.0, h_cm=40.0, area_cm2=760.0,
                    status="CALCULADO", num_barras=6, bitola_mm=10.0, as_efet_cm2=4.7, taxa_armadura_pct=0.62,
                    estribo_bitola_mm=5.0, fck_mpa=30.0, cobrimento_cm=2.5, lambda_max=60.0, lambda_lim=35.0,
                    ni=0.1, as_nec_cm2=4.26, fnd_tf=7.0, mxd_tf_cm=21.7, myd_tf_cm=0.0, as_min_pct=0.56)
        base.update(kw)
        return LanceAnalise(**base)

    def test_capacidade_confere_com_tqs(self):
        from src.skills.case_04_otimizacao_pilares import capacidade as cap
        # P10 L3 do edificio 049: 14x50, N=20,1 tf, Mx=-227,2 e My=-30,8 tf.cm; o TQS pede As = 6,77 cm2
        a = cap.armadura_necessaria(20.1, 227.2, 30.8, 14.0, 50.0, 30.0, 500.0, 3.5, taxa_min_pct=0.56)
        self.assertIsNotNone(a)
        self.assertAlmostEqual(a, 6.77, delta=0.25 * 6.77)
        # com carga pequena a armadura minima governa
        a_min = cap.armadura_necessaria(7.0, 21.7, 0.0, 19.0, 40.0, 30.0, 500.0, 3.5, taxa_min_pct=0.56)
        self.assertAlmostEqual(a_min, 0.0056 * 760, places=2)

    def test_hiperdimensionado_sugere_reduzir(self):
        from src.skills.case_04_otimizacao_pilares import analise_secao
        l = self._lance()
        analise_secao.analisar_lance(l)
        self.assertEqual(l.classificacao_secao, "HIPERDIMENSIONADA")
        self.assertTrue(l.governa_minima)
        op = l.secoes_sugeridas[0]
        self.assertLess(op["b_cm"] * op["h_cm"], 760.0)
        self.assertGreaterEqual(op["h_cm"], 0.75 * 40.0)
        self.assertIn("lambda", l.resumo_esbeltez)

    def test_largura_fixa_mantem_b(self):
        from src.skills.case_04_otimizacao_pilares import analise_secao
        l = self._lance(b_cm=25.0, area_cm2=1000.0, as_efet_cm2=6.3, as_nec_cm2=5.6)
        analise_secao.analisar_lance(l, largura_fixa=True)
        for op in l.secoes_sugeridas:
            self.assertEqual(op["b_cm"], 25.0)

    def test_taxa_acima_de_4_pct_e_subdimensionado_e_sugere_secao(self):
        from src.skills.case_04_otimizacao_pilares import analise_secao
        l = self._lance(b_cm=19.0, h_cm=30.0, area_cm2=570.0, fnd_tf=90.0, mxd_tf_cm=300.0,
                        as_nec_cm2=30.0, as_efet_cm2=31.4, taxa_armadura_pct=5.5)
        analise_secao.analisar_lance(l)
        self.assertEqual(l.classificacao_secao, "SUBDIMENSIONADA")
        self.assertTrue(any("taxa" in m for m in l.motivos_secao))
        self.assertTrue(l.secoes_sugeridas)
        for op in l.secoes_sugeridas:
            self.assertLessEqual(op["taxa_pct"], analise_secao.TAXA_ALVO_SUB_PCT)

    def test_interacao_alta_vira_no_limite(self):
        from src.skills.case_04_otimizacao_pilares import analise_secao
        l = self._lance(b_cm=14.0, h_cm=50.0, area_cm2=700.0, fnd_tf=20.1, mxd_tf_cm=227.2, myd_tf_cm=30.8,
                        as_nec_cm2=6.77, as_efet_cm2=7.9, taxa_armadura_pct=1.13, lambda_max=70.0)
        analise_secao.analisar_lance(l)
        self.assertEqual(l.classificacao_secao, "NO_LIMITE")
        self.assertGreaterEqual(l.util_interacao, 0.85)

    def test_nao_dimensionado_e_subdimensionado(self):
        from src.skills.case_04_otimizacao_pilares import analise_secao
        l = self._lance(status="NAO_DIMENSIONADO", fnd_tf=None, as_nec_cm2=None,
                        b_sugerido_cm=19.0, h_sugerido_cm=55.0, motivo_critico="Nao convergiu")
        analise_secao.analisar_lance(l)
        self.assertEqual(l.classificacao_secao, "SUBDIMENSIONADA")
        self.assertEqual(l.secoes_sugeridas[0]["h_cm"], 55.0)

    def test_esbeltez_classifica_faixas(self):
        from src.skills.case_04_otimizacao_pilares import analise_secao
        self.assertIn("dispensavel", analise_secao.resumo_esbeltez(self._lance(lambda_max=30.0, lambda_lim=35.0)))
        self.assertIn("fluencia", analise_secao.resumo_esbeltez(self._lance(lambda_max=150.0)))
        self.assertIn("200", analise_secao.resumo_esbeltez(self._lance(lambda_max=210.0)))

    def test_resumo_inclui_analise_de_secao_no_054(self):
        resumo = TQSColumnAnalyzer("054").analisar()
        self.assertIn("Analise de Secao", resumo.para_resumo_executivo())
        self.assertIn("Analise de Secao", resumo.para_tabela_terminal())
        cont = resumo.contagem_secao()
        self.assertEqual(sum(cont.values()), resumo.total_lances)
        self.assertGreaterEqual(cont.get("SUBDIMENSIONADA", 0), resumo.total_nao_dimensionados)
        self.assertIn("analise_secao", resumo.para_dict())


class TestLeituraPilarParede(unittest.TestCase):
    """LISPIL com esforcos fora da linha |L. n e pilar-parede lido do PARTEPL.LST (formato do TQS V25)."""

    LISPIL = (
        " PILAR:P28\n"
        " num. 28\n"
        "| Terreo    .....|...|...|....|....|...|...|...|......|...|......|........|........|............|..............|...............|\n"
        "|                          10.0  5.0  32  15   1  25.13 0.6  25.32|   35.0    30.0  |   733.9           0.0            0.0     |\n"
        "|L.  2  30.0 150.0 0.6  22 12.5  5.0  22  10   1  27.00 0.6  25.32|                 |   CASO PORTICO =  56 (COMBINACAO=  16)   |\n"
        "|                          16.0  5.0  22  10   1  44.23 1.0  25.32|                 |  **VER NOTA (A)**                        |\n"
        "| 1o Subsolo.....|...|...|....|....|...|...|...|......|...|......|........|........|............|..............|...............|\n"
        "|L.  1  30.0 150.0 0.6  22 12.5  5.0  22  10   1  27.00 0.6  26.22|   35.0    30.0  |   759.9        1823.8            0.0     |\n"
        "| Terreo                                                                                                                       |\n"
        " PILAR:P27\n"
        " num. 27\n"
        "| Terreo    .....|...|...|....|....|...|...|...|......|...|......|........|........|............|..............|...............|\n"
        "|L.  2  20.0 125.0 1.8  22 16.0  5.0  22  11   0  44.23 1.8       |   35.0     0.0  |EFEITOS LOCALIZADOS: ESF PORTICO ESPACIAL |\n"
        "|                          20.0  5.0  16   8   0  50.27 2.0       |                 |                                          |\n"
        "| Terreo                                                                                                                       |\n"
    )
    PARTEPL = (
        "PILAR:P27                                                                    NUM: 27\n"
        "LANCE:  2\n"
        "CARREGAMENTOS DE ESFORCOS FINAIS DE CALCULO ANTES DA ENVOLTORIA\n"
        "CARR           1           2\n"
        "FdzT       999.0       999.0\n"
        "MdxT         0.0         0.0\n"
        "MdyT         0.0         0.0\n"
        "CARREGAMENTOS DE ESFORCOS FINAIS DE CALCULO PARA DIMENSIONAMENTO APOS A ENVOLTORIA\n"
        "CARR           1           2           3           4           5\n"
        "FdzT       543.4       543.4       543.4       469.2       522.7\n"
        "MdxT      1589.5         0.0      1124.0        42.0        62.0\n"
        "MdyT         0.0      2853.1      2017.4       344.1       478.2\n"
        "COMB       (  0 )      (  0 )      (  0 )      (  1 )      (  2 )\n"
        "VALORES CALCULOS DEFINIDOS ARQUIVO CRITERIOS\n"
    )

    def _analyzer(self):
        import tempfile
        from src.skills.case_04_otimizacao_pilares.pilar_analyzer import LanceAnalise
        tmp = tempfile.mkdtemp()
        with open(os.path.join(tmp, "LISPIL.LST"), "w", encoding="latin1") as f:
            f.write(self.LISPIL)
        os.makedirs(os.path.join(tmp, "0027"))
        with open(os.path.join(tmp, "0027", "PARTEPL.LST"), "w", encoding="latin1") as f:
            f.write(self.PARTEPL)
        a = TQSColumnAnalyzer.__new__(TQSColumnAnalyzer)
        a.pasta_pilar = tmp

        def lance(p, n, b, h, as_efet):
            return LanceAnalise(pilar=p, lance=n, pavimento="T", b_cm=b, h_cm=h, area_cm2=b * h,
                                status="CALCULADO", num_barras=22, bitola_mm=12.5, as_efet_cm2=as_efet,
                                taxa_armadura_pct=100 * as_efet / (b * h), fck_mpa=40.0, as_min_pct=0.56)
        mapa = {("P28", 2): lance("P28", 2, 30.0, 150.0, 27.0), ("P28", 1): lance("P28", 1, 30.0, 150.0, 27.0),
                ("P27", 2): lance("P27", 2, 20.0, 125.0, 44.23)}
        a._enriquecer_com_lispil(mapa)
        return mapa

    def test_esforcos_na_primeira_linha_do_grupo(self):
        mapa = self._analyzer()
        l2 = mapa[("P28", 2)]
        self.assertEqual((l2.fnd_tf, l2.mxd_tf_cm, l2.myd_tf_cm), (733.9, 0.0, 0.0))
        self.assertEqual(l2.lambda_lim, 35.0)
        self.assertEqual((l2.nb_h, l2.nb_b, l2.as_nec_cm2), (10, 1, 25.32))
        self.assertEqual(l2.fonte_esforcos, "LISPIL")
        # o lance com esforcos na propria linha |L. continua igual
        self.assertEqual(mapa[("P28", 1)].fnd_tf, 759.9)
        self.assertEqual(mapa[("P28", 1)].mxd_tf_cm, 1823.8)

    def test_pilar_parede_le_partepl_apos_envoltoria(self):
        l = self._analyzer()[("P27", 2)]
        self.assertIsNone(l.fnd_tf)
        self.assertEqual(l.fonte_esforcos, "PARTEPL")
        self.assertEqual(len(l.casos_esforcos), 5)
        self.assertEqual(l.casos_esforcos[0], (543.4, 1589.5, 0.0, 0))
        self.assertEqual(l.casos_esforcos[4], (522.7, 62.0, 478.2, 2))
        self.assertEqual((l.nb_h, l.nb_b), (11, 0))
        self.assertIsNone(l.as_nec_cm2)

    def test_caso_governante_ignora_ponto_obliquo_da_envoltoria_minima(self):
        from src.skills.case_04_otimizacao_pilares import analise_secao
        l = self._analyzer()[("P27", 2)]
        analise_secao.analisar_lance(l)
        self.assertIsNotNone(l.fnd_tf)
        self.assertNotEqual(l.mxd_tf_cm, 1124.0)      # ponto obliquo (COMB 0, Mx e My) fora
        self.assertIn(l.comb_governante, (0, 1, 2))
        self.assertNotEqual(l.classificacao_secao, "SEM_DADOS")
        self.assertIsNotNone(l.util_interacao)

    def test_pilar_tracionado_vira_no_limite(self):
        from src.skills.case_04_otimizacao_pilares import analise_secao
        l = TestAnaliseSecaoPilares._lance(fnd_tf=-43.4, mxd_tf_cm=0.0, as_nec_cm2=13.5)
        analise_secao.analisar_lance(l)
        self.assertEqual(l.classificacao_secao, "NO_LIMITE")
        self.assertIn("tracionado", l.motivos_secao[0])
        # tracionado com taxa > 4%: subdimensionado
        l = TestAnaliseSecaoPilares._lance(fnd_tf=-67.1, b_cm=19.0, h_cm=35.0, area_cm2=665.0,
                                           as_efet_cm2=29.45, taxa_armadura_pct=4.43)
        analise_secao.analisar_lance(l)
        self.assertEqual(l.classificacao_secao, "SUBDIMENSIONADA")
        self.assertIn("tracionado", " ".join(l.motivos_secao))
