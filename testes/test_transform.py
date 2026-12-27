"""Fase 3: o simplificador não muda o que a casa faz."""
from domo import ast as A
from domo.builder import load
from domo.cfg import build_cfgs
from domo.constants import Constants
from domo.interp import House, parse_scenario
from domo.locations import Loc
from domo.pretty import pretty
from domo.transform import simplify

from .aleatorio import Gerador
from .comum import EXEMPLOS, Relatorio, exemplo, prog
from .test_ast import programas_sintaticamente_validos

N_ALEATORIOS, N_CENARIOS = 400, 2
CASA = "device d : dimmer; device p : motion_sensor; "


def r(corpo, guarda=""):
    return f"rule R on signal p.motion_detected {guarda} {{ {corpo} }}"


# (nome, declarações, declarações esperadas depois de simplificar)
CASOS = [
    ("constantes calculadas", "const c : int = 10; " + r("d.brightness = c * 2 + 1;"), r("d.brightness = 21;")),
    ("uma constante sozinha mantém o nome", "const c : int = 10; " + r("d.brightness = c;"), None),
    ("variável local que desaparece", r("var x : int = 50; x = 30; d.brightness = x;"), r("d.brightness = 30;")),
    ("if verdadeiro fica com o bloco", r("if 1 < 2 { d.turn_on(); } else { d.turn_off(); }"), r("d.turn_on();")),
    ("if falso fica com o else", r("if 1 > 2 { d.turn_on(); } else { d.turn_off(); }"), r("d.turn_off();")),
    ("else if conhecido", r("if d.power { d.turn_off(); } else if true { d.turn_on(); } else { d.toggle(); }"),
     r("if d.power { d.turn_off(); } else { d.turn_on(); }")),
    ("guarda sempre verdadeira", "var away : bool = false; " + r("d.turn_on();", "when not away and d.power"), r("d.turn_on();", "when d.power")),
    ("regra que nunca corre", "var away : bool = false; " + r("d.turn_on();", "when away"), ""),
    ("repeat sem voltas e ciclos vazios", "group g = [d]; " + r("repeat 0 times { d.toggle(); } for l in g { } d.turn_on();"),
     "group g = [d]; " + r("d.turn_on();")),
    ("dupla negação", r("if not not d.power { d.toggle(); }"), r("if d.power { d.toggle(); }")),
    # o que não pode mudar
    ("escritas repetidas num dispositivo ficam", r("d.brightness = 1; d.brightness = 2;"), None),
    ("um erro de execução fica", "var z : int = 0; " + r("d.brightness = 1 / z; d.turn_on();"), None),
    ("um erro numa variável que ninguém lê fica", "var z : int = 0; " + r("var x : int = 1 / z; d.turn_on();"), None),
    ("um erro numa condição de if vazio fica", "var z : int = 0; " + r("if 1 / z > 0 { }"), None),
    ("um valor fora do intervalo fica", r("var x : int = 150; d.brightness = x;"), None),
    ("um wait impede a substituição", r("d.turn_off(); wait 1 min; if d.power { d.toggle(); }"), None),
    ("uma const local não passa a ser visível ao compilador",
     "var q : int = 7; " + r("const v : int = q - q; d.brightness = 1 / v;"), None),
    ("nomes iguais em blocos diferentes", r("if true { var x : int = d.brightness; d.brightness = x; } var x : int = d.brightness; d.brightness = x;"), None),
]


def comparar(original, simples, cenario):
    """None se as duas casas fizerem o mesmo; senão, a primeira diferença."""
    casas = []
    for p in (original, simples):
        casa = House(p)
        casa.run(*parse_scenario(cenario, casa))
        casas.append(casa)
    a, b = casas
    if a.log != b.log:
        return next(((x, y) for x, y in zip(a.log, b.log) if x != y), "registos de tamanho diferente")
    ea, eb = ({str(l): v for l, v in c.state.items()} for c in casas)
    return None if all(ea[l] == v for l, v in eb.items()) else "estado final diferente"


