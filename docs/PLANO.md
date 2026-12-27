# Plano de trabalhos da Parte II

Entrega a **14 de janeiro de 2027** (GitHub), apresentação a **15 de janeiro** (10 minutos com demo). As decisões tomadas pelo caminho ficam em [DECISOES.md](DECISOES.md), que serve de base ao relatório.

## Onde estamos (27 de dezembro de 2026)

| Pedido no enunciado | Estado | O que falta |
|---|---|---|
| 1. CFG e outras representações | feito | — |
| 2. Análise estática | 7 avisos feitos, em [ANALISES.md](ANALISES.md) | — |
| 3. Transformação com evidência de correção | feita, em [TRANSFORMACAO.md](TRANSFORMACAO.md) | — |
| 4. Ferramenta integrada | feita, em [FERRAMENTA.md](FERRAMENTA.md) | — |
| Relatório e apresentação | capítulos soltos em `docs/`, 4 casos em `docs/apresentacao/` | juntar tudo no fim |

A bateria de testes passa toda (299/299).

## Etapas

### 1. Fechar a base (até 29 dez)

- [x] Decidir `priority`, `wait` e `fade_to` (S1, S3 e S4 em [DECISOES.md](DECISOES.md)).
- [x] Decidir o resto da semântica de execução (S2 e S5 a S8).
- [x] `activate` passa a contar com as escritas da cena (`domo/cfg.py`).
- [x] O grafo de interação regista escritas em variáveis globais (`domo/interaction.py`).
- [x] Um teste para cada falha.

**Pronto quando:** os dois programas da secção "Falhas corrigidas" dão o resultado certo e os testes antigos continuam a passar.

### 2. Análises (até 2 jan)

Em `domo/analyses.py`, com os avisos a apontar a linha:

- [x] `ruleConflict`: regras do mesmo evento que escrevem valores diferentes.
- [x] `triggerCycle`: regras que se disparam em ciclo.
- [x] `deadBranch` e `deadRule`: propagação de constantes, que esquece o estado da casa em cada `wait` (consequência de S3).
- [x] `deadStore` e `unusedVariable`: variável local escrita e nunca lida.
- [x] `stateOverride`: regras de eventos diferentes que se anulam.
- [x] `testes/test_analises.py`, a ler o `// expect:` de `examples/warnings/`.

**Pronto quando:** cada aviso implementado é encontrado no seu exemplo, e `03_full.domo` dá os avisos previstos em AVISOS.md.

### 3. Interpretador e simplificador (até 7 jan)

- [x] `domo/interp.py`: recebe um programa e uma sequência de eventos, devolve o estado da casa e as notificações.
- [x] `domo/transform.py`: dobragem de constantes, ramos mortos, escritas mortas, regras que nunca disparam.
- [x] Testes: original e simplificado comportam-se da mesma forma nas mesmas sequências de eventos, e simplificar duas vezes dá o mesmo que uma.

**Pronto quando:** a equivalência passa em todos os exemplos e em sequências de eventos aleatórias.

### 4. Ferramenta (até 9 jan)

- [x] `python -m domo {check,ast,format,cfg,graph,analyze,transform,simulate,report}`.
- [x] Relatório HTML com grafos e avisos, para a demo.
- [x] README atualizado e instalação testada de raiz.

### 5. Relatório e apresentação (até 13 jan)

- [ ] Escrever o relatório em Markdown, a cobrir as duas partes, a partir do README, de DECISOES.md e dos capítulos em `docs/`. Se aparecer o texto entregue na Parte I, aproveita-se.
- [ ] Slides e ensaio da demo.

O dia 14 fica só para a entrega.

## Falhas corrigidas

Encontradas e corrigidas a 27 de dezembro, antes das análises, que herdariam o erro. Cada uma tem testes em `testes/test_ir.py`.

**Escritas de uma cena ignoradas.** A última leitura devia ver o 0 da cena, mas as cadeias definição-uso ligavam-na ao 80:

```
scene escuro { lamp.brightness = 0; }
rule r on at 08:00 {
  lamp.brightness = 80;
  activate escuro;
  if lamp.brightness > 50 { notify "claro"; }
}
```

**Escritas em variáveis globais ignoradas.** O grafo de interação não listava `sair` como escritora de `away`, e o aviso `deadRule` diria, sem razão, que o alarme nunca dispara:

```
var away : bool = false;
rule sair on at 09:00 { away = true; }
rule alarme on signal door.opened when away { notify "Porta aberta"; }
```

## Fora do plano

Só se sobrar tempo: os outros avisos do catálogo, expandir cenas e desenrolar ciclos, tradução para Home Assistant, extensão VS Code.
