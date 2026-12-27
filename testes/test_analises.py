"""Fase 2: propagação de constantes e avisos."""
from domo.analyses import analyze
from domo.builder import load
from domo.cfg import build_cfgs
from domo.constants import Constants

from .comum import EXEMPLOS, Relatorio, exemplo, prog
from .test_ast import programas_sintaticamente_validos

IMPLEMENTADOS = {"deadBranch", "deadRule", "deadStore", "unusedVariable", "ruleConflict", "triggerCycle",
                 "stateOverride"}

CASA = "device d : dimmer; device e : dimmer; device p : motion_sensor; device s : blind; device t : thermostat; "


def regra(corpo, antes=""):
    return prog(CASA + antes + f" rule R on at 08:00 {{ {corpo} }}")


def duas(a, b, antes=""):
    """Duas regras no mesmo evento; a e b vêm depois do nome (prioridade) e do evento (guarda e corpo)."""
    return prog(CASA + antes + f" rule A {a[0]} on signal p.motion_detected {a[1]} rule B {b[0]} on signal p.motion_detected {b[1]}")


# (nome, programa, códigos esperados): os casos sem avisos mostram que não há falsos alarmes
AVISOS = [
    # propagação de constantes
    ("constante através de variáveis", regra("var x : int = 2; var y : int = x * 3; if y == 6 { d.turn_on(); } else { d.turn_off(); }"),
     ["deadBranch"]),
    ("if com ramos diferentes: valor desconhecido",
     regra("var x : int = 1; if d.power { x = 2; } if x == 1 { d.turn_on(); }"), []),
    ("ramo impossível não estraga a constante",
     regra("var x : int = 1; if false { x = 2; } if x == 2 { d.turn_on(); }"), ["deadBranch", "deadBranch"]),
    ("valor que muda dentro de um repeat",
     regra("var x : int = 0; repeat 3 times { x = x + 1; } if x == 0 { d.turn_on(); }"), []),
    ("propriedade conhecida depois de um comando", regra("d.turn_off(); if d.power { e.turn_on(); }"), ["deadBranch"]),
    ("toggle inverte um valor conhecido", regra("d.turn_off(); d.toggle(); if d.power { e.turn_on(); } else { e.turn_off(); }"),
     ["deadBranch"]),
    ("um wait faz esquecer o estado da casa", regra("d.turn_off(); wait 1 min; if d.power { e.turn_on(); }"), []),
    ("um wait não muda variáveis locais", regra("var x : int = 1; wait 1 min; if x == 2 { d.turn_on(); }"), ["deadBranch"]),
    ("um wait numa cena ativada também faz esquecer",
     regra("d.turn_off(); activate c; if d.power { e.turn_on(); }", "scene c { wait 1 min; }"), []),
    ("uma cena ativada muda o valor", regra("d.turn_off(); activate c; if d.power { e.turn_on(); }", "scene c { d.turn_on(); }"), []),
    ("escrita num for é fraca", regra("d.turn_off(); for l in g { l.turn_on(); } if d.power { e.turn_on(); }", "group g = [d, e];"), []),
    ("divisão por zero não tem valor", regra("var x : int = 0; if 1 / x == 0 { d.turn_on(); }"), []),
    ("repeat de zero voltas", regra("repeat 0 times { d.turn_on(); }"), ["deadBranch"]),
    ("repeat negativo", regra("repeat -2 times { d.turn_on(); }"), ["deadBranch"]),
    ("true or desconhecido", regra("if d.power or true { d.turn_on(); } else { d.turn_off(); }"), ["deadBranch"]),
    # regras que nunca disparam
    ("variável que uma cena escreve", prog(CASA + "var away : bool = false; scene c { away = true; } "
                                           "rule R on signal p.motion_detected when away { d.turn_on(); }"), []),
    ("guarda sempre verdadeira", prog(CASA + "var away : bool = false; rule R on signal p.motion_detected when not away { d.turn_on(); }"), []),
    ("código de uma regra morta não gera outros avisos",
     prog(CASA + "rule R on at 08:00 when false { var x : int = 1; if false { d.turn_on(); } }"), ["deadRule"]),
    # escritas inúteis
    ("inicializador obrigatório", regra("var x : int = 0; if d.power { x = 1; } else { x = 2; } d.brightness = x;"), []),
    ("última escrita nunca lida", regra("var x : int = 5; d.brightness = x; x = 6;"), ["deadStore"]),
    ("lida na volta seguinte", regra("var x : int = 5; repeat 2 times { d.brightness = x; x = 6; }"), []),
    ("escrita em dispositivo ou variável global não é inútil", regra("d.brightness = 1; d.brightness = 2; g = 1; g = 2;", "var g : int = 0;"), []),
    # conflitos
    ("prioridades diferentes", duas(("priority 1", "{ d.turn_on(); }"), ("", "{ d.turn_off(); }")), []),
    ("sem priority é o mesmo que priority 0", duas(("priority 0", "{ d.turn_on(); }"), ("", "{ d.turn_off(); }")), ["ruleConflict"]),
    ("o mesmo valor", duas(("", "{ d.brightness = 5; }"), ("", "{ d.fade_to(2 + 3); }")), []),
    ("só conta o valor final", duas(("", "{ d.turn_on(); d.turn_off(); }"), ("", "{ d.turn_off(); }")), []),
    ("guardas opostas", duas(("", "when d.power { e.turn_on(); }"), ("", "when now > 20:00 and not d.power { e.turn_off(); }")), []),
    ("comparações opostas", duas(("", "when d.brightness > 5 { e.turn_on(); }"), ("", "when d.brightness <= 5 { e.turn_off(); }")), []),
    ("guardas iguais", duas(("", "when d.power { e.turn_on(); }"), ("", "when d.power { e.turn_off(); }")), ["ruleConflict"]),
    ("regra morta não entra em conflitos", duas(("", "when false { d.turn_on(); }"), ("", "{ d.turn_off(); }")), ["deadRule"]),
    ("através de cenas", duas(("", "{ activate c; }"), ("", "{ d.turn_off(); }"), "scene c { d.turn_on(); }"), ["ruleConflict"]),
    ("dois contadores", duas(("", "{ v = v + 1; }"), ("", "{ v = v + 2; }"), "var v : int = 0;"), []),
    # ciclos
    ("cascata sem ciclo", prog(CASA + "rule A on change d.power { s.position = 1; } rule B on change s.position { e.turn_on(); }"), []),
    ("ciclo através de uma cena", prog(CASA + "scene c { d.toggle(); } rule A on change d.power { activate c; }"), ["triggerCycle"]),
    ("ciclo cortado por uma regra morta",
     prog(CASA + "rule A on change d.power { s.position = s.position + 1; } rule B on change s.position when false { d.toggle(); }"),
     ["deadRule"]),
    # regras que se anulam
    ("duas horas marcadas não se anulam", prog(CASA + "rule A on at 08:00 { d.turn_on(); } rule B on at 23:00 { d.turn_off(); }"), []),
    ("cada hora marcada contra a regra do sensor",
     prog(CASA + "rule A on at 23:00 { d.turn_off(); } rule B on signal p.motion_detected { d.turn_on(); }"), ["stateOverride"]),
]

