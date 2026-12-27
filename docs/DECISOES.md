# Registo de decisões da Parte II

Uma entrada por decisão, com a razão e as consequências. Serve de base ao relatório, que só se escreve no fim.

Estados: **decidida**, **proposta** (falta o grupo confirmar), **provisória** (já em uso, falta confirmar), **substituída**.

## Resumo

| # | Decisão | Estado |
|---|---|---|
| D1 | Semântica em Python, sem LarkAG | decidida (nov 2026) |
| D2 | AST próprio, separado da árvore do Lark | decidida (nov 2026) |
| D3 | Um CFG por regra e por cena, `activate` como chamada | decidida (nov 2026) |
| D4 | Grafo de interação como representação do domínio | decidida (nov 2026) |
| D5 | Problemas da Parte II são avisos, não erros | decidida (nov 2026) |
| D6 | Relatório escrito no fim, a partir deste registo | decidida (27 dez 2026) |
| A1 | Âmbito das análises: 7 avisos | provisória, implementada |
| T1 | Transformação: simplificador Domo para Domo | decidida (27 dez 2026) |
| D7 | O nó `activate` resume a cena que chama | decidida (27 dez 2026) |
| D8 | Variáveis globais no grafo de interação | decidida (27 dez 2026) |
| D9 | Efeitos dos comandos com o valor, no catálogo | decidida (27 dez 2026) |
| F1 | Comando único e página HTML, sem extensão VS Code | provisória, implementada |
| S1 a S8 | Semântica de execução | decidida (27 dez 2026) |
| S9, S10 | Divisão inteira com negativos, avaliação de `and`/`or` | provisória, em uso |

## Decididas

**D1. Semântica em Python, sem LarkAG.** O LarkAG só funciona com Earley, não aceita `?`, `_` nem aliases, e para no primeiro erro sem dar a posição. Detalhes em [experimentos/larkag/README.md](../experimentos/larkag/README.md).

**D2. AST próprio.** As análises e a transformação precisam de uma estrutura estável, com tipos e símbolos resolvidos. O pretty-printer volta a gerar código Domo a partir do AST. Consequência: perdem-se os comentários.

**D3. Um CFG por regra e por cena.** As regras são independentes e cada uma tem o seu evento. `activate` é um nó de chamada. Detalhes em [REPRESENTACOES.md](REPRESENTACOES.md).

**D4. Grafo de interação de regras.** Numa linguagem de eventos, o que interessa passa-se entre regras, e o CFG só vê uma de cada vez.

**D5. Avisos, não erros.** O programa está bem formado e muitas deteções são aproximadas, por isso a decisão é do utilizador. Catálogo em [AVISOS.md](AVISOS.md).

**D6. Relatório no fim.** O grupo tem 2 elementos, confirmado com o docente (o enunciado fala em 3). Na Parte I, o docente disse que não era preciso um relatório técnico e que um `.md` simples servia, por isso não há um relatório anterior no repositório (27 dez 2026).

**D7. O nó `activate` resume a cena que chama.** (27 dez 2026) As cadeias definição-uso ignoravam o que a cena escrevia, e uma leitura depois de `activate` ficava ligada a um valor antigo. O nó de chamada passa a ter três conjuntos: o que a cena lê de fora, o que pode escrever e o que escreve em todos os caminhos. Só este último apaga definições anteriores. Alternativa rejeitada: copiar o CFG da cena para cada chamada, que faz crescer os grafos e não ganha precisão com uma linguagem sem parâmetros. Limitação: uma escrita dentro de `for` ou `repeat` conta sempre como possível, mesmo quando o ciclo corre de certeza.

**D8. Variáveis globais no grafo de interação.** (27 dez 2026) O grafo só guardava escritas em dispositivos, por isso `away = true` não aparecia e o aviso `deadRule` acusaria regras corretas. Passa a guardar também as variáveis da casa e das zonas. As locais ficam de fora, porque só existem durante uma execução.

**D9. Efeitos dos comandos com o valor.** (27 dez 2026) O catálogo dizia só que `turn_on` muda `power`. Passa a dizer com que valor fica: `True`, `False`, o contrário do atual (`toggle`) ou o argumento (`fade_to`). Sem isto não se distinguia `turn_on` de `turn_off` num conflito. O simulador vai usar a mesma informação.

## Propostas e provisórias

**A1. Âmbito das análises.** Implementados `ruleConflict`, `triggerCycle`, `deadRule`, `deadBranch`, `deadStore`, `stateOverride` e `unusedVariable`, que sai de graça de `deadStore`. O enunciado pede uma análise. Estas cobrem os dois tipos (dentro de uma regra e entre regras) e alimentam a transformação. As restantes ficam como trabalho futuro.

