"""Fase 3: o simulador segue a semântica de execução decidida (docs/DECISOES.md, S1 a S10)."""
from domo.builder import load
from domo.interp import ScenarioError, simulate

from .comum import EXEMPLOS, Relatorio, exemplo, prog

CASA = "device d : dimmer; device e : dimmer; device p : motion_sensor; device s : blind; device t : thermostat; "
SINAL = "08:00 signal p.motion_detected\n"


def r(corpo, nome="R", extra="", guarda=""):
    return f"rule {nome} {extra} on signal p.motion_detected {guarda} {{ {corpo} }} "


# (nome, declarações, cenário, registo esperado sem os acontecimentos exteriores)
CASOS = [
    ("S1: a prioridade mais alta escreve no fim", r("d.brightness = 1;", "A", "priority 2") + r("d.brightness = 2;", "B", "priority 1"),
     SINAL, ["d.brightness = 2", "d.brightness = 1"]),
    ("S1: sem priority vale 0", r("d.brightness = 1;", "A", "priority 1") + r("d.brightness = 2;", "B"),
     SINAL, ["d.brightness = 2", "d.brightness = 1"]),
    ("S2: change só dispara se o valor mudar", r("d.brightness = 5; d.brightness = 5;") + 'rule C on change d.brightness { notify "mudou"; }',
     SINAL, ["d.brightness = 5", "d.brightness = 5  (já estava)", 'notify "mudou"']),
    ("S3: wait só para a regra que o chamou", r('wait 5 min; notify "fim";') + 'rule B on at 08:02 { notify "meio"; }',
     SINAL + "09:00 end", ['notify "meio"', 'notify "fim"']),
    ("S3: o evento repetido começa outra execução", r('notify "a"; wait 5 min; notify "b";'),
     SINAL + "08:01 signal p.motion_detected\n09:00 end", ['notify "a"', 'notify "a"', 'notify "b"', 'notify "b"']),
    ("S3: variáveis locais são de cada execução", "var n : int = 0; " + r("var x : int = n; n = n + 1; wait 5 min; d.brightness = x;"),
     SINAL + "08:01 signal p.motion_detected\n09:00 end", ["d.brightness = 0  (já estava)", "d.brightness = 1"]),
    ("S4: fade_to não liga a luz", r('d.fade_to(60); if d.power { notify "ligada"; } else { notify "apagada"; }'),
     SINAL, ["d.brightness = 60", 'notify "apagada"']),
    ("S5: repeat negativo não faz nada", r('repeat -2 times { notify "x"; } notify "fim";'), SINAL, ['notify "fim"']),
    ("S5: o número de voltas é avaliado uma vez", r('var n : int = 2; repeat n times { n = 5; notify "x"; }'), SINAL, ['notify "x"'] * 2),
    ("S6: guardas avaliadas no momento do evento", r("d.turn_on();", "A") + r('notify "B";', "B", guarda="when not d.power"),
     SINAL, ["d.power = true", 'notify "B"']),
    ("S7: a regra on change espera que a atual acabe", r('d.turn_on(); notify "fim de R";') + 'rule C on change d.power { notify "C"; }',
     SINAL, ["d.power = true", 'notify "fim de R"', 'notify "C"']),
    ("S7: ou que chegue a um wait", r('d.turn_on(); wait 1 min; notify "fim de R";') + 'rule C on change d.power { notify "C"; }',
     SINAL + "09:00 end", ["d.power = true", 'notify "C"', 'notify "fim de R"']),
    ("S8: divisão por zero para só essa regra", "var z : int = 0; " + r('notify "a"; d.brightness = 1 / z; notify "b";', "A") + r('notify "B";', "B"),
     SINAL, ['notify "a"', "erro: divisão por zero", 'notify "B"']),
    ("S8: valor fora do intervalo não é escrito", r("d.brightness = 90; d.brightness = d.brightness + 20; d.turn_on();"),
     SINAL, ["d.brightness = 90", "erro: 'brightness' aceita valores de 0 a 100, mas recebeu 110"]),
    ("S8: erro numa cena para a regra que a ativou", "var z : int = 0; scene c { d.brightness = 1 / z; } " + r('activate c; notify "x";'),
     SINAL, ["erro: divisão por zero"]),
    ("S9: a divisão inteira arredonda para zero", "var a : int = -7; " + r("s.position = a / 2 + 10; s.position = a % 2 + 10;"),
     SINAL, ["s.position = 7", "s.position = 9"]),
    ("S10: and e or só avaliam o lado direito se for preciso",
     "var z : int = 0; " + r('if z != 0 and 10 / z > 1 { notify "x"; } if z == 0 or 10 / z > 1 { notify "y"; }'), SINAL, ['notify "y"']),
    ("int passa a real", r("t.target_temp = 21;"), SINAL, ["t.target_temp = 21.0"]),
    ("for percorre o grupo por ordem", "group g = [e, d]; " + r("for l in g { l.toggle(); }"), SINAL, ["e.power = true", "d.power = true"]),
    ("every e at pelo relógio", 'rule A on every 20 min { notify "e"; } rule B on at 00:30 { notify "a"; }', "01:00 end",
     ['notify "e"', 'notify "a"', 'notify "e"', 'notify "e"']),
    ("a hora menor passa para o dia seguinte", 'rule B on at 07:00 { notify "a"; }', "08:00 signal p.motion_cleared\n07:30 end", ['notify "a"'] * 2),
]

