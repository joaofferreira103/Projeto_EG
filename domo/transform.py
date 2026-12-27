"""Simplificador Domo → Domo: o mesmo comportamento com menos código.

Cada passagem usa a propagação de constantes e as variáveis vivas para:
- calcular expressões de valor conhecido (as referências simples a constantes ficam, pelo nome);
- simplificar `and`, `or` e `not` com um lado conhecido;
- tirar guardas sempre verdadeiras e regras cuja guarda é sempre falsa;
- substituir um if de condição conhecida pelo ramo que corre, e tirar ciclos sem voltas ou vazios;
- tirar escritas inúteis em variáveis locais e variáveis que ninguém usa.

Repete até nada mudar, porque uma simplificação abre caminho a outras.

O que nunca faz:
- tirar ou trocar escritas em dispositivos: podem disparar `on change` e veem-se na casa;
- tirar uma expressão que possa falhar (divisão por zero), porque o erro para a regra;
- criar um erro de compilação: `x / passos` com passos = 0 não passa a `x / 0`, e o valor
  de uma const local fica como está.

Os comentários perdem-se, porque o AST não os guarda.

Uso: python -m domo.transform ficheiro.domo [--diff] [-o saida]
"""
from dataclasses import replace
from typing import List, Optional

from . import ast as A
from .analyses import LiveLocals, local_reads
from .cfg import build_cfgs
from .constants import UNKNOWN, Constants
from .dataflow import solve
from .locations import Loc
from .pretty import pretty, real, string
from .semantic import DEVICE_CATALOG


def literal(value, type_name: Optional[str]) -> Optional[A.Expr]:
    """Expressão que escreve value, ou None se o Domo não o consegue escrever exatamente."""
    if isinstance(value, bool):
        return A.BoolLit(value, type="bool")
    if type_name == "time":
        return A.TimeLit(*divmod(value, 60), type="time")
    if isinstance(value, str):
        return A.StrLit(value, type="string")
    if value < 0:
        inner = literal(-value, type_name)
        return inner and A.Unary("-", inner, type=type_name)
    if isinstance(value, float):
        try:
            return A.RealLit(value, type="real") if float(real(value)) == value else None
        except ValueError:                  # infinito, NaN, -0.0
            return None
    return A.IntLit(value, type="int")


def is_literal(e: A.Expr) -> bool:
    return isinstance(e, (A.IntLit, A.RealLit, A.StrLit, A.BoolLit, A.TimeLit)) or \
        isinstance(e, A.Unary) and e.op == "-" and isinstance(e.operand, (A.IntLit, A.RealLit))


def is_bool(e: A.Expr, value: bool) -> bool:
    return isinstance(e, A.BoolLit) and e.value == value