def constantes_erradas(program, cenario):
    """Corre o programa e confirma, antes de cada instrução, os valores que a propagação de
    constantes garante. Devolve o número de confirmações e a primeira falha."""
    pcfg = build_cfgs(program)
    c = Constants(program, pcfg)
    env = {}
    for nome, cfg in pcfg.units.items():
        for n in sorted(cfg.nodes.values(), key=lambda n: n.id):
            if n.ast is not None:
                env.setdefault(id(n.ast), c.values(nome)[n.id])
    contas, falhas = [0], []

    def observa(s, ex):
        conhecidos = env[id(s)]
        if conhecidos is None:
            falhas.append(f"linha {s.line} correu e era inalcançável")
            return
        for loc, v in conhecidos.items():
            real = ex.house.state[loc] if loc in ex.house.state else ex.locals[loc.symbol]
            contas[0] += 1
            if real != v:
                falhas.append(f"linha {s.line}: {loc} vale {real}, previsto {v}")
        for sym, v in c.fixed.items():
            if v is not None and ex.house.state[Loc(sym)] != v:
                falhas.append(f"{sym.name} não é fixo")
    casa = House(program, observer=observa)
    casa.run(*parse_scenario(cenario, casa))
    return contas[0], falhas[:1]


def corpos(p):
    """As regras e cenas, sem contar com as variáveis globais que desaparecem por não serem usadas."""
    return [n for n in p.walk() if isinstance(n, (A.Rule, A.Scene))]


def correr(rel: Relatorio):
    rel.secao("Simplificador")
    for nome, antes, depois in CASOS:
        original = load(prog(CASA + antes))
        esperado = load(prog(CASA + (antes if depois is None else depois)))
        if not (original.ok and esperado.ok):
            rel.verifica(False, nome, original.errors or esperado.errors or "sintaxe")
            continue
        obtido = simplify(original.program)
        rel.verifica(obtido == esperado.program, nome, pretty(obtido))

    validos = [load(s).program for _, s in programas_sintaticamente_validos() if load(s).ok]
    validos += [load(f.read_text(encoding="utf-8")).program for f in sorted((EXEMPLOS / "warnings").glob("*.domo"))]
    falhas = [p.name for p in validos if simplify(simplify(p)) != simplify(p)]
    rel.verifica(not falhas, f"simplificar duas vezes dá o mesmo que uma: {len(validos)} programas dos exemplos e testes", falhas)

    full = load(exemplo("valid/03_full.domo")).program
    dia = (EXEMPLOS / "cenarios" / "dia_03_full.txt").read_text(encoding="utf-8")
    rel.verifica(comparar(full, simplify(full), dia) is None, "03_full: o dia simulado é igual antes e depois")

    diferentes, instaveis, constantes, mudaram, contas, linhas, erros = [], [], [], 0, 0, 0, 0
    for seed in range(N_ALEATORIOS):
        g = Gerador(seed)
        while not (f := load(g.programa())).ok:         # ex.: uma divisão por zero visível ao compilador
            pass
        simples = simplify(f.program)
        mudaram += corpos(simples) != corpos(f.program)
        if simplify(simples) != simples:
            instaveis.append(seed)
        for _ in range(N_CENARIOS):
            cenario = g.cenario()
            d = comparar(f.program, simples, cenario)
            if d:
                diferentes.append((seed, d))
            n, falha = constantes_erradas(f.program, cenario)
            contas += n
            constantes += [(seed, x) for x in falha]
            casa = House(f.program)
            log = casa.run(*parse_scenario(cenario, casa))
            linhas += len(log)
            erros += sum(x.kind == "error" for x in log)
    n = N_ALEATORIOS * N_CENARIOS
    rel.verifica(not diferentes, f"mesmo registo e estado final em {n} simulações de {N_ALEATORIOS} programas aleatórios", diferentes[:2])
    rel.verifica(not instaveis, "simplificar duas vezes dá o mesmo que uma: programas aleatórios", instaveis[:5])
    rel.verifica(not constantes, f"propagação de constantes confirmada {contas} vezes no simulador", constantes[:2])
    rel.verifica(mudaram > N_ALEATORIOS / 2 and erros > 50, "os programas aleatórios exercitam o simplificador e os erros", (mudaram, erros))
    rel.nota(f"{mudaram} de {N_ALEATORIOS} programas mudaram ao simplificar; {linhas} linhas de registo comparadas, {erros} erros de execução")
