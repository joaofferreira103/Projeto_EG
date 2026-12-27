# Erros que um utilizador do Domo pode cometer, vistos nos grafos

Os quatro programas abaixo **passam a análise semântica sem erros** (`python -m domo.analisador` termina com código 0). Mesmo assim, configuram mal a casa. Os grafos da Fase 1 mostram cada problema; `python -m domo.analyses` transforma-os em avisos. O catálogo completo, com 18 avisos, está em [../AVISOS.md](../AVISOS.md).

Nos diagramas, **a vermelho** está o que revela o erro. Os SVG em [grafos/](grafos/) são a saída direta das ferramentas, sem anotações.

| # | Caso | Grafo | No exemplo de referência? |
|---|---|---|---|
| 1 | Regras que se disparam umas às outras | interação | não |
| 2 | Alarme que nunca dispara | interação + constantes | **sim** (`door_alert`) |
| 3 | Modo eco anulado | interação | **sim** (`eco_mode` / `keep_warm`) |
| 4 | Variável redefinida antes de ser lida | CFG + def-use | não |

---

## 1. Regras que se disparam umas às outras

[examples/warnings/11_triggerCycle.domo](../../examples/warnings/11_triggerCycle.domo)

```
rule persiana_segue_luz on change lamp.brightness { shade.position = 100 - lamp.brightness; }
rule luz_segue_persiana on change shade.position  { lamp.brightness = shade.position; }
rule ajuste_fino on change heater.target_temp { heater.target_temp = heater.target_temp + 0.5; }
```

```mermaid
flowchart LR
  r1["persiana_segue_luz"]
  r2["luz_segue_persiana"]
  r3["ajuste_fino"]
  p1{{"lamp.brightness"}}
  p2{{"shade.position"}}
  p3{{"heater.target_temp"}}
  p1 ==>|"change"| r1
  r1 -->|"= 100 - brightness"| p2
  p2 ==>|"change"| r2
  r2 -->|"= position"| p1
  p3 ==>|"change"| r3
  r3 -->|"= target_temp + 0.5"| p3
  linkStyle 0,1,2,3,4,5 stroke:#d62728,stroke-width:3px
```

- **O problema:** cada regra, sozinha, está correta. Juntas formam um ciclo no grafo.
- **Na casa:** com a luz a 80, a persiana vai para 20, a luz para 20, a persiana para 80, a luz para 80, e recomeça. O termóstato sobe 0,5 °C de cada vez sem parar.
- **Deteção:** procurar ciclos (componentes fortemente ligadas) no grafo de interação.

Grafo gerado: [grafos/1_ciclo.svg](grafos/1_ciclo.svg)

---

## 2. Alarme que nunca dispara

[examples/warnings/12_deadRule.domo](../../examples/warnings/12_deadRule.domo), o mesmo caso que `door_alert` em [03_full.domo](../../examples/valid/03_full.domo)

```
var away : bool = false;
rule alarme on signal door.opened when away { notify "Porta aberta com a casa vazia"; }
```

```mermaid
flowchart LR
  e(["signal door.opened"])
  r["alarme<br/>when away"]
  v{{"away = false"}}
  w["nenhuma regra<br/>nem cena"]
  e -->|"dispara"| r
  v -.->|"lida na guarda"| r
  w -.->|"nunca escreve"| v
  style v stroke:#d62728,stroke-width:3px
  style w stroke:#d62728,stroke-dasharray:4
```

- **O problema:** no grafo de interação, nenhuma regra nem cena escreve `away`. A variável é, na prática, a constante `false`, e a guarda nunca é verdadeira.
- **Na casa:** o utilizador julga que tem um alarme de intrusão, mas ele nunca dispara. No 03_full, o `when not away` de `welcome` e `night_dim` é também sempre verdadeiro.
- **Deteção:** as escritas no grafo de interação dizem que `away` não tem escritores. A propagação de constantes no CFG avalia então a guarda a `false`.