CENARIOS_MAUS = [("dispositivo que não existe", "08:00 signal x.motion_detected"), ("evento que não existe", "08:00 signal p.opened"),
                 ("propriedade que não existe", "08:00 set d.locked = true"), ("valor do tipo errado", "08:00 set d.brightness = 1.5"),
                 ("valor fora do intervalo", "08:00 set d.brightness = 101"), ("hora impossível", "25:00 end")]


def registo(src, cenario, **opcoes):
    f = load(src)
    if not f.ok:
        return [f.syntax_error or str(f.errors)]
    return [x.text for x in simulate(f.program, cenario, **opcoes).log if x.unit]


def correr(rel: Relatorio):
    rel.secao("Simulador")
    for nome, decls, cenario, esperado in CASOS:
        obtido = registo(prog(CASA + decls), cenario)
        rel.verifica(obtido == esperado, nome, f"obtido: {obtido}")

    p = load(prog(CASA)).program
    for nome, cenario in CENARIOS_MAUS:
        try:
            simulate(p, cenario)
            rel.verifica(False, f"cenário rejeitado: {nome}")
        except ScenarioError:
            rel.verifica(True, f"cenário rejeitado: {nome}")

    conflito = exemplo("warnings/10_ruleConflict.domo")
    finais = {registo(conflito, "08:00 signal Sala.pir.motion_detected", reverse_ties=i)[-1] for i in (False, True)}
    rel.verifica(len(finais) == 2, "ruleConflict confirmado: o estado final depende da ordem dos empates", finais)
    ciclo = registo(exemplo("warnings/11_triggerCycle.domo"), "08:00 set Sala.lamp.brightness = 80\n")
    rel.verifica("ciclo de regras" not in " ".join(ciclo) and len(ciclo) > 900, "triggerCycle confirmado: as regras não param", ciclo[:4])

    cenario = (EXEMPLOS / "cenarios" / "dia_03_full.txt").read_text(encoding="utf-8")
    dia = registo(exemplo("valid/03_full.domo"), cenario)
    rel.verifica("notify \"Porta aberta com a casa vazia\"" not in dia, "deadRule confirmado: o alarme de 03_full não toca")
    temps = [x for x in dia if x.startswith("Floor1.Living.heater.target_temp")]
    rel.verifica(temps[-2:] == ["Floor1.Living.heater.target_temp = 20.0", "Floor1.Living.heater.target_temp = 22.5"],
                 "stateOverride confirmado: keep_warm desfaz o modo eco", temps)
