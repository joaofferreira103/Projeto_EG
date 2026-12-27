# Plano de trabalhos da Parte II

Entrega a **14 de janeiro de 2027** (GitHub), apresentação a **15 de janeiro** (10 minutos com demo). As decisões tomadas pelo caminho ficam em [DECISOES.md](DECISOES.md), que serve de base ao relatório.

## Onde estamos (27 de dezembro de 2026)

| Pedido no enunciado | Estado | O que falta |
|---|---|---|
| 1. CFG e outras representações | feito | corrigir duas falhas (etapa 1) |
| 2. Análise estática | desenhada em [AVISOS.md](AVISOS.md), sem código | tudo o resto |
| 3. Transformação com evidência de correção | por fazer | simplificador, interpretador, testes |
| 4. Ferramenta integrada | cada módulo corre à parte | comando único e relatório HTML |
| Relatório e apresentação | capítulos soltos em `docs/`, 4 casos em `docs/apresentacao/` | juntar tudo no fim |

A bateria de testes passa toda (147/147).

## Etapas

### 1. Fechar a base (até 29 dez)

- [ ] Decidir a semântica de execução (S1 a S8 em [DECISOES.md](DECISOES.md)).
- [ ] `activate` passa a contar com as escritas da cena (`domo/cfg.py`).
- [ ] O grafo de interação regista escritas em variáveis globais (`domo/interaction.py`).
- [ ] Um teste para cada falha.

**Pronto quando:** os dois programas da secção "Falhas conhecidas" dão o resultado certo e os testes antigos continuam a passar.

### 2. Análises (até 2 jan)

Em `domo/analyses.py`, com os avisos a apontar a linha:

- [ ] `ruleConflict`: regras do mesmo evento que escrevem valores diferentes.
- [ ] `triggerCycle`: regras que se disparam em ciclo.
- [ ] `deadBranch` e `deadRule`: propagação de constantes.
- [ ] `deadStore`: variável local escrita e nunca lida.
- [ ] `stateOverride`: regras de eventos diferentes que se anulam. É a primeira a cair se faltar tempo.
- [ ] `testes/test_analises.py`, a ler o `// expect:` de `examples/warnings/`.

**Pronto quando:** cada aviso implementado é encontrado no seu exemplo, e `03_full.domo` dá os avisos previstos em AVISOS.md.

### 3. Interpretador e simplificador (até 7 jan)

- [ ] `domo/interp.py`: recebe um programa e uma sequência de eventos, devolve o estado da casa e as notificações.
- [ ] `domo/transform.py`: dobragem de constantes, ramos mortos, escritas mortas, regras que nunca disparam.
- [ ] Testes: original e simplificado comportam-se da mesma forma nas mesmas sequências de eventos, e simplificar duas vezes dá o mesmo que uma.

**Pronto quando:** a equivalência passa em todos os exemplos e em sequências de eventos aleatórias.

### 4. Ferramenta (até 9 jan)

- [ ] `python -m domo {check,ast,cfg,graph,analyze,transform,simulate,report}`.
- [ ] Relatório HTML com grafos e avisos, para a demo.
- [ ] README atualizado e instalação testada de raiz.

### 5. Relatório e apresentação (até 13 jan)

- [ ] Pôr o relatório da Parte I no repositório e estendê-lo a partir de DECISOES.md e dos capítulos em `docs/`.
- [ ] Slides e ensaio da demo.

O dia 14 fica só para a entrega.

## Falhas conhecidas

Confirmadas a 27 de dezembro. Corrigem-se antes das análises, que herdariam o erro.

**Escritas de uma cena ignoradas.** A última leitura devia ver o 0 da cena. As cadeias definição-uso ligam-na ao 80:

```
scene escuro { lamp.brightness = 0; }
rule r on at 08:00 {
  lamp.brightness = 80;
  activate escuro;
  if lamp.brightness > 50 { notify "claro"; }
}
```

**Escritas em variáveis globais ignoradas.** O grafo de interação não lista `sair` como escritora de `away`, e o aviso `deadRule` diria, sem razão, que o alarme nunca dispara:

```
var away : bool = false;
rule sair on at 09:00 { away = true; }
rule alarme on signal door.opened when away { notify "Porta aberta"; }
```

## Fora do plano

Só se sobrar tempo: os outros avisos do catálogo, expandir cenas e desenrolar ciclos, tradução para Home Assistant, extensão VS Code.
