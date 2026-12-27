# Avisos: erros que a semântica deixa passar

A análise semântica da Parte I rejeita programas **mal formados**: tipos errados, nomes por declarar, constantes fora do intervalo, ciclos em `activate`. Um programa pode passar essa verificação e mesmo assim configurar mal a casa. Pode ter uma regra que nunca dispara, duas regras que se contradizem, ou uma porta que se destranca sozinha.

Este capítulo cataloga esses erros. Cada um tem um código de aviso, um exemplo mínimo em [examples/warnings/](../examples/warnings/) e a representação intermédia que permite detetá-lo. Os 18 exemplos passam todos a verificação semântica (`python -m domo.analisador` termina com código 0).

**Implementados** em [domo/analyses.py](../domo/analyses.py): `deadStore`, `unusedVariable`, `deadBranch`, `ruleConflict`, `triggerCycle`, `deadRule` e `stateOverride`. A descrição, os resultados e as limitações estão em [ANALISES.md](ANALISES.md). Os outros 11 são trabalho futuro.

Os avisos não impedem a execução do programa, ao contrário dos erros semânticos. Muitos dependem de uma aproximação (o programa *pode* ter o problema), por isso a decisão fica com o utilizador.

## Resumo

| # | Código | Problema | Representação | Análise |
|---|---|---|---|---|
| 1 | `deadStore` | variável escrita e sobrescrita antes de ser lida | CFG | liveness |
| 2 | `overwrittenWrite` | propriedade escrita duas vezes seguidas | CFG | liveness com estado da casa |
| 3 | `cancellingCommands` | comando desfeito por outro na mesma regra | CFG + catálogo | liveness com `effects` |
| 4 | `unusedVariable` | variável local nunca lida | CFG | def-use |
| 5 | `deadBranch` | condição de `if` constante | CFG | propagação de constantes |
| 6 | `possibleDivisionByZero` | divisor que vale 0 por fluxo | CFG | propagação de constantes |
| 7 | `impossibleGuard` | guarda `when` sempre falsa | — | intervalos sobre `time`/números |
| 8 | `guardEventMismatch` | guarda incompatível com a hora do evento `at` | — | intervalos + evento |
| 9 | `possibleOutOfRange` | valor não constante que pode sair do intervalo | CFG | intervalos |
| 10 | `ruleConflict` | regras do mesmo evento escrevem valores diferentes | interação | escritas por evento |
| 11 | `triggerCycle` | regras que se disparam umas às outras | interação | ciclos no grafo |
| 12 | `deadRule` | guarda depende de variável que ninguém escreve | interação + CFG | constantes globais |
| 13 | `stateOverride` | uma regra desfaz o efeito de outra (eventos diferentes) | interação | escritas por propriedade |
| 14 | `overlappingExecution` | execução mais longa que o período do `every` | CFG | soma dos `wait` |
| 15 | `unsafeUnlock` | `unlock()` sem guarda | interação | política de domínio |
| 16 | `impossibleComparison` | comparação com um valor que a variável nunca toma | interação + CFG | conjuntos de valores |
| 17 | `unusedDeclaration` | cena nunca ativada, dispositivo nunca usado | interação | alcançabilidade |
| 18 | `ineffectiveCommand` | comando sem efeito no estado atual do dispositivo | CFG + catálogo | estado abstrato do dispositivo |

Os avisos dividem-se em dois grupos. O primeiro olha para **uma regra de cada vez** (CFG e fluxo de dados) e é análise clássica de compiladores. O segundo olha para **várias regras em conjunto** (grafo de interação) e é específico de uma linguagem Evento-Condição-Ação. O segundo grupo é o mais relevante para o domínio.

## 1. Dentro de uma regra (CFG e fluxo de dados)

As variáveis podem ser redefinidas, numa atribuição ou num ramo de `if`, e as propriedades dos dispositivos podem ser escritas várias vezes. Para saber que valor chega a cada ponto é preciso seguir o CFG. As definições que chegam e as cadeias def-use ([domo/dataflow.py](../domo/dataflow.py)) já fazem isso. Estes avisos acrescentam análises sobre o mesmo framework.

### 1.1 `deadStore`: escrita morta

