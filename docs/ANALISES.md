# Análises estáticas

Um programa Domo pode passar a análise semântica e mesmo assim configurar mal a casa. As análises procuram esses problemas e emitem **avisos**, que não impedem o programa de correr. O catálogo completo, com 18 avisos, está em [AVISOS.md](AVISOS.md). Estão implementados 7.

```
python -m domo.analyses examples/valid/03_full.domo
```

| Aviso | Problema | Representação | Técnica |
|---|---|---|---|
| `deadBranch` | bloco que nunca executa | CFG | propagação de constantes |
| `deadRule` | regra cuja guarda é sempre falsa | CFG e grafo de interação | propagação de constantes |
| `deadStore` | valor de variável local nunca lido | CFG | variáveis vivas |
| `unusedVariable` | variável local nunca lida | AST | procura de leituras |
| `ruleConflict` | regras do mesmo evento que deixam valores diferentes | interação e CFG | definições que chegam ao EXIT |
| `triggerCycle` | regras que se disparam em ciclo | interação | componentes fortemente ligadas |
| `stateOverride` | regra frequente que desfaz o que outra fez a uma hora marcada | interação e CFG | definições que chegam ao EXIT |

## 1. Propagação de constantes

**Propósito.** Saber que valores são sempre os mesmos, para encontrar código e regras que nunca correm. É a base das outras análises: o que nunca corre não gera mais avisos.

**Abordagem** ([domo/constants.py](../domo/constants.py)). É uma análise para a frente sobre o framework de [REPRESENTACOES.md](REPRESENTACOES.md).

| Componente | Definição |
|---|---|
| Facto | As localizações com valor conhecido, ou "inalcançável" |
| Início (ENTRY) | Nada conhecido, além dos valores fixos |
| Junção | Ficam só os valores iguais em todos os caminhos alcançáveis |
| Transferência | Uma escrita forte dá o valor da expressão; uma fraca só mantém um valor igual ao que lá estava; `activate` esquece o que a cena pode escrever |
| Arestas V/F | Se a condição é constante, a aresta impossível fica inalcançável |

Os **valores fixos** são as constantes e as variáveis globais que nenhuma regra ou cena escreve. É aqui que entra o domínio: `var away : bool = false` sem ninguém que a escreva vale sempre `false`.

**Pressupostos.** Durante um `wait`, outras regras podem mudar a casa, por isso só as variáveis locais mantêm o valor. Entre dois `wait`, a execução não é interrompida.

## 2. Escritas inúteis

**Propósito.** Encontrar valores calculados para nada, que quase sempre indicam um engano.

**Abordagem.** Variáveis vivas, uma análise para trás: uma escrita é inútil se a variável não está viva a seguir. Só se aplica a variáveis **locais**. As globais e os dispositivos podem ser lidos por outras regras.

**Exceção.** O Domo obriga a inicializar as variáveis. Em `var x : int = 0; if c { x = 1; } else { x = 2; }`, o 0 nunca é lido, mas o utilizador não o pode evitar, por isso não há aviso.

## 3. Conflitos entre regras

**Propósito.** Encontrar regras que respondem ao mesmo evento com ordens contrárias.

**Abordagem.** Para cada par de regras com o mesmo evento e a mesma prioridade, comparam-se os valores **finais** de cada localização, incluindo os das cenas ativadas. Há aviso se puderem ser diferentes.

Não há aviso quando:
- as prioridades são diferentes, porque ganha a mais alta;
- as guardas são opostas (`away` e `not away`, `x > 5` e `x <= 5`);
- as duas regras só somam ou subtraem valores fixos à mesma variável, porque a ordem não muda o resultado.

## 4. Ciclos de regras

**Propósito.** Encontrar regras que se disparam umas às outras.

**Abordagem.** A regra A tem uma seta para B se A pode escrever a propriedade que B observa. Um aviso por componente fortemente ligada, com o ciclo mais curto. Como `change` só dispara quando o valor muda, o aviso distingue dois casos:
- se cada propriedade do ciclo recebe sempre o mesmo valor constante, o ciclo para ao fim de uma volta;
- caso contrário, pode não parar.

## 5. Regras que se anulam

**Propósito.** Encontrar estados que não duram: uma regra `at` prepara a casa e outra, disparada por um sensor ou periódica, muda-a pouco depois.

**Abordagem.** Comparam-se os valores finais de cada regra `at` com os das regras de outros eventos. Duas horas marcadas não contam, porque ligar de manhã e desligar à noite é o normal.

## 6. Resultados

Em [03_full.domo](../examples/valid/03_full.domo), que passa sem erros:

| Linha | Aviso | Na casa |
|---|---|---|
| 75 | `deadRule` em `door_alert` | o alarme da porta nunca toca, porque nada muda `away` |
| 50 | `stateOverride`: `keep_warm` contra `bedtime` | o modo eco acaba na primeira mudança de temperatura |
| 88 | `stateOverride`: `ventilate` contra `bedtime` | a persiana fechada às 23:00 reabre se estiver calor |
| 37 | `stateOverride`: `welcome` contra `bedtime` | a luz apagada às 23:00 volta a acender com movimento |

O último é provavelmente intencional, o que mostra porque são avisos e não erros. `welcome` e `night_dim` escrevem ambas o brilho no mesmo evento, mas a `priority 1` resolve o conflito e não há aviso.

## 7. Verificação

Em [testes/test_analises.py](../testes/test_analises.py) (`python -m testes analises`, 60 testes):
- cada aviso implementado é o único encontrado no seu exemplo, e os exemplos dos 11 por implementar não dão falsos alarmes;
- 37 programas pequenos com o resultado esperado, muitos deles sem avisos;
- os avisos exatos de `03_full.domo`.

Para garantir que os testes não passam por acaso, introduziram-se quatro erros de propósito, um de cada vez: não esquecer valores no `wait`, seguir ramos impossíveis, ignorar a `priority` e nunca apagar variáveis vivas. Todos foram detetados.

## 8. Limitações

- **`now` é sempre desconhecido.** `when now > 22:00 and now < 06:00` nunca é verdadeiro e não é detetado. Exige uma análise de intervalos.
- **Os ciclos não têm em conta as guardas**, a não ser as sempre falsas. Uma guarda pode parar um ciclo que o aviso diz não parar.
- **Só se comparam eventos iguais.** `at 08:00` e `every 1 hour` podem coincidir e não são vistos como conflito.
- **A `priority` só ordena o início das regras.** Uma escrita depois de um `wait` numa regra de prioridade baixa pode ficar por cima, sem aviso.
- **As guardas opostas só são reconhecidas na forma direta.** `x > 5` e `x < 3` nunca são verdadeiras juntas, mas dão aviso.
- **Mudanças feitas à mão ou por sensores** contam como desconhecidas ao entrar numa regra, mas não durante a sua execução.
