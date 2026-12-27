"""Propagação de constantes: que valores se conhecem antes de a casa correr.

Para cada nó do CFG calcula as localizações com valor conhecido. Reticulado de cada uma:
inalcançável < constante < desconhecido. É uma propagação condicional: quando a condição de
um if é constante, só o ramo possível é seguido, e o outro fica inalcançável.

O que se conhece à partida (`fixed`): as constantes, e as variáveis globais que nenhuma
regra ou cena escreve, porque valem sempre o valor inicial.

Pressupostos (docs/DECISOES.md):
- ao entrar numa regra ou cena, o resto do estado da casa é desconhecido;
- entre dois `wait` a execução não é interrompida (S7);
- durante um `wait` outras regras podem mudar tudo menos as variáveis locais (S3), por isso
  esses valores esquecem-se. O mesmo ao ativar uma cena que tenha um `wait`;
- `now` é sempre desconhecido.
"""
from typing import Dict, List, Optional

from . import ast as A
from .cfg import CFG, CFGNode, ProgramCFG
from .dataflow import Analysis, solve
from .locations import Loc, Locator
from .semantic import DEVICE_CATALOG

UNKNOWN = None
Env = Dict[Loc, object]          # só as localizações com valor conhecido


def apply(op: str, a, b):
    """Resultado de a op b, ou UNKNOWN se não estiver definido (divisão por zero, divisão
    inteira com negativos), com as mesmas regras de SemanticAnalyzer.const_value."""
    if op == "==": return a == b
    if op == "!=": return a != b
    if op == "<": return a < b
    if op == "<=": return a <= b
    if op == ">": return a > b
    if op == ">=": return a >= b
    try:
        if op == "+": return a + b
        if op == "-": return a - b
        if op == "*": return a * b
        if b == 0:
            return UNKNOWN
        if isinstance(a, int) and isinstance(b, int):
            if a < 0 or b < 0:
                return UNKNOWN
            return a // b if op == "/" else a % b
        return a / b if op == "/" else UNKNOWN
    except OverflowError:
        return UNKNOWN


def coerce(value, type_name: Optional[str]):
    """Aplica int → real, a única coerção do Domo."""
    return float(value) if type_name == "real" and value is not UNKNOWN else value