```
rule jantar on at 20:00 {
  var nivel : int = 50;
  nivel = 30;
  lamp.brightness = nivel;
}
```

O `50` nunca é lido. Deteta-se com **liveness** (backward): uma definição de uma variável local está morta se a variável não está viva à saída do nó. Só se aplica a **variáveis locais**. Uma variável global pode ser lida por outra regra, e uma propriedade de dispositivo é observável pela casa. Ambas consideram-se vivas no EXIT. Este é o aviso com eliminação mais direta: a transformação da Fase 3 pode remover a escrita sem mudar o comportamento.

### 1.2 `overwrittenWrite`: escrita sobrescrita

```
lamp.brightness = 30;
lamp.brightness = 70;
```

A casa nunca chega a ver o `30`. É uma variante de liveness sobre propriedades: duas escritas fortes na mesma localização, sem `wait` nem leitura entre elas. Há um ponto de semântica em aberto: se a escrita intermédia gerar um evento `change`, pode disparar regras e então **não** é morta. O aviso só deve ser emitido, e a escrita só deve ser eliminada, se nenhuma regra estiver à escuta dessa propriedade (pergunta-se ao grafo de interação).

### 1.3 `cancellingCommands`: comandos que se anulam

```
door.lock();
notify "Porta trancada";
door.unlock();
```

Os dois comandos escrevem `door.locked` (entrada `effects` do catálogo). É o mesmo padrão de 1.2 aplicado a comandos. Aqui é grave, porque a porta fica destrancada ao contrário do que a notificação diz.

### 1.4 `unusedVariable`: variável local não usada

```
var extra : int = 5;
```

A definição não tem nenhum uso nas cadeias def-use. Sai diretamente da análise existente.

### 1.5 `deadBranch`: ramo morto

```
const limite : int = 10;
...
if limite > 20 { lamp.brightness = 100; }
```

Usa **propagação de constantes** sobre o CFG (forward, reticulado ⊥ < constante < ⊤). Se a condição de um nó de decisão for constante, uma das arestas V/F nunca é seguida. A transformação pode eliminar o ramo.

### 1.6 `possibleDivisionByZero`

```
var passos : int = 0;
lamp.brightness = 100 / passos;
```

O erro `divisionByZero` da Parte I só olha para expressões constantes. Aqui o 0 chega por fluxo. Usa-se a mesma propagação de constantes que em 1.5. É *possível* e não *certo* quando a variável só vale 0 nalguns caminhos.

### 1.7 `impossibleGuard`: guarda sempre falsa

```
rule luz_de_presenca on signal pir.motion_detected when now > 22:00 and now < 06:00 { ... }
```

Este é o erro clássico da domótica. A noite atravessa a meia-noite e nenhuma hora é ao mesmo tempo maior que 22:00 e menor que 06:00. O correto é `or`. Deteta-se com **intervalos**: `now ∈ [00:00, 23:59]`, cada comparação restringe o intervalo, `and` interseta e `or` une. Um resultado vazio significa uma guarda impossível. O mesmo serve para propriedades com intervalo conhecido (`brightness > 120`).

### 1.8 `guardEventMismatch`: guarda incompatível com o evento

```
rule abrir on at 08:00 when now > 20:00 { ... }
```

Num evento `at HH:MM`, `now` é conhecido. A guarda avalia-se para um valor constante e é sempre falsa. É o caso anterior com `now ∈ [08:00, 08:00]`.

### 1.9 `possibleOutOfRange`: valor que pode sair do intervalo

```
lamp.brightness = lamp.brightness + 10;
```

O erro `outOfRange` da Parte I só verifica valores constantes. Com intervalos, `brightness ∈ [0, 100]` vindo do ENTRY, a soma dá `[10, 110]`, que excede o máximo. O aviso inclui uma sugestão do tipo "considere limitar com `if lamp.brightness <= 90`", que a análise reconhece porque restringe o intervalo no ramo V.

## 2. Entre regras (grafo de interação)

Numa linguagem Evento-Condição-Ação, os erros mais caros não estão dentro de uma regra. Estão na forma como as regras se combinam. O grafo de interação ([domo/interaction.py](../domo/interaction.py)) já calcula o que cada regra escreve (também através de `activate`) e que regras pode disparar. Falta transformar isso em avisos.

