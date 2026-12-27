# Ferramenta integrada

Um só comando dá acesso a todas as fases, e uma página HTML junta os resultados.

```
python -m domo report examples/valid/03_full.domo --cenario examples/cenarios/dia_03_full.txt
```

## 1. Comandos

| Comando | O que faz | Módulo |
|---|---|---|
| `check` | verifica léxico, sintaxe e semântica | `analisador.py` |
| `ast` | mostra o AST com tipos e nomes resolvidos | `builder.py` |
| `format` | volta a escrever o programa com a formatação normal | `pretty.py` |
| `cfg` | grafo de fluxo de controlo de regras e cenas | `cfg.py` |
| `graph` | grafo de interação entre regras | `interaction.py` |
| `analyze` | avisos sobre a configuração | `analyses.py` |
| `transform` | programa simplificado | `transform.py` |
| `simulate` | simula a casa com um cenário | `interp.py` |
| `report` | página HTML com tudo | `report.py` |

`python -m domo <comando> --help` mostra as opções. O código de saída permite usar a ferramenta em scripts: 0 se o programa está bem, 1 para erros léxicos ou de ficheiro, 2 para erros de sintaxe e 3 para erros semânticos. Os avisos não mudam o código, porque o programa pode correr.

## 2. Arquitetura

```mermaid
flowchart TD
  src["casa.domo"] --> parser["parser.py<br/>árvore do Lark"]
  parser --> sem["semantic.py<br/>tipos, nomes, erros"]
  sem --> ast["builder.py<br/>AST elaborado"]
  ast --> cfg["cfg.py + dataflow.py<br/>CFG e fluxo de dados"]
  cfg --> ig["interaction.py<br/>grafo de interação"]
  cfg --> const["constants.py<br/>propagação de constantes"]
  ig --> an["analyses.py<br/>avisos"]
  const --> an
  const --> tr["transform.py<br/>simplificador"]
  tr -->|"pretty.py"| src2["casa simplificada.domo"]
  src2 -.->|"volta a ser analisada"| parser
  ast --> interp["interp.py<br/>simulador"]
  cen["cenário"] --> interp
  an --> rep["report.py<br/>página HTML"]
  ig --> rep
  tr --> rep
  interp --> rep
```

Três ideias organizam a ferramenta:

- **Uma só verdade sobre a linguagem.** Os tipos e os nomes são resolvidos uma vez, em `semantic.py`, e copiados para o AST. O que cada dispositivo aceita e o que cada comando muda está em `DEVICE_CATALOG`. A semântica, as análises, o simplificador e o simulador leem todos o mesmo catálogo, por isso acrescentar um dispositivo é mexer num só sítio.
- **Cada fase é uma biblioteca e um comando.** `analyze(program)` e `simplify(program)` são funções. O comando único só escolhe o módulo, e a página HTML chama as mesmas funções.
- **O simplificador devolve Domo.** O resultado volta a entrar no início da cadeia, o que permite analisá-lo e simulá-lo como outro programa qualquer.

## 3. Página HTML

É um só ficheiro, sem recursos externos: abre sem rede e pode ser enviado a alguém que não tem a ferramenta. Mostra:

- os avisos, com ligação à linha, e o código com cada aviso junto da linha;
- o grafo de interação, com as regras com avisos a laranja;
- o CFG de cada regra e cena, com as cadeias definição-uso a tracejado e o que nunca corre a cinzento;
- o programa antes e depois de simplificar;
- com `--cenario`, a simulação do dia e a confirmação de que o original e o simplificado fazem o mesmo.

Se o programa tiver erros, mostra os erros junto das linhas. Sem o Graphviz, os grafos aparecem em texto.

## 4. Porque estas formas de interação

Uma linha de comandos serve para usar passo a passo, em scripts e nos testes. A página serve quem configura a casa: os problemas do Domo estão nas relações entre regras, que se percebem melhor num grafo do que numa lista. Uma extensão para o VS Code ficou de fora por falta de tempo. As análises já dão a linha e a coluna de cada aviso, que é o que ela precisaria.

## 5. Verificação

Em [testes/test_ferramenta.py](../testes/test_ferramenta.py) (`python -m testes ferramenta`, 30 testes): todos os comandos correm sobre `03_full.domo`, os códigos de saída estão certos, a página é HTML bem formado, não usa recursos externos, escapa o texto do programa e funciona sem o Graphviz.

## 6. Limitações

- Os grafos de casas grandes ficam densos, porque o grafo de interação mostra o programa todo.
- A página é um retrato: para ver uma alteração é preciso gerá-la outra vez.
- As mensagens de ajuda sobre opções vêm em inglês, da biblioteca do Python.
