---
name: otimizacao-pilares
description: >-
  Audita os pilares já dimensionados pelo TQS V25 (SELEC/LISPIL/CARPIL/INICIA) conforme a NBR 6118:2023;
  não redimensiona: só diagnostica e sugere seções.
  Analisa esforços axiais máximos (Nk), momentos fletores (Mx, My), calcula esbeltez (λ),
  avalia armadura longitudinal necessária e taxa de aço (As/Ac), e recomenda ajustes de seção
  quando a taxa de armadura ultrapassa os limites econômicos ou normativos (hiper-armado: ρ ≥ 2,5%; esbelto: λ > 90; superdimensionado: ρ ≤ 0,7% e ν ≤ 0,28).
  Volume de concreto e peso de aço usam o pé-direito real de cada lance (PD do PILAR/INICIA.LST).
  Use quando o usuário pedir para analisar pilares, dimensionar pilares, otimizar seções de pilares ou verificar taxas de armadura.
---

# Auditoria e Otimização de Pilares no TQS V25

Esta habilidade audita a segurança e a economia dos pilares da estrutura contra critérios da NBR 6118.

---

## 🎯 Quando Utilizar Esta Skill

1. **Auditoria de Esbeltez e Taxa de Aço**: Identificar pilares hiper-solicitados ou com taxa de armadura ρ ≥ 2,5% (critério econômico do AUTQS; o limite da NBR é 4% fora da emenda).
2. **Recomendação de Redimensionamento**: Sugerir aumento de seção $(\Delta b, \Delta h)$ para baratear o consumo de aço.
3. **Restrição de Largura Fixa**: Avaliar expansões apenas no comprimento $h$ quando a arquitetura não permite aumentar a largura $b$.

4. **Seção x esforços**: FNd, Mxd e Myd (esforços de cálculo do LISPIL.LST, já com 2ª ordem e γn) contra a capacidade à flexo-compressão (modelo próprio, diagrama retangular, flexão oblíqua por interação linear Mxd/MRx + Myd/MRy ≤ 1). O modelo foi conferido com o As necessário do TQS: mediana de 1,00 em 80 lances, e é conservador na flexão oblíqua. Por isso a armadura necessária do TQS é a referência e a interação só classifica "no limite".
5. **Classificação** (`classificacao_secao`): `SUBDIMENSIONADA` (lance não dimensionado, taxa > 4%, ou λ > 200), `NO_LIMITE` (taxa ≥ 2,5%, interação ≥ 0,85 ou λ > 90), `ADEQUADA`, `HIPERDIMENSIONADA` (armadura mínima governa e a interação com As,min ≤ 0,5 e existe seção menor que passa).
6. **Nova seção**: subdimensionados e com armadura pesada recebem as menores seções com taxa ≤ 2,5% (mantendo b e subindo h, ou mantendo h e subindo b); hiperdimensionados, redução com b ≥ 19 cm, área ≥ 360 cm², nenhuma dimensão cai mais de 25%, λ ≤ 90 e economia ≥ 10% de concreto. `largura_fixa=True` mantém b.
7. **Esbeltez** (equivale à flecha das vigas): λ, λ1, razão λ/λ1 e a faixa (2ª ordem dispensável, simplificada, kappa ou método geral, fluência acima de 140, limite 200).

8. **Leitura dos esforços**: no LISPIL.LST os esforços (LBDALM, LAMBDA, FNd, Mxd, Myd) ficam na primeira linha do grupo de cada piso, que nem sempre é a linha `|L. n` da armação adotada. Pilar-parede e lance pelo método geral (`EFEITOS LOCAIS/LOCALIZADOS: ESF PÓRTICO ESPACIAL`) não têm esforços no LISPIL: eles vêm de `PILAR/NNNN/PARTEPL.LST`, tabela "esforços finais de cálculo para dimensionamento após a envoltória", e o caso governante é o que exige mais armadura (os pontos oblíquos da envoltória de momento mínimo, COMB 0, ficam de fora). Pilar tracionado (FNd < 0) sai como `NO_LIMITE`, porque o modelo só cobre compressão.

> Sugestões são **estimativas**: esforços mantidos (o pórtico redistribui quando a rigidez muda) e λ reescalado pelas dimensões. Confirmar reprocessando no TQS, só com OK do usuário. Lances sem esforços no LISPIL usam a classificação antiga por taxa e ν.

---

## 🚀 Como Invocar via Python ou Chat

```python
from src.skills.case_04_otimizacao_pilares.skill import OtimizacaoPilaresSkill

skill = OtimizacaoPilaresSkill()
resultado = skill.executar(
    edificio_nome="054",
    pilar="P4",
    formato="resumo"
)
```
