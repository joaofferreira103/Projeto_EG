"""Programas e cenários aleatórios, para comparar o original com o simplificado."""
import random

GLOBAIS = {"gi": "int", "gj": "int", "gr": "real", "gb": "bool", "fixo": "bool", "limite": "int", "quieto": "int"}
CONST = {"limite"}
NUNCA_ESCRITAS = {"fixo", "quieto"}
LEITURAS = {"int": ["d.brightness", "e.brightness", "s.position"], "bool": ["d.power", "e.power", "k.locked", "p.active"],
            "real": ["t.current_temp", "t.target_temp"]}


class Gerador:
    def __init__(self, seed):
        self.rng = random.Random(seed)
        self.n = 0

    def expr(self, tipo, prof, vars_):
        rng = self.rng
        nomes = [n for n, t in vars_.items() if t == tipo]
        if prof == 0 or rng.random() < 0.25:
            opcoes = [{"int": lambda: str(rng.choice([0, 0, 1, 2, 3, 10, 60, 99])), "bool": lambda: rng.choice(["true", "false"]),
                       "real": lambda: rng.choice(["0.0", "0.5", "21.5"])}[tipo]]
            if nomes:
                opcoes += [lambda: rng.choice(nomes)] * 3
            opcoes.append(lambda: rng.choice(LEITURAS[tipo]))
            return rng.choice(opcoes)()
        sub = lambda t: self.expr(t, prof - 1, vars_)
        if tipo == "bool":
            f = rng.randrange(5)
            if f == 0: return f"not ({sub('bool')})"
            if f == 1: return f"(({sub('bool')}) {rng.choice(['and', 'or'])} ({sub('bool')}))"
            if f == 2: return f"(now {rng.choice(['<', '>='])} {rng.randrange(24):02d}:30)"
            t = rng.choice(["int", "int", "real"])
            return f"(({sub(t)}) {rng.choice(['==', '!=', '<', '<=', '>', '>='])} ({sub(t)}))"
        if tipo == "int" and rng.random() < 0.3:
            return f"(({sub('int')}) {rng.choice(['/', '%'])} ({sub('int')}))"
        if rng.random() < 0.15:
            return f"(-({sub(tipo)}))"
        if rng.random() < 0.2:
            return f"(({sub(tipo)}) * {rng.choice([0, 1, 2])})"        # sem x * x, para os números não crescerem
        return f"(({sub(tipo)}) {rng.choice('+-')} ({sub(rng.choice([tipo, 'int']) if tipo == 'real' else tipo)}))"

    def percentagem(self, vars_):
        """Valor para brightness/position: quase sempre dentro do intervalo."""
        return self.expr("int", 2, vars_) if self.rng.random() < 0.4 else str(self.rng.choice([0, 10, 50, 100]))

    def bloco(self, prof, vars_, cenas, em_for=False):
        vars_ = dict(vars_)
        return "{ " + " ".join(self.instr(prof, vars_, cenas, em_for) for _ in range(self.rng.randint(0, 4))) + " }"

    def instr(self, prof, vars_, cenas, em_for):
        rng, f = self.rng, self.rng.randrange(15)
        if f <= 1:
            self.n += 1
            nome, t = (rng.choice(["x", "y"]) if rng.random() < 0.3 else f"v{self.n}"), rng.choice(["int", "bool", "real"])
            texto = f"{rng.choice(['var', 'var', 'const'])} {nome} : {t} = {self.expr(t, 2, vars_)};"
            vars_[nome] = t
            if texto.startswith("const"):
                self.consts.add(nome)
            return texto
        if f <= 4:
            alvos = [n for n in vars_ if n not in self.consts and n not in CONST | NUNCA_ESCRITAS]
            n = rng.choice(alvos)
            return f"{n} = {self.expr(vars_[n], 2, vars_)};"
        if f == 5: return f"{rng.choice(['d.brightness', 'e.brightness', 's.position'])} = {self.percentagem(vars_)};"
        if f == 6:
            alvo = "l" if em_for and rng.random() < 0.6 else rng.choice("de")
            return f"{alvo}.{rng.choice(['turn_on()', 'turn_off()', 'toggle()', f'fade_to({self.percentagem(vars_)})'])};"
        if f == 7: return rng.choice(["k.lock();", "k.unlock();", f"t.target_temp = {self.expr('real', 2, vars_)};"])
        if f == 8: return f'notify "n{rng.randrange(5)}";'
        if f == 9: return f"wait {rng.choice([10, 60, 400])} sec;"
        if f in (10, 13, 14) and cenas: return f"activate {rng.choice(cenas)};"
        if prof == 0: return 'notify "fundo";'
        if f == 11:
            if rng.random() < 0.5 and not em_for:
                return f"for l in g {self.bloco(prof - 1, vars_, cenas, True)}"
            voltas = str(rng.randint(-1, 3)) if rng.random() < 0.5 else f"({self.expr('int', 1, vars_)}) % 4"
            return f"repeat {voltas} times {self.bloco(prof - 1, vars_, cenas, em_for)}"
        texto = f"if {self.expr('bool', 2, vars_)} {self.bloco(prof - 1, vars_, cenas, em_for)}"
        if rng.random() < 0.3: texto += f" else if {self.expr('bool', 2, vars_)} {self.bloco(prof - 1, vars_, cenas, em_for)}"
        if rng.random() < 0.5: texto += f" else {self.bloco(prof - 1, vars_, cenas, em_for)}"
        return texto

    def programa(self):
        rng, self.consts = self.rng, set()
        out = ["device d : dimmer; device e : dimmer; device p : motion_sensor; device s : blind;",
               "device t : thermostat; device k : door_lock; group g = [d, e];"]
        for n, t in GLOBAIS.items():
            valor = {"int": rng.choice(["0", "1", "7"]), "bool": rng.choice(["true", "false"]), "real": "1.5"}[t]
            out.append(f"{'const' if n in CONST else 'var'} {n} : {t} = {valor};")
        cenas = []
        for i in range(rng.randint(0, 3)):
            out.append(f"scene c{i} {self.bloco(1, GLOBAIS, cenas)}")
            cenas.append(f"c{i}")
        eventos = ["signal p.motion_detected", "signal p.motion_detected", "signal k.opened", "at 08:00", "every 10 min",
                   "change d.power", "change t.current_temp", "change s.position"]
        for i in range(rng.randint(1, 4)):
            prio = f"priority {rng.randint(0, 2)} " if rng.random() < 0.4 else ""
            guarda = f"when {self.expr('bool', 2, GLOBAIS)} " if rng.random() < 0.5 else ""
            out.append(f"rule r{i} {prio}on {rng.choice(eventos)} {guarda}{self.bloco(2, GLOBAIS, cenas)}")
        return 'home "aleatória" { ' + "\n".join(out) + " }"

    def cenario(self):
        rng, linhas = self.rng, []
        for minuto in sorted(rng.sample(range(7 * 60, 10 * 60), 8)):
            linhas.append(f"{minuto // 60:02d}:{minuto % 60:02d} " + rng.choice([
                "signal p.motion_detected", "signal p.motion_detected", "signal k.opened", f"set d.power = {rng.choice(['true', 'false'])}",
                f"set t.current_temp = {rng.choice(['18.0', '20.5', '25.0'])}", f"set s.position = {rng.randrange(101)}",
                f"set d.brightness = {rng.randrange(101)}"]))
        return "\n".join(linhas + ["10:30 end"])
