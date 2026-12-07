# AUTQS

Automação de projeto estrutural para o **TQS V25**, com 15 *skills* de engenharia acessíveis por **chat em linguagem natural** ou por **linha de comando**. O AUTQS lê os dados do edifício pela `TQSPythonInterface` (64-bit), faz os cálculos localmente e emite pranchas em **DWG nativo** no padrão do TQS.

> A IA generativa (Google Gemini) só interpreta o pedido e responde dúvidas conceituais. Todos os números (baricentros, reações, taxas, índices) vêm de leitura e cálculo diretos dos arquivos do TQS, sem passar pelo modelo de linguagem.

## Sumário

1. [O que o AUTQS faz](#o-que-o-autqs-faz)
2. [Requisitos](#requisitos)
3. [Instalação](#instalação)
4. [Como usar](#como-usar)
5. [Como o edifício é encontrado](#como-o-edifício-é-encontrado)
6. [Segurança: aprovação e backups](#segurança-aprovação-e-backups)
7. [Planta de cargas (PORLID)](#planta-de-cargas-porlid)
8. [Arquitetura do projeto](#arquitetura-do-projeto)
9. [Testes](#testes)
10. [Licença](#licença)

---

## O que o AUTQS faz

| Case | Skill | Entrega | Opção da CLI |
| :--- | :--- | :--- | :--- |
| 01 | Planta de cargas | Baricentros, reações do pórtico e tabela PORLID em DWG | `--edificio` |
| 02 | Processamento | Dispara e acompanha o processamento no TQS; detecta tarefas batch que falharam | `--processar` |
| 03 | Formas de alvenaria | Planta da 1ª fiada a partir do Alvest, com corte explodido e coluna técnica na moldura | `--formas-alvenaria` |
| 04 | Otimização de pilares | Diagnóstico, análise de seção e propostas de nova seção com economia | `--analisar-pilares`, `--otimizar-pilares` |
| 05 | Consistência da planta | Apoios nulos, nós fora do pilar, vigas sem apoio | `--consistencia` |
| 06 | Análise de vigas | Seção e esforços, super/subdimensionamento, seção sugerida e flecha | `--analisar-vigas` |
| 07 | Comparação de formas | Diferenças entre duas plantas, com sobreposição colorida em DWG | `--comparar-formas` |
| 08 | Estabilidade global | GamaZ, FAVt, Alfa e deslocamentos de vento (NBR 6118) | `--estabilidade` |
| 09 | Auditoria de lajes | Lajes, grelhas, balanços e risco de flecha excessiva | `--auditar-lajes` |
| 10 | Quantitativos | Concreto, formas, aço, índices de consumo e pegada de carbono | `--quantitativos` |
| 11 | Memorial de cálculo | Memorial descritivo e justificativo em Markdown e HTML | `--memorial` |
| 12 | Limpeza de arquitetura | Higieniza DWG/DXF para uso como referência `Geo_*.DWG` | `--limpar-arq` |
| 13 | Geometria CA | Prancha `GEO_<PAVIMENTO>.DWG` com rótulos de pilar sem colisão, marcação de contrapiso e várias plantas por prancha | `--geometria-ca` |
| 14 | Corte esquemático | Corte com resistências dos materiais, sempre explodido | chat |
| 15 | Revisão de plantas | Lista pranchas, emite revisões e fases no `.CPL`, preenche carimbo e plota PDF/DXF | `--revisoes`, `--emitir-revisao`, `--conferir-revisao`, `--plotar-revisao`, `--preencher-carimbo` |

---

## Requisitos

- Windows 10 ou 11 (64-bit).
- TQS V23, V24 ou V25 instalado (o caminho é detectado pelo Registro ou por varredura de discos).
- Python 3.10+ **64-bit**, necessário para as DLLs x64 do TQS.
- Dependências em `requirements.txt`: `requests`, `python-dotenv`, `ezdxf`, `streamlit`, `pandas`, `plotly`, `PyMuPDF`.
- Chave gratuita da API Gemini (somente para o chat). A CLI de comandos diretos funciona sem ela.

## Instalação

```powershell
git clone <URL_DO_REPOSITORIO>
cd AUTQS
py -3-64 -m pip install -r requirements.txt
copy .env.example .env
```

Edite o `.env` e informe a chave obtida no [Google AI Studio](https://aistudio.google.com/):

```env
GEMINI_API_KEY=sua_chave_aqui
```

A biblioteca `TQSPythonInterface` está em `src/reference/` e é carregada automaticamente, mesmo que o TQS não a tenha registrado no Python. O `.env` não é versionado.

## Como usar

Os atalhos `autqs.bat` e `autqs-chat.bat` localizam o Python 64-bit e configuram o `PYTHONPATH` sozinhos.

### Chat web (Streamlit)

```powershell
.\autqs-chat.bat
```

Abre `http://localhost:8501` com chat, seletor de obras (lista os edifícios de `C:\TQS` e `D:\TQS` com o estado de cálculo), mapa 2D dos pilares, tabela ordenável e download do DWG ou abertura direta no editor gráfico do TQS.

### Chat no terminal

```powershell
.\autqs.bat --chat
```

Exemplos de pedido: *"gere a planta de cargas do edifício 054"*, *"quais os 5 pilares com maior carga axial?"*, *"analise as vigas do pavimento 2"*.

### Comandos diretos

```powershell
.\autqs.bat --listar                                   # edifícios encontrados
.\autqs.bat --edificio 054                             # planta de cargas
.\autqs.bat --edificio 054 --processar                 # processa (portico_cargas; ou "global")
.\autqs.bat --edificio 054 --formas-alvenaria
.\autqs.bat --edificio 055 --geometria-ca
.\autqs.bat --edificio 054 --analisar-pilares
.\autqs.bat --edificio 054 --analisar-vigas --viga V21
.\autqs.bat --edificio 054 --estabilidade
.\autqs.bat --edificio 054 --quantitativos
.\autqs.bat --edificio 054 --memorial
.\autqs.bat --edificio 055 --revisoes                  # pranchas e status das revisões
.\autqs.bat --edificio 055 --emitir-revisao --prancha 0601 --simular
.\autqs.bat --tools                                    # ferramentas expostas ao agente
.\autqs.bat --help                                     # todas as opções
```

## Como o edifício é encontrado

`--edificio` aceita um **código** (`054`), um **nome ou trecho** (`"Visconde"`) ou um **caminho absoluto** (`C:\TQS\Meu_Edificio`, inclusive em rede). A busca percorre `C:\TQS` e `D:\TQS`.

Para as skills que leem resultados do pórtico espacial, o edifício precisa ter sido calculado ao menos uma vez no TQS (pasta `ESPACIAL` com `CARDWG2.LST`, `PORLIS2.LST` e `PORLID.DWG`). Sem isso, o AUTQS explica o que falta, e o Case 02 pode disparar o processamento.

## Segurança: aprovação e backups

- Nada é criado, editado ou processado no TQS sem aprovação explícita. Alterações no modelo e disparos de processamento pedem confirmação; `--sim` aprova automaticamente, então use com cuidado.
- Antes de sobrescrever um arquivo do TQS, o AUTQS grava uma cópia na subpasta `backup_claude`, ao lado do original (`src/core/backup.py`).
- A emissão de revisões mostra uma prévia antes de gravar no `.CPL`. Com `--simular`, tudo é gerado em pasta temporária, sem tocar no TQS.

## Planta de cargas (PORLID)

A tabela de cargas reproduz o relatório oficial do TQS (`PORLID.DWG` / `GEO_CARGAS.DWG`), gerado pela tarefa batch `TaskLoadsReport`. O `TQSPorlidReader` lê todos os casos críticos ativos em `ESPACIAL/PORLID.TXT`, com *fallback* para o parsing vetorial do `PORLID.DWG`. O número de casos varia por obra: 1 em alguns edifícios, 6 em outros (`FZ MAX`, `MX MAX`, `MY MAX`, `FZ MIN`, `MX MIN`, `MY MIN`).

Cada caso tem 7 colunas: elemento, `Fz`, `Fx`, `Fy` (tf), `Mx`, `My`, `Mz` (tfm). Os baricentros dos pilares são calculados pela fórmula de Gauss (*shoelace*) sobre o polígono da seção, valendo para retangulares, em L, em T ou qualquer formato. O construtor `TQSDwgPlantaDeCargasBuilder` desenha todos os casos lado a lado, com cada pilar na mesma linha, ou em duas colunas compactas quando há um só caso. A folha é o menor formato do catálogo de molduras do TQS que comporta o desenho, com o selo reservado, e a seção de notas descreve cada caso.

## Arquitetura do projeto

```
AUTQS/
├── autqs.bat, autqs-chat.bat     # atalhos da CLI e do chat web
├── .env.example                  # modelo de configuração
├── COTREL.DAT, EAGCRIT.DAT       # cotas relativas e critérios do editor gráfico
├── src/
│   ├── agent/                    # chat, cliente Gemini, orquestrador, roteador de intenções, tools
│   ├── core/                     # modelos de domínio e backup
│   ├── drawing/                  # construtores de DWG: cargas, alvenaria, geometria CA, moldura
│   ├── reference/                # módulos oficiais da TQSPythonInterface
│   ├── skills/                   # case_01 ... case_15 e base_skill.py
│   ├── tqs_adapter/              # leitura de edifícios e PORLID, processamento, edição do modelo
│   └── ui/                       # chat_app (Streamlit) e cli
├── tests/                        # testes pytest por skill
└── scratch/                      # rascunhos avulsos, fora da aplicação
```

O `roteador.py` concentra o mapeamento de pedidos em linguagem natural para skills, compartilhado pelo chat e pelo orquestrador. Cada skill implementa `BaseSkill` e é registrada como *tool* de function calling.

## Testes

```powershell
py -3-64 -m pytest
```

> Alguns testes, como `tests/test_geometria_ca.py`, regravam arquivos GEO de edifícios reais do TQS. Leia-os antes de rodar em uma máquina com projetos em andamento.

## Licença

Copyright (c) 2026 Fernando Bernardo Zen Garcia Formoso. Distribuído sob a licença [MIT](LICENSE).
