---
name: analise-vigas
description: >-
  Audita e dimensiona vigas de concreto armado conforme a NBR 6118:2023 no software TQS V25.
  Analisa momentos fletores (Mk), força cortante (Vk), verifica esmagamento da biela comprimida de concreto
  (VSd ≤ VRd2), calcula armadura transversal mínima/necessária (Asw/s) e flechas em ELS. Verifica a seção pelos esforços, classifica sub/hiperdimensionamento, sugere nova seção e analisa a flecha.
  Use quando o usuário pedir para analisar vigas, dimensionar vigas, verificar bielas de concreto, auditar cortante ou checar flechas.
---

# Auditoria e Análise de Vigas no TQS V25

Esta habilidade audita os esforços solicitantes e as condições de resistência e serviço das vigas de concreto armado.

---

## 🎯 Quando Utilizar Esta Skill

1. **Verificação de Ruptura de Biela Comprimida ($V_{Sd} \le V_{Rd2}$)**: Identificar vigas sob risco de esmagamento do concreto junto aos apoios.
2. **Dimensionamento ao Cortante ($A_{sw}/s$)**: Avaliar a taxa de estribos necessária para equilibrar a força cortante máxima.
3. **Flechas e Deformações (ELS)**: Alertar quando o vão-altura ($L/d$) for excessivo e gerar risco de fissuração em alvenarias apoiadas.

4. **Seção x esforços**: Md = 1,4·Mk contra Md,lim (x/d = 0,45) em cada apoio e meio de vão; x/d calculado (confere com o do TQS), armadura dupla e taxa de armadura (≤ 4% Ac).
5. **Classificação**: `SUBDIMENSIONADA` (biela, flecha, armadura dupla ou taxa > 4%), `NO_LIMITE` (utilização ≥ 85%), `ADEQUADA`, `HIPERDIMENSIONADA` (Md/Md,lim ≤ 0,50, Vsd/VRd2 ≤ 0,50, f/f_adm ≤ 0,70 e existe seção menor que passa).
6. **Nova seção**: para subdimensionadas, menor altura (largura mantida) e menor largura (altura mantida) que resolvem; para hiperdimensionadas, menor altura (≥ 30 cm) com folga. Critérios da seção nova: x/d ≤ 0,35, Vsd/VRd2 ≤ 0,80, f/f_adm ≤ 0,85, taxa ≤ 4%.
7. **Flecha**: f, f_adm, relação f/f_adm, L/f e L/h do vão mais crítico, mais contra-flecha ou aumento de altura.

> As seções sugeridas são **estimativas** (esforços mantidos, flecha ∝ 1/(bw·h³), VRd2 ∝ bw·d). Confirmar reprocessando no TQS, só com OK do usuário. Altura pode ser condicionada pela arquitetura (vigas invertidas, platibandas). Seção T usa o x/d do TQS e não gera redução automática.

---

## 🚀 Como Invocar via Python ou Chat

```python
from src.skills.case_06_analise_vigas.skill import AnaliseVigasSkill

skill = AnaliseVigasSkill()
resultado = skill.executar(
    edificio_nome="054",
    pavimento="terreo",
    viga="V1",
    formato="resumo"
)
```