class Constants:
    """Constantes de um programa. values(unidade) dá o que se conhece antes de cada nó."""

    def __init__(self, program: A.Program, pcfg: ProgramCFG):
        self.pcfg = pcfg
        self.locator = Locator(program)
        written = {loc for c in pcfg.units.values() for n in c.nodes.values() if n.kind != "call" for loc in n.defs}
        self._inits = {d.sym: d for d in program.walk()
                       if isinstance(d, A.VarDecl) and d.sym and not Loc(d.sym).is_local
                       and (d.const or Loc(d.sym) not in written)}
        self.fixed: Dict[object, object] = {}
        for sym in self._inits:
            self._fixed(sym)
        self._facts = {}
        self._waits: Dict[str, bool] = {}

    def _fixed(self, sym):
        if sym not in self.fixed:
            self.fixed[sym] = UNKNOWN            # corta ciclos (já são erro semântico)
            d = self._inits[sym]
            self.fixed[sym] = coerce(self.evaluate(d.init, {}), d.var_type)
        return self.fixed[sym]

    def has_wait(self, cfg: CFG) -> bool:
        """A unidade pode esperar, diretamente ou numa cena que ativa?"""
        if cfg.name not in self._waits:
            self._waits[cfg.name] = False        # corta ciclos
            self._waits[cfg.name] = any(
                n.kind == "wait" or n.kind == "call" and self.has_wait(self.pcfg.by_symbol[n.callee])
                for n in cfg.nodes.values())
        return self._waits[cfg.name]

    # ------------------------------------------------------------ expressões

    def evaluate(self, e: A.Expr, env: Env):
        """Valor de e, ou UNKNOWN."""
        if isinstance(e, (A.IntLit, A.RealLit, A.StrLit, A.BoolLit)):
            return e.value
        if isinstance(e, A.TimeLit):
            return e.minutes
        if isinstance(e, A.Ref):
            if e.symbol in self._inits:
                return self._fixed(e.symbol)
            if e.kind != "property":
                return env.get(Loc(e.symbol), UNKNOWN)
            values = [env.get(Loc(d, e.member), UNKNOWN) for d in self.locator.devices(e.symbol)[0]]
            return values[0] if all(v == values[0] for v in values) else UNKNOWN
        if isinstance(e, A.Unary):
            v = self.evaluate(e.operand, env)
            return UNKNOWN if v is UNKNOWN else (not v if e.op == "not" else -v)
        if isinstance(e, A.Binary):
            a, b = self.evaluate(e.left, env), self.evaluate(e.right, env)
            if e.op in ("and", "or"):
                absorbing = e.op == "or"         # true absorve em or, false em and
                if a is absorbing or b is absorbing:
                    return absorbing
                return UNKNOWN if a is UNKNOWN or b is UNKNOWN else not absorbing
            return UNKNOWN if a is UNKNOWN or b is UNKNOWN else apply(e.op, a, b)
        return UNKNOWN                           # now

    def written_value(self, node: CFGNode, loc: Loc, env: Env):
        """Valor que o nó (atribuição, declaração ou comando) escreve em loc."""
        s = node.ast
        if isinstance(s, A.VarDecl):
            return coerce(self.evaluate(s.init, env), s.var_type)
        if isinstance(s, A.Assign):
            return coerce(self.evaluate(s.value, env), s.target.res.type_name)
        effect = DEVICE_CATALOG[loc.symbol.type_name]["effects"][s.target.member][loc.member]
        if effect == "toggle":
            old = env.get(loc, UNKNOWN)
            return UNKNOWN if old is UNKNOWN else not old
        return self.evaluate(s.args[0], env) if effect == "arg" else effect

    def condition(self, node: CFGNode, env: Env):
        """Valor da condição de um nó de decisão. O teste de um repeat só se conhece se
        não houver nenhuma volta."""
        if node.kind == "guard":
            return self.evaluate(node.ast, env)
        if node.kind == "branch":
            return self.evaluate(node.ast.cond, env)
        if node.kind == "loop_test" and isinstance(node.ast, A.Repeat):
            count = self.evaluate(node.ast.count, env)
            return False if count is not UNKNOWN and count <= 0 else UNKNOWN
        return UNKNOWN

    # ------------------------------------------------------------ resultado

    def values(self, unit: str) -> Dict[int, Optional[Env]]:
        """Nó -> valores conhecidos antes de ele correr; None se o nó nunca corre."""
        if unit not in self._facts:
            self._facts[unit] = solve(self.pcfg.units[unit], ConstantPropagation(self))[0]
        return self._facts[unit]


class ConstantPropagation(Analysis[Optional[Env]]):
    """Facto: as localizações com valor conhecido; None num nó inalcançável."""

    def __init__(self, constants: Constants):
        self.c = constants

    def boundary(self, cfg):
        return {}

    def bottom(self, cfg):
        return None

    def join(self, facts: List[Optional[Env]]):
        reached = [f for f in facts if f is not None]
        if not reached:
            return None
        return {l: v for l, v in reached[0].items() if all(l in f and f[l] == v for f in reached[1:])}

    def transfer(self, node, env):
        if env is None:
            return None
        if node.kind == "wait" or node.kind == "call" and self.c.has_wait(self.c.pcfg.by_symbol[node.callee]):
            return {l: v for l, v in env.items() if l.is_local}
        if not node.defs:
            return env
        out = {l: v for l, v in env.items() if l not in node.defs}
        if node.kind == "call":
            return out
        for loc in node.defs:
            v = self.c.written_value(node, loc, env)
            # uma escrita fraca pode não acontecer: só se conhece o valor se já lá estava
            if v is not UNKNOWN and (loc in node.kills or loc in env and env[loc] == v):
                out[loc] = v
        return out

    def edge(self, node, label, env):
        if env is None or label not in ("V", "F"):
            return env
        cond = self.c.condition(node, env)
        return env if cond is UNKNOWN or cond == (label == "V") else None