Grafo gerado: [grafos/2_regra_morta.svg](grafos/2_regra_morta.svg). O grafo atual não mostra as leituras feitas nas guardas, por isso o nó `away` do diagrama acima foi acrescentado à mão.

---

## 3. Modo eco anulado

[examples/warnings/13_stateOverride.domo](../../examples/warnings/13_stateOverride.domo), versão reduzida de `bedtime → goodnight → eco_mode` contra `keep_warm` em [03_full.domo](../../examples/valid/03_full.domo)

```
rule modo_eco on at 23:00 { heater.target_temp = 18.0; }
rule manter_conforto on change heater.current_temp { heater.target_temp = 21.5; }
```

```mermaid
flowchart LR
  e1(["at 23:00"])
  e2{{"heater.current_temp"}}
  r1["modo_eco"]
  r2["manter_conforto"]
  p{{"heater.target_temp"}}
  e1 -->|"dispara"| r1
  e2 ==>|"change"| r2
  r1 -->|"= 18.0"| p
  r2 -->|"= 21.5"| p
  linkStyle 2,3 stroke:#d62728,stroke-width:3px
  style p stroke:#d62728,stroke-width:3px
```

- **O problema:** duas regras com eventos **diferentes** escrevem valores diferentes na mesma propriedade. A segunda dispara com um sensor, ou seja, muitas vezes.
- **Na casa:** às 23:00 o aquecimento desce para o modo eco. Na primeira mudança de temperatura volta a subir, e o modo eco dura minutos. No 03_full acontece o mesmo com a persiana: `goodnight` fecha-a e `ventilate` reabre-a.
- **Deteção:** agrupar as escritas por propriedade, e não só por evento. Uma verificação de `priority` não apanha este caso, porque as regras não correm ao mesmo tempo.

Grafo gerado: [grafos/3_modo_eco.svg](grafos/3_modo_eco.svg)

---

## 4. Variável redefinida antes de ser lida

[examples/warnings/01_deadStore.domo](../../examples/warnings/01_deadStore.domo)

```
rule jantar on at 20:00 {
  var nivel : int = 50;
  nivel = 30;
  lamp.brightness = nivel;
}
```

```mermaid
flowchart TD
  n0(["rule jantar<br/>on at 20:00"])
  n2["var nivel : int = 50"]
  n3["nivel = 30"]
  n4["lamp.brightness = nivel"]
  n1(["EXIT"])
  n0 --> n2 --> n3 --> n4 --> n1
  n3 -.->|"def-use: nivel"| n4
  style n2 stroke:#d62728,stroke-width:3px
```

- **O problema:** a linguagem permite redefinir variáveis. No CFG, a definição `= 50` não tem nenhuma cadeia def-use: é sobrescrita antes de ser lida. A única cadeia é `3 → 4`.
- **Deteção:** definições que chegam ou liveness sobre o CFG (`python -m domo.cfg ... --defuse`).
- **Transformação:** a escrita pode ser eliminada sem mudar o comportamento (Fase 3).
- **Cuidado no domínio:** com propriedades de dispositivos (`lamp.brightness = 30; lamp.brightness = 70;`) só se pode eliminar se nenhuma regra reagir com `on change lamp.brightness`. A escrita intermédia pode disparar outras regras, e é o grafo de interação que responde a isso.

Grafo gerado: [grafos/4_redefinicao_cfg.svg](grafos/4_redefinicao_cfg.svg)

---

## Como reproduzir

```
python -m domo.analisador examples/warnings/11_triggerCycle.domo        # passa sem erros
python -m domo.interaction examples/warnings/11_triggerCycle.domo       # mostra o ciclo
python -m domo.analyses examples/warnings/11_triggerCycle.domo          # avisa
python -m domo.cfg examples/warnings/01_deadStore.domo --defuse          # mostra a definição sem uso
python -m domo.interaction examples/warnings/13_stateOverride.domo --formato svg -o grafo.svg
```