### 2.1 `ruleConflict`: conflito no mesmo evento

```
rule acolhimento on signal pir.motion_detected { lamp.brightness = 80; }
rule poupanca    on signal pir.motion_detected { lamp.brightness = 5; }
```

O grafo de interação já mostra as duas escritas. Agrupam-se as regras por evento e, para cada propriedade escrita por duas ou mais, compara-se:
- valores diferentes (ou não constantes) e nenhuma `priority`, ou a mesma, dão **aviso**;
- com prioridades diferentes, o conflito está resolvido e não há aviso.

Para dar menos falsos positivos podem usar-se as guardas. Se a análise de intervalos (1.7) mostrar que as guardas das duas regras são disjuntas (por exemplo uma de dia e outra de noite), as regras nunca correm juntas.

### 2.2 `triggerCycle`: cascata cíclica

```
rule persiana_segue_luz on change lamp.brightness { shade.position = 100 - lamp.brightness; }
rule luz_segue_persiana on change shade.position { lamp.brightness = shade.position; }
rule ajuste_fino on change heater.target_temp { heater.target_temp = heater.target_temp + 0.5; }
```

O grafo de interação já tem as arestas:

```
persiana_segue_luz -> luz_segue_persiana
luz_segue_persiana -> persiana_segue_luz
ajuste_fino -> ajuste_fino
```

A análise procura ciclos (componentes fortemente ligadas) e emite o aviso com o caminho. Na casa real, isto põe dispositivos a oscilar e enche a rede de comandos. O aviso distingue dois casos: um ciclo em que as escritas são constantes iguais estabiliza depois de uma volta (escrever 50 em algo que já está a 50 não gera `change`). Um ciclo com `+ 0.5` não estabiliza.

### 2.3 `deadRule`: regra que nunca faz nada

```
var away : bool = false;
rule alarme on signal door.opened when away { ... }
```

Nenhuma regra ou cena escreve `away`, por isso vale sempre `false` e a guarda nunca é verdadeira. Junta as duas representações: o grafo de interação diz que **ninguém** escreve `away`, e então a variável global comporta-se como constante e a propagação de constantes (1.5) avalia a guarda. **O nosso exemplo de referência tem este erro**: `door_alert` em [03_full.domo](../examples/valid/03_full.domo) nunca dispara, e o `when not away` de `welcome` e `night_dim` é sempre verdadeiro.

### 2.4 `stateOverride`: uma regra desfaz outra

```
rule modo_eco on at 23:00 { heater.target_temp = 18.0; }
rule manter_conforto on change heater.current_temp { heater.target_temp = 21.5; }
```

São eventos diferentes, por isso não há conflito no sentido de 2.1. Mas a segunda regra desfaz a primeira na próxima mudança de temperatura, e o modo eco dura minutos. Deteta-se ao agrupar as escritas **por propriedade** em vez de por evento: duas regras com eventos diferentes que escrevem valores diferentes na mesma propriedade. É um aviso informativo, porque às vezes é intencional (a luz liga com movimento e desliga com um temporizador). O que o torna suspeito é uma das regras ter um evento periódico ou de sensor, que se repete. **O exemplo de referência também tem este erro**: `keep_warm` anula `eco_mode`, e `ventilate` reabre a persiana que `goodnight` fechou.

### 2.5 `overlappingExecution`: execuções sobrepostas

```
rule pisca on every 1 min {
  lamp.turn_on();
  wait 5 min;
  lamp.turn_off();
}
```

A duração máxima de uma execução é a soma dos `wait` no caminho mais longo do CFG. Os `repeat n times` com `n` constante multiplicam. Se essa duração for maior ou igual ao período do `every`, as execuções sobrepõem-se. O mesmo raciocínio serve para eventos de sensor muito frequentes.

### 2.6 `unsafeUnlock`: política de segurança

```
rule abrir_a_quem_chega on signal pir.motion_detected { door.unlock(); }
```