# (código, regra, linha)
AVISOS_03_FULL = [("stateOverride", "Floor1.Living.welcome", 37), ("stateOverride", "Floor1.Living.keep_warm", 50),
                  ("deadRule", "Floor1.Hall.door_alert", 75), ("stateOverride", "Floor2.Bedroom.ventilate", 88)]


def codigos(src):
    r = load(src)
    if not r.ok:
        return [r.syntax_error or str(r.errors)]
    return sorted(w.code for w in analyze(r.program))


def ciclo(src):
    return [w.message for w in analyze(load(src).program) if w.code == "triggerCycle"]


def correr(r: Relatorio):
    r.secao("Análises estáticas")
    por_fazer = []
    for f in sorted((EXEMPLOS / "warnings").glob("*.domo")):
        src = f.read_text(encoding="utf-8")
        esperado = src.split("expect:")[1].split()[0]
        if esperado in IMPLEMENTADOS:
            obtido = codigos(src)
            r.verifica(set(obtido) == {esperado}, f"warnings/{f.name}", f"obtido: {obtido}")
        else:
            por_fazer.append(esperado)
            r.verifica(codigos(src) == [], f"warnings/{f.name}: sem falsos alarmes ({esperado} não implementado)")
    r.nota(f"{len(por_fazer)} avisos do catálogo por implementar")

    for nome, src, esperado in AVISOS:
        obtido = codigos(src)
        r.verifica(obtido == sorted(esperado), nome, f"esperado: {esperado}, obtido: {obtido}")

    obtido = [(w.code, w.unit, w.line) for w in analyze(load(exemplo("valid/03_full.domo")).program)]
    r.verifica(obtido == AVISOS_03_FULL, "avisos de valid/03_full.domo", f"obtido: {obtido}")

    estavel = ciclo(prog(CASA + "rule A on change d.brightness { s.position = 50; } rule B on change s.position { d.brightness = 40; }"))
    oscila = ciclo(exemplo("warnings/11_triggerCycle.domo"))
    r.verifica(len(estavel) == 1 and "Param ao fim" in estavel[0], "ciclo que escreve sempre o mesmo valor estabiliza", estavel)
    r.verifica(len(oscila) == 2 and all("sem parar" in m for m in oscila), "ciclos que não estabilizam", oscila)

    validos = [load(s).program for _, s in programas_sintaticamente_validos() if load(s).ok]
    for p in validos:
        analyze(p)
    r.verifica(True, f"as análises terminam em {len(validos)} programas válidos")
    c = Constants(p := load(exemplo("valid/03_full.domo")).program, build_cfgs(p))
    r.verifica({s.name: v for s, v in c.fixed.items()} == {
        "night_start": 22 * 60 + 30, "morning": 7 * 60, "comfort": 21.5, "night_offset": -1.5, "max_load": 2000.0,
        "away": False}, "valores fixos de 03_full (visits muda, por isso não entra)", c.fixed)
