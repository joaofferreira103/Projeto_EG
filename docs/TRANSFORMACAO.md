# Transformação: simplificador Domo → Domo

O simplificador recebe um programa Domo sem erros e devolve outro, também Domo, que faz o mesmo com menos código. A correção assenta em duas coisas: um argumento para cada regra (secção 4) e a comparação dos dois programas num simulador (secção 5).

```
python -m domo.transform examples/valid/03_full.domo --diff
python -m domo.interp examples/valid/03_full.domo examples/cenarios/dia_03_full.txt
```

## 1. Propósito

As análises encontram código que não serve para nada. O simplificador usa esses resultados para o tirar. O programa que sobra é mais fácil de rever e mostra o que a casa faz mesmo. Em `03_full.domo`:

- a regra `door_alert` desaparece, porque nunca corre;
- `when not away` desaparece de `welcome` e `night_dim`, porque é sempre verdade;
- `comfort + night_offset` passa a `20.0`;
- `away` e `night_offset` deixam de ser usadas e saem.

O resultado também serve de diagnóstico: se uma regra importante desaparece, o programa tem um problema.

## 2. Abordagem

[domo/transform.py](../domo/transform.py) faz passagens sobre o AST. Cada uma usa a propagação de constantes e as variáveis vivas de [ANALISES.md](ANALISES.md), escreve o resultado com o pretty-printer e volta a analisá-lo. Repete até nada mudar, porque uma simplificação abre caminho a outras.

| Regra | Antes | Depois |
|---|---|---|
| T1. Calcular | `c * 2 + 1`, com `c` = 10 | `21` |
| T2. Lógica | `true and e`, `false or e`, `not not e` | `e` |
| T3. Guarda verdadeira | `on E when true { A }` | `on E { A }` |
| T4. Regra morta | `on E when false { A }` | nada |
| T5. Condição conhecida | `if true { A } else { B }` | `A` |
| T6. Ciclo sem efeito | `repeat 0 times { A }`, `for x in g { }` | nada |
| T7. Escrita inútil | `x = e;` com `x` local e nunca lida a seguir | nada |
| T8. Variável sem uso | `var x : int = e;` | nada |

Uma referência simples a uma constante (`max_load`) fica como está, porque o nome explica o valor.

## 3. O que quer dizer "fazer o mesmo"

O significado de um programa é o que se observa na casa. Dois programas são equivalentes se, para os mesmos acontecimentos, produzem o mesmo **registo**: as mesmas escritas em dispositivos, as mesmas notificações e os mesmos erros, à mesma hora e pela mesma ordem. As variáveis globais que sobram têm de acabar com o mesmo valor.

O registo inclui escritas que não mudam nada (`turn_on()` numa luz ligada), por isso a comparação é mais exigente do que o que se vê na casa.

O **simulador** ([domo/interp.py](../domo/interp.py)) executa esta definição. Segue a semântica S1 a S10 de [DECISOES.md](DECISOES.md). O relógio dispara as regras `at` e `every`; os sensores, os sinais e as mudanças feitas à mão vêm de um cenário em texto.

## 4. Porque é que cada regra é segura

Tudo parte de um facto: se a propagação de constantes diz que `x` vale `v` antes de uma instrução, então vale mesmo `v` sempre que essa instrução corre. Entre dois `wait` a execução não é interrompida (S7), e em cada `wait` esquece-se tudo o que outras regras podem mudar (S3).

- **T1.** A expressão tem sempre esse valor. Calcular não muda o estado. Só poderia ver-se se desse um erro, por isso uma expressão com um divisor desconhecido ou nulo não é tocada.
- **T2.** `true and e` e `false or e` avaliam `e` e devolvem o seu valor (S10). `false and e` e `true or e` nunca avaliam `e`, por isso tirá-lo não esconde um erro. `e and false` só passa a `false` se `e` não puder falhar.
- **T3 e T4.** Uma guarda constante dá sempre o mesmo. Uma regra que nunca entra na fila não escreve, não notifica e não altera a ordem das outras.
- **T5.** Só um dos ramos corre. Se declarar variáveis, só sobe para o bloco de fora se nenhum nome entrar em conflito.
- **T6.** Zero voltas ou um corpo vazio não fazem nada, desde que calcular o número de voltas não possa falhar.
- **T7.** Uma variável local só é vista pela sua execução. Se não é lida a seguir, o valor não influencia nada. Não se aplica a variáveis globais nem a dispositivos, que outras regras podem ler ou observar com `on change`.
- **T8.** Igual a T7, para uma variável que ninguém refere.

**O resultado continua a compilar.** O compilador rejeita `1 / 0` e `brightness = 150`, mas aceita-os escondidos atrás de uma variável, e aí são erros de execução. Escrever o valor transformaria um programa válido num inválido. Por isso não se escrevem divisores nulos, valores fora do intervalo, nem o valor de constantes locais.

**Termina.** Cada passagem tira nós do AST ou troca uma expressão por um literal. Nenhuma regra acrescenta código.

## 5. Evidência

Em [testes/test_transform.py](../testes/test_transform.py) e [testes/test_simulador.py](../testes/test_simulador.py) (`python -m testes simulador simplificador`):

- **Simulador.** 21 casos, com cada decisão S1 a S10 verificada em pelo menos um.
- **Regras.** 18 programas com o resultado exato. Em 9 o resultado é o próprio programa, porque simplificar seria errado ou tirava informação.
- **Equivalência.** 400 programas aleatórios, cada um com 2 cenários aleatórios: o registo e o estado final são iguais em todas as 800 simulações. Os programas incluem cenas, `wait`, ciclos, regras em cascata e erros de execução.
- **Idempotência.** Simplificar duas vezes dá o mesmo que uma, nos programas aleatórios e em 51 programas dos exemplos e dos testes.
- **Propagação de constantes.** Antes de cada instrução, o simulador confirma os valores que a análise garante, e que nenhuma instrução dada como inalcançável corre.

**Os testes encontraram um erro real.** Numa bateria maior, corrida à parte, o simplificador gerou programas que não compilavam: calcular uma constante local tornava visível uma divisão por zero. Foi corrigido, tem um teste próprio, e outros 3000 programas aleatórios passaram depois sem falhas.

**Os testes não passam por acaso.** Introduziram-se oito erros de propósito, um de cada vez: ignorar expressões que falham, tratar variáveis globais como locais, não esquecer valores no `wait`, não esquecer o que uma cena escreve, tratar escritas em `for` como certas, ignorar conflitos de nomes, ignorar intervalos e tirar regras vivas. Todos foram detetados. O da cena só o foi depois de o gerador passar a criar mais cenas.

## 6. Limitações

- Os testes mostram que não se encontraram diferenças, não que não existem. O argumento da secção 4 é informal e não foi verificado por uma ferramenta.
- Perdem-se os comentários, porque o AST não os guarda.
- Não se simplificam escritas em dispositivos, mesmo as repetidas.
- Não se expandem cenas nem ciclos: o programa ficava maior.
- `now` é sempre desconhecido, por isso uma guarda impossível sobre horas fica.
- O simulador corre as regras empatadas pela ordem do texto. A linguagem não garante essa ordem: `--inverter-empates` mostra a outra.
- Um ciclo de regras que não estabiliza é cortado ao fim de 1000 execuções no mesmo instante.