Esta é uma regra de **política do domínio** e não de fluxo de dados. Um comando que escreve `door_lock.locked` com o valor "destrancado" deve estar protegido por uma guarda. Pelo grafo de interação, a análise cobre também o `unlock()` dentro de uma cena ativada pela regra. Outras políticas do mesmo tipo: desligar um `plug` de que depende outro dispositivo, ou abrir estores durante a noite.

### 2.7 `impossibleComparison`: comparação com valor que nunca ocorre

```
var modo : string = "casa";
rule sair on signal door.opened { modo = "fora"; }
rule apagar on every 10 min when modo == "Fora" { ... }
```

Juntam-se todos os valores que alguma vez são escritos em `modo` (o inicializador e todas as atribuições no programa): `{"casa", "fora"}`. `"Fora"` não está no conjunto, por isso a comparação é sempre falsa. Isto apanha um erro de escrita que o sistema de tipos não pode apanhar, porque a linguagem não tem enumerações.

### 2.8 `unusedDeclaration`: declarações sem uso

```
scene cinema { lamp.brightness = 5; }   // nenhum activate cinema
device probe : temp_sensor;              // nenhuma regra lê probe
```

Uma cena não alcançável a partir de nenhuma regra no grafo de chamadas, ou um sensor que nenhuma regra lê nem usa como evento. Normalmente é configuração esquecida.

### 2.9 `ineffectiveCommand`: comando sem efeito

```
lamp.turn_off();
lamp.fade_to(60);
```

Segundo o catálogo, `fade_to` só muda `brightness` e não liga a luz, por isso o utilizador não vê nada. Precisa de um **estado abstrato do dispositivo** propagado pelo CFG (`power ∈ {ligado, desligado, desconhecido}`). Entre regras, é o caso de `wake_up` depois de `goodnight` no exemplo de referência. Este aviso depende de uma **decisão de semântica** que ainda está por tomar e terá de ficar no relatório: `fade_to` numa luz desligada liga-a ou não? A resposta também decide o comportamento do interpretador da Fase 3.

## 3. O exemplo de referência

Sobre [03_full.domo](../examples/valid/03_full.domo), que passa sem erros, estes avisos encontrariam:

| Aviso | Onde | Problema |
|---|---|---|
| `deadRule` | `door_alert` | `away` nunca é escrito; o alarme nunca dispara |
| `stateOverride` | `eco_mode` / `keep_warm` | o modo eco é desfeito na próxima mudança de temperatura |
| `stateOverride` | `goodnight` / `ventilate` | a persiana fechada às 23:00 reabre se estiver calor |
| `ruleConflict` | `welcome` / `night_dim` | resolvido pela `priority 1`, mas só para `brightness` |
| `ineffectiveCommand` | `goodnight` → `wake_up` | `fade_to(60)` numa luz desligada |

Para a apresentação faz sentido manter o exemplo assim, porque mostra que um programa "correto" para o sistema de tipos tem problemas reais. Depois mostra-se a versão corrigida.

## 4. Limites da linguagem e extensões propostas

A linguagem já deixa o utilizador cometer erros variados, por isso **não é preciso mudar a gramática**. Há erros importantes do domínio que ainda não se conseguem *escrever* porque faltam dispositivos ou informação no catálogo. Acrescentá-los só mexe em `DEVICE_CATALOG`:

| Extensão do catálogo | Erro que passa a poder escrever-se e detetar-se |
|---|---|
| intervalo em `thermostat.target_temp` (ex.: 5..30) | `heater.target_temp = 80.0` passa a dar o erro `outOfRange` existente |
| `contact_sensor` (janela/porta aberta, evento `opened`/`closed`) | aquecimento ligado com a janela aberta (conflito de energia) |
| `smoke_sensor` + `siren` | regra que desliga a sirene, ou portas trancadas durante um alarme de incêndio (política de segurança, como 2.6) |
| `presence` (alguém em casa) | dá uma fonte natural para `away` e resolve o `deadRule` do exemplo de referência |
| `effects` mais completos (ex.: `fade_to` liga a luz?) | torna 2.9 decidível |

Não se propõe mudar a gramática (enumerações, aritmética com `time`, temporizadores canceláveis). Isso obrigaria a justificar alterações à Parte I sem abrir classes de erro novas que as análises acima não cubram: o caso das enumerações já é tratado por 2.7.