**T1. Simplificador Domo para Domo.** Usa os resultados das análises: dobra constantes, remove ramos mortos, escritas mortas e regras que nunca disparam. Só remove escritas em variáveis **locais**, porque uma escrita num dispositivo pode disparar um `on change`. A evidência de correção vem de comparar o original e o simplificado no simulador. Descrição e argumento de correção em [TRANSFORMACAO.md](TRANSFORMACAO.md).

**F1. Comando único e página HTML.** A linha de comandos serve para scripts e testes. A página mostra as relações entre regras, que é onde estão os problemas do Domo, e abre sem instalar nada. A extensão VS Code fica como trabalho futuro. Arquitetura em [FERRAMENTA.md](FERRAMENTA.md).

### Semântica de execução

A Parte I define que programas são válidos, mas o repositório não diz o que acontece quando correm. Sem isso não se pode afirmar que a transformação preserva o significado. **Por verificar:** se o texto entregue na Parte I, que não está no repositório, define `priority` da mesma forma que S1.

S1 a S8 estão **decididas** (27 dez 2026). S9 e S10 surgiram ao fazer o simulador e são provisórias.

| # | Pergunta | Resposta | Razão |
|---|---|---|---|
| S1 | Duas regras com o mesmo evento: qual ganha? | Correm ambas, da prioridade mais baixa para a mais alta (sem `priority` vale 0). A última escrita fica. | `night_dim priority 1` ganha a `welcome`, como o `03_full` pretende. Com prioridades iguais a ordem não é garantida, e é isso que `ruleConflict` avisa. |
| S2 | Escrever o valor que já lá estava dispara `change`? | Não, só se o valor mudar. | É o sentido de "change". Ciclos que escrevem sempre o mesmo valor estabilizam. |
| S3 | O `wait` para a casa toda? | Não, só a execução que o chamou. Se o evento se repetir, começa outra execução. | `bedtime` espera 3 minutos e a casa tem de continuar a reagir. |
| S4 | `fade_to` ou `brightness = x` ligam uma luz apagada? | Não, mudam só `brightness`. | É o que o catálogo da Parte I já diz (`effects`). |
| S5 | `repeat` com número negativo? | Zero repetições. | Hoje `repeat -2 times` passa sem erro. Mantém a garantia de que tudo termina. |
| S6 | Quando se avalia o `when`? | No instante do evento, para todas as regras desse evento, antes de correr qualquer uma. | O resultado das condições não depende da ordem das regras, e para detetar conflitos basta ver se as duas guardas podem ser verdadeiras ao mesmo tempo. Custo: uma regra pode correr quando a sua condição já deixou de ser verdadeira. |
| S7 | Quando correm as regras `on change`? | Ficam em fila e correm quando a regra atual acaba ou chega a um `wait`. | Cada regra corre sem interrupções, o que simplifica o simulador e a prova. Custo: a reação não é imediata e pode não ver valores intermédios. |
| S8 | Divisão por zero ou valor fora do intervalo durante a execução? | A execução dessa regra para e o erro fica registado. O que já foi feito mantém-se. | A casa continua a funcionar. Os casos constantes já são erro de compilação. |
| S9 | Quanto é `-7 / 2`? | -3, arredonda para zero, e `-7 % 2` é -1. | É o que fazem C e Java. A Parte I deixava o caso por definir. |
| S10 | `and` e `or` avaliam sempre os dois lados? | Não, o direito só se for preciso. | Permite proteger uma divisão: `n != 0 and 10 / n > 1`. |

**Consequência de S3 para as análises.** Durante um `wait`, outras regras podem mudar dispositivos e variáveis globais. As cadeias definição-uso ainda não contam com isso: assumem que o valor escrito antes do `wait` é o que se lê depois. A propagação de constantes já esquece esses valores em cada `wait`, incluindo os que estão dentro de cenas ativadas. As variáveis locais não são afetadas.

**Consequência de S2 para os ciclos.** Um ciclo de regras que escreve sempre os mesmos valores para ao fim de uma volta. O aviso `triggerCycle` distingue este caso de um ciclo que pode não parar. O exemplo `11_triggerCycle.domo` estabilizava e foi alterado para oscilar mesmo.

**Consequência de S1 com S3.** A `priority` decide a ordem em que as regras começam. Se a regra de prioridade mais baixa tiver um `wait` antes da escrita, essa escrita acontece depois e fica. `ruleConflict` não deteta este caso.

## Modelo para novas entradas

```
**Xn. Título.** (data) O que se decidiu. Porquê. Alternativas rejeitadas. Consequências e limitações.
```