class Pass:
    """Uma passagem sobre um programa sem erros semânticos."""

    def __init__(self, program: A.Program):
        self.program = program
        pcfg = build_cfgs(program)
        self.constants = Constants(program, pcfg)
        self.env, self.dead = {}, set()     # id(nó do AST) -> valores conhecidos; ids das escritas inúteis
        for name, cfg in pcfg.units.items():
            values = self.constants.values(name)
            live = solve(cfg, LiveLocals())[1]
            for n in sorted(cfg.nodes.values(), key=lambda n: n.id):
                if n.ast is None or n.kind == "entry":
                    continue
                self.env.setdefault(id(n.ast), values[n.id])
                if n.kind == "assign" and all(l.is_local and l not in live[n.id] for l in n.defs):
                    self.dead.add(id(n.ast))
        self.unit = None

    # ------------------------------------------------------------ expressões

    def can_fail(self, e: A.Expr, env) -> bool:
        """Avaliar e pode dar um erro de execução?"""
        return any(isinstance(n, A.Binary) and n.op in ("/", "%")
                   and self.constants.evaluate(n.right, env) in (UNKNOWN, 0) for n in A.walk(e))

    def fold(self, e: A.Expr, env) -> A.Expr:
        if is_literal(e) or isinstance(e, A.Now) or isinstance(e, A.Ref) and e.kind == "const":
            return e
        value = self.constants.evaluate(e, env)
        if value is not UNKNOWN and not self.can_fail(e, env):
            new = literal(value, e.type)
            if new is not None:
                return new
        if isinstance(e, A.Unary):
            x = self.fold(e.operand, env)
            if e.op == "not" and isinstance(x, A.Unary) and x.op == "not":
                return x.operand
            return replace(e, operand=x)
        if not isinstance(e, A.Binary):
            return e
        a = self.fold(e.left, env)
        if e.op in ("/", "%") and self.constants.evaluate(e.right, env) == 0:
            return replace(e, left=a)       # não criar uma divisão por zero visível ao compilador
        b = self.fold(e.right, env)
        if e.op in ("and", "or"):
            absorbing = e.op == "or"
            if is_bool(a, absorbing):       # o lado direito nunca se avalia
                return a
            if is_bool(a, not absorbing):
                return b
            if is_bool(b, not absorbing):
                return a
        return replace(e, left=a, right=b)

    def fold_ranged(self, e: A.Expr, env, device_type: str, member: str) -> A.Expr:
        """Como fold, mas deixa como está um valor fora do intervalo: é um erro de execução,
        e escrito como literal passava a erro de compilação."""
        limits = DEVICE_CATALOG[device_type].get("ranges", {}).get(member)
        value = self.constants.evaluate(e, env)
        if limits and value is not UNKNOWN and not limits[0] <= value <= limits[1]:
            return e
        return self.fold(e, env)

    # ------------------------------------------------------------ instruções

    def block(self, b: A.Block) -> A.Block:
        return replace(b, stmts=[new for s in b.stmts for new in self.stmt(s)])

    def stmt(self, s: A.Stmt) -> List[A.Stmt]:
        env = self.env.get(id(s))
        if env is None:                     # nunca corre; quem o contém trata de o tirar
            return [s]
        if isinstance(s, A.VarDecl):
            used = any(isinstance(n, A.Ref) and n.symbol is s.sym for n in A.walk(self.unit))
            if not used and not self.can_fail(s.init, env):
                return []
            # o compilador segue o valor das constantes: calcular o de uma const local podia
            # tornar visível, noutro sítio, uma divisão por zero ou um valor fora do intervalo
            return [s] if s.const else [replace(s, init=self.fold(s.init, env))]
        if isinstance(s, A.Assign):
            if id(s) in self.dead and not self.can_fail(s.value, env):
                return []
            if s.target.kind == "property":
                return [replace(s, value=self.fold_ranged(s.value, env, s.target.symbol.type_name, s.target.member))]
            return [replace(s, value=self.fold(s.value, env))]
        if isinstance(s, A.Command):
            t = s.target
            return [replace(s, args=[self.fold_ranged(a, env, t.symbol.type_name, t.member) for a in s.args])]
        if isinstance(s, A.If):
            return self.if_stmt(s, env)
        if isinstance(s, A.Repeat):
            body, count = self.block(s.body), self.fold(s.count, env)
            value = self.constants.evaluate(s.count, env)
            nothing = not body.stmts or value is not UNKNOWN and value <= 0
            return [] if nothing and not self.can_fail(s.count, env) else [replace(s, count=count, body=body)]
        if isinstance(s, A.For):
            body = self.block(s.body)
            return [replace(s, body=body)] if body.stmts else []
        return [s]

    def if_stmt(self, s: A.If, env) -> List[A.Stmt]:
        cond, then = self.fold(s.cond, env), self.block(s.then)
        orelse = self.stmt(s.orelse) if isinstance(s.orelse, A.If) else \
            self.block(s.orelse).stmts if s.orelse else []
        if is_bool(cond, True) and self.can_splice(then.stmts, s):
            return then.stmts
        if is_bool(cond, False) and self.can_splice(orelse, s):
            return orelse
        if is_bool(cond, True):
            orelse = []
        elif is_bool(cond, False):
            then = replace(then, stmts=[])
        if not then.stmts and not orelse and not self.can_fail(s.cond, env):
            return []
        if len(orelse) == 1 and isinstance(orelse[0], A.If):
            other = orelse[0]
        else:
            other = A.Block(orelse) if orelse else None
        return [replace(s, cond=cond, then=then, orelse=other)]

    def can_splice(self, stmts: List[A.Stmt], container: A.If) -> bool:
        """Pôr stmts no bloco de fora não muda o significado de nenhum nome?"""
        names = {s.name for s in stmts if isinstance(s, A.VarDecl)}
        if not names:
            return True
        inside = {id(n) for n in A.walk(container)}
        outside = [n for n in A.walk(self.unit) if id(n) not in inside]
        used = {n.path[0] for n in outside if isinstance(n, A.Ref)} | \
            {n.name for n in outside if isinstance(n, A.VarDecl)} | {n.var for n in outside if isinstance(n, A.For)}
        return not names & used

    # ------------------------------------------------------------ declarações

    def decls(self, decls: list) -> list:
        out = []
        for d in decls:
            if isinstance(d, A.Zone):
                d = replace(d, decls=self.decls(d.decls))
            elif isinstance(d, A.Scene):
                self.unit = d
                d = replace(d, body=self.block(d.body))
            elif isinstance(d, A.Rule):
                self.unit = d
                guard = None if d.guard is None else self.fold(d.guard, self.env[id(d.guard)])
                if guard is not None and is_bool(guard, False):
                    continue
                if guard is not None and is_bool(guard, True):
                    guard = None
                d = replace(d, guard=guard, body=self.block(d.body))
            elif isinstance(d, A.VarDecl) and d.sym not in self.used:
                continue
            out.append(d)
        return out

    def run(self) -> A.Program:
        self.used = {n.symbol for n in self.program.walk() if isinstance(n, A.Ref)}
        return replace(self.program, decls=self.decls(self.program.decls))


def simplify(program: A.Program) -> A.Program:
    """Versão simplificada de um programa sem erros semânticos."""
    from .builder import load
    while True:
        text = pretty(Pass(program).run())
        result = load(text)
        if not result.ok:                   # nunca deve acontecer: os testes verificam-no
            raise AssertionError("o simplificador gerou um programa inválido:\n" + text)
        if result.program == program:
            return program
        program = result.program


def diff(before: A.Program, after: A.Program) -> str:
    from difflib import unified_diff
    return "".join(unified_diff(pretty(before).splitlines(True), pretty(after).splitlines(True),
                                "original", "simplificado", n=1))


def main(argv=None):
    import argparse
    import sys
    from .builder import load_file
    from .render import emit
    ap = argparse.ArgumentParser(prog="python -m domo transform", description="Simplifica um programa Domo sem mudar o que ele faz.")
    ap.add_argument("ficheiro")
    ap.add_argument("--diff", action="store_true", help="mostra só o que mudou")
    ap.add_argument("-o", "--saida")
    a = ap.parse_args(argv)
    r = load_file(a.ficheiro)
    if not r.ok:
        print(r.syntax_error or "\n".join(map(str, r.errors)), file=sys.stderr)
        return 2 if r.syntax_error else 3
    after = simplify(r.program)
    return emit(diff(r.program, after) if a.diff else pretty(after), a.saida)


if __name__ == "__main__":
    raise SystemExit(main())
