"""Turn the GLSL ES 3 that HLSLcc wrote for the game into arithmetic other programs can run.

A shader is executed once with symbols instead of numbers. Every component of every output becomes a node of one graph
(constants folded, shared parts kept once, unused parts gone), which is then written out

    as numpy source      python_source(graph, outputs)      the vertex stage, one array element per vertex
    as a node list       node_list(graph, outputs)          the fragment stage, for Blender shader nodes

    program = Program(source, uniforms={"_Color": [1, 1, 1, 1]}, defines={"FRAGMENT"})
    program.outputs["SV_Target0"]      [node, node, node, node]

Uniforms that are given become constants; the rest, and the stage inputs, stay inputs named "name.component"
(matrix rows and arrays: "name[2].x").
"""
import math
import re

SWIZZLE = {c: k for names in ("xyzw", "rgba", "stpq") for k, c in enumerate(names)}
TOKEN = re.compile(r"\s*(?:(0[xX][0-9a-fA-F]+[uU]?|\d+\.?\d*(?:[eE][+-]?\d+)?[uUfF]?|\.\d+(?:[eE][+-]?\d+)?)|([A-Za-z_]\w*)|"
                   r"(<<|>>|<=|>=|==|!=|&&|\|\||\+=|-=|\*=|/=|[-+*/%<>=!?:;,.(){}\[\]&|^~]))")
TYPES = {"float": 1, "int": 1, "uint": 1, "bool": 1, **{f"{p}vec{n}": n for p in ("", "i", "u", "b") for n in (2, 3, 4)}}
PRECISION = {"highp", "mediump", "lowp", "flat", "centroid", "smooth", "const", "invariant", "precise"}
FOLD = {
    "add": lambda a, b: a + b, "sub": lambda a, b: a - b, "mul": lambda a, b: a * b,
    "div": lambda a, b: a / b if b else 0.0, "min": min, "max": max,
    "pow": lambda a, b: max(a, 0.0) ** b if a > 0 or b > 0 else 0.0, "mod": lambda a, b: a % b if b else 0.0,
    "neg": lambda a: -a, "abs": abs, "floor": math.floor, "ceil": math.ceil, "fract": lambda a: a - math.floor(a),
    "sqrt": lambda a: math.sqrt(max(a, 0)), "exp2": lambda a: 2.0 ** min(a, 100), "log2": lambda a: math.log2(max(a, 1e-30)),
    "exp": lambda a: math.exp(min(a, 80)), "log": lambda a: math.log(max(a, 1e-30)),
    "sin": math.sin, "cos": math.cos, "tan": math.tan, "asin": lambda a: math.asin(max(-1, min(1, a))),
    "acos": lambda a: math.acos(max(-1, min(1, a))), "atan": math.atan, "atan2": math.atan2,
    "sign": lambda a: (a > 0) - (a < 0), "round": round, "trunc": math.trunc,
    "lt": lambda a, b: a < b, "le": lambda a, b: a <= b, "eq": lambda a, b: a == b, "ne": lambda a, b: a != b,
    "and": lambda a, b: bool(a) and bool(b), "or": lambda a, b: bool(a) or bool(b), "not": lambda a: not a,
    "select": lambda c, a, b: a if c else b,
}


class Graph:
    """Nodes (op, argument ids or data) by id; the same node is never stored twice."""

    def __init__(self):
        self.nodes, self.ids = [], {}

    def add(self, op, *args):
        key = (op, *args)
        if key not in self.ids:
            self.ids[key] = len(self.nodes)
            self.nodes.append(key)
        return self.ids[key]

    def const(self, value):
        return self.add("const", float(value))

    def value(self, node):
        op, *args = self.nodes[node]
        return args[0] if op == "const" else None

    def op(self, name, *args):
        values = [self.value(a) for a in args]
        if None not in values:
            try:
                return self.const(FOLD[name](*values))
            except (OverflowError, ValueError):
                return self.const(0)
        a, b = (values + [None, None])[:2]
        if name == "mul" and (a == 0 or b == 0):
            return self.const(0)
        if name == "mul" and a == 1 or name == "add" and a == 0:
            return args[1]
        if name in ("mul", "div") and b == 1 or name in ("add", "sub") and b == 0:
            return args[0]
        if name == "neg" and self.nodes[args[0]][0] == "neg":
            return self.nodes[args[0]][1]
        if name == "add" and self.nodes[args[1]][0] == "neg":
            return self.op("sub", args[0], self.nodes[args[1]][1])
        if name == "select":
            if a is not None:
                return args[1] if a else args[2]
            if args[1] == args[2]:
                return args[1]
        if name in ("min", "max", "and", "or") and args[0] == args[1]:
            return args[0]
        return self.add(name, *args)

    def reachable(self, outputs):
        """Ids needed for the outputs, arguments before their users."""
        order, seen, stack = [], set(), [(n, False) for n in reversed(outputs)]
        while stack:
            node, done = stack.pop()
            if done:
                order.append(node)
            elif node not in seen:
                seen.add(node)
                stack.append((node, True))
                stack.extend((a, False) for a in self.arguments(node))
        return order

    def arguments(self, node):
        op, *args = self.nodes[node]
        if op in ("const", "input"):
            return []
        return args[1:3] if op == "tex" else args        # tex: sampler, u, v, component


def preprocess(source, defines):
    known = {"HLSLCC_ENABLE_UNIFORM_BUFFERS": 1, "UNITY_SUPPORTS_UNIFORM_LOCATION": 1, "__VERSION__": 300,
             **{d: 1 for d in defines}}
    out, active = [], [True]

    def test(text):
        text = re.sub(r"defined\s*\(?\s*(\w+)\s*\)?", lambda m: str(int(m[1] in known)), text)
        text = re.sub(r"[A-Za-z_]\w*", lambda m: str(known.get(m[0], 0)), text)
        text = text.replace("&&", " and ").replace("||", " or ").replace("!", " not ").replace(" not =", "!=")
        return bool(eval(text, {"__builtins__": {}}))    # digits and operators only: every name is replaced above
    for line in source.splitlines():
        found = re.match(r"\s*#\s*(\w+)\s*(.*)", line)
        if not found:
            if all(active):
                out.append(line)
            continue
        word, rest = found[1], found[2].split("//")[0].strip()
        if word in ("ifdef", "ifndef"):
            active.append((rest in known) == (word == "ifdef"))
        elif word == "if":
            active.append(test(rest))
        elif word == "elif":
            active[-1] = not active[-1] and test(rest)
        elif word == "else":
            active[-1] = not active[-1]
        elif word == "endif":
            active.pop()
    return "\n".join(out)


class Program:
    def __init__(self, source, uniforms=None, defines=(), graph=None, inputs=None):
        self.graph = graph or Graph()
        self.uniforms = uniforms or {}
        self.given = inputs or {}                        # input name -> list of nodes (linking two stages)
        text = preprocess(source, defines)
        text = re.sub(r"UNITY_(LOCATION|BINDING)\s*\(\d+\)|layout\s*\([^)]*\)", " ", text)
        text = re.sub(r"\bUNITY_UNIFORM\b", "uniform", text)
        head, body = re.split(r"void\s+main\s*\(\s*(?:void)?\s*\)", text, maxsplit=1)
        self.scope, self.kinds, self.samplers, self.out_names = {}, {}, [], []
        self.integers = set()
        self._declare(head)
        self.tokens = [next(g for g in m.groups() if g) for m in TOKEN.finditer(body)]
        self.at = 0
        self.alive = self.graph.const(1)                 # 0 where a fragment is discarded
        self._block(self.graph.const(1))
        self.outputs = {name: self.scope[name] for name in self.out_names}
        if "gl_Position" in self.scope:
            self.outputs["gl_Position"] = self.scope["gl_Position"]
        if "SV_Target0" in self.outputs and self.graph.value(self.alive) != 1:
            alpha = self.outputs["SV_Target0"]
            self.outputs["SV_Target0"] = alpha
        self.discard = self.graph.op("not", self.alive)

    # --- declarations
    def _declare(self, head):
        head = re.sub(r"uniform\s+(\w+)\s*\{([^}]*)\}\s*\w*\s*;",
                      lambda m: "".join(f"uniform {row.strip()};" for row in m[2].split(";") if row.strip()), head)
        self._component = "xyzw"
        for row in head.split(";"):
            words = [w for w in row.split() if w not in PRECISION]
            if len(words) < 2 or words[0] == "precision":
                continue
            storage = words.pop(0) if words[0] in ("uniform", "in", "out") else None
            if storage == "uniform" and words and words[0] in ("uniform",):
                words.pop(0)
            kind, name = words[0], "".join(words[1:])
            if kind.startswith("sampler"):
                self.samplers.append(name)
                continue
            if kind not in TYPES:
                continue
            found = re.match(r"(\w+)(?:\[(\d+)\])?", name)
            self._variable(found[1], kind, storage, int(found[2]) if found[2] else None)

    def _variable(self, name, kind, storage, count):
        size = TYPES[kind]
        if kind[0] in "iu":
            self.integers.add(name)

        def leaf(label):
            given = self.uniforms.get(label) if storage == "uniform" else self.given.get(label)
            if given is not None:
                values = list(given) if isinstance(given, (list, tuple)) else [given]
                nodes = [v if storage == "in" else self.graph.const(v) for v in values[:size]]
                return nodes + [self.graph.const(0)] * (size - len(nodes))
            if storage in ("uniform", "in"):
                return [self.graph.add("input", f"{label}.{self._component[k]}") for k in range(size)]
            return [self.graph.const(0)] * size
        self.kinds[name] = kind
        self.scope[name] = [leaf(f"{name}[{k}]") for k in range(count)] if count else leaf(name)
        if storage == "out":
            self.out_names.append(name)

    # --- statements
    def _peek(self, k=0):
        return self.tokens[self.at + k] if self.at + k < len(self.tokens) else ""

    def _take(self, expected=None):
        token = self._peek()
        if expected is not None and token != expected:
            raise ValueError(f"expected {expected!r}, found {token!r} in {' '.join(self.tokens[self.at - 8:self.at + 8])}")
        self.at += 1
        return token

    def _block(self, condition):
        self._take("{")
        while self._peek() != "}":
            self._statement(condition)
        self._take("}")

    def _statement(self, condition):
        token = self._peek()
        if token == "{":
            return self._block(condition)
        if token == ";":
            return self._take()
        if token == "if":
            self._take()
            self._take("(")
            test = self._expression()[0]
            self._take(")")
            before = self._copy()
            self._statement(self.graph.op("and", condition, test))
            then = self._copy()
            self.scope = self._own(before)
            if self._peek() == "else":
                self._take()
                self._statement(self.graph.op("and", condition, self.graph.op("not", test)))
            self._merge(test, then)
            return
        if token == "discard":
            self._take()
            self._take(";")
            self.alive = self.graph.op("and", self.alive, self.graph.op("not", condition))
            return
        if token == "return":
            self._take()
            self._take(";")
            return
        if token in ("for", "while", "do", "switch"):
            raise ValueError(f"{token} loops are not supported")
        if token in TYPES or token in PRECISION:
            while self._peek() in PRECISION:
                self._take()
            kind = self._take()
            while True:
                name = self._take()
                self._variable(name, kind, None, None)
                if self._peek() == "=":
                    self._take()
                    self.scope[name] = self._sized(self._expression(), TYPES[kind])
                if self._take() == ";":
                    return
        self._assignment()

    @staticmethod
    def _own(scope):
        return {k: ([list(r) for r in v] if v and isinstance(v[0], list) else list(v)) for k, v in scope.items()}

    def _copy(self):
        return self._own(self.scope)

    def _merge(self, test, then):
        for name, value in self.scope.items():
            other = then.get(name)
            if other is None or other == value:
                continue
            if value and isinstance(value[0], list):
                self.scope[name] = [[self.graph.op("select", test, a, b) for a, b in zip(x, y)] for x, y in zip(other, value)]
            else:
                self.scope[name] = [self.graph.op("select", test, a, b) for a, b in zip(other, value)]
        for name, value in then.items():
            self.scope.setdefault(name, value)

    def _assignment(self):
        name = self._take()
        if name not in self.scope:
            self.scope[name] = [self.graph.const(0)] * 4        # gl_Position, gl_PointSize, gl_FragDepth
        row = None
        if self._peek() == "[":
            self._take()
            row = int(self.graph.value(self._expression()[0]))
            self._take("]")
        mask = None
        if self._peek() == ".":
            self._take()
            mask = [SWIZZLE[c] for c in self._take()]
        operator = self._take()
        value = self._expression()
        self._take(";")
        target = self.scope[name] if row is None else self.scope[name][row]
        mask = mask if mask is not None else list(range(len(target)))
        value = self._sized(value, len(mask))
        if operator != "=":
            value = [self.graph.op({"+=": "add", "-=": "sub", "*=": "mul", "/=": "div"}[operator], target[m], v)
                     for m, v in zip(mask, value)]
        for m, v in zip(mask, value):
            target[m] = v

    @staticmethod
    def _sized(value, size):
        return list(value) * size if len(value) == 1 else list(value[:size])

    # --- expressions, each a list of component nodes
    LEVELS = (("||",), ("&&",), ("|",), ("^",), ("&",), ("==", "!="), ("<", ">", "<=", ">="), ("<<", ">>"), ("+", "-"),
              ("*", "/", "%"))

    def _expression(self):
        value = self._binary(0)
        if self._peek() == "?":
            self._take()
            a = self._expression()
            self._take(":")
            b = self._expression()
            size = max(len(a), len(b))
            return [self.graph.op("select", c, x, y) for c, x, y in
                    zip(self._sized(value, size), self._sized(a, size), self._sized(b, size))]
        return value

    def _binary(self, level):
        if level == len(self.LEVELS):
            return self._unary()
        left = self._binary(level + 1)
        while self._peek() in self.LEVELS[level]:
            sign = self._take()
            left = self._apply(sign, left, self._binary(level + 1))
        return left

    def _apply(self, sign, a, b):
        size = max(len(a), len(b))
        a, b, g = self._sized(a, size), self._sized(b, size), self.graph
        if sign in ("==", "!="):
            tests = [g.op("eq" if sign == "==" else "ne", x, y) for x, y in zip(a, b)]
            result = tests[0]
            for t in tests[1:]:
                result = g.op("and" if sign == "==" else "or", result, t)
            return [result]
        name, swap = {"+": ("add", 0), "-": ("sub", 0), "*": ("mul", 0), "/": ("div", 0), "%": ("mod", 0),
                      "<": ("lt", 0), "<=": ("le", 0), ">": ("lt", 1), ">=": ("le", 1), "&&": ("and", 0), "||": ("or", 0),
                      "&": ("mask", 0), "|": ("or", 0)}.get(sign, (None, 0))
        if name == "mask":                               # uint(cond) * 0xffffffffu & bits: a choice between bits and 0
            return [self._mask(x, y) for x, y in zip(a, b)]
        if name is None:
            raise ValueError(f"operator {sign} is not supported")
        return [g.op(name, *((y, x) if swap else (x, y))) for x, y in zip(a, b)]

    def _mask(self, a, b):
        g = self.graph
        for x, y in ((a, b), (b, a)):
            op, *args = g.nodes[x]
            if op == "mul" and 4294967295.0 in [g.value(k) for k in args]:
                test = next(k for k in args if g.value(k) != 4294967295.0)
                return g.op("select", test, y, g.const(0))
            if op == "neg" or op in ("lt", "le", "eq", "ne", "and", "or", "not"):
                return g.op("select", x if op != "neg" else args[0], y, g.const(0))
        if g.value(a) is not None and g.value(b) is not None:
            return g.const(int(g.value(a)) & int(g.value(b)))
        return g.op("and", a, b)

    def _unary(self):
        token = self._peek()
        if token in ("-", "+", "!", "~"):
            self._take()
            value = self._unary()
            if token == "+":
                return value
            return [self.graph.op("neg" if token == "-" else "not", v) for v in value]
        return self._postfix(self._primary())

    def _postfix(self, value):
        while self._peek() in (".", "["):
            if self._take() == ".":
                value = [value[SWIZZLE[c]] for c in self._take()]
            else:
                index = self.graph.value(self._expression()[0])
                if index is None:
                    raise ValueError("indexing by a computed value is not supported")
                self._take("]")
                value = value[int(index)]
                if not isinstance(value, list):
                    value = [value]
        return value

    def _primary(self):
        token = self._take()
        if token == "(":
            value = self._expression()
            self._take(")")
            return value
        if token[0].isdigit() or token[0] == ".":
            return [self.graph.const(int(token.rstrip("uU"), 16) if token[:2].lower() == "0x" else float(token.rstrip("uUfF")))]
        if token in ("true", "false"):
            return [self.graph.const(token == "true")]
        if self._peek() == "(":
            self._take()
            if token.startswith("texture"):
                return self._texture(token)
            args = []
            while self._peek() != ")":
                args.append(self._expression())
                if self._peek() == ",":
                    self._take()
            self._take(")")
            return self._call(token, args)
        if token not in self.scope:
            size = {"gl_FragCoord": 4, "gl_FrontFacing": 1, "gl_VertexID": 1, "gl_InstanceID": 1}.get(token)
            if size is None:
                raise ValueError(f"unknown name {token}")
            self.scope[token] = [self.graph.add("input", f"{token}.{'xyzw'[k]}") for k in range(size)]
        return self.scope[token]

    def _texture(self, name):
        sampler = self._take()
        self._take(",")
        uv = self._expression()
        while self._peek() == ",":
            self._take()
            self._expression()                           # level or bias: the mip level is left to the renderer
        self._take(")")
        if name == "textureProj":
            uv = [self.graph.op("div", c, uv[-1]) for c in uv[:2]]
        return [self.graph.add("tex", sampler, uv[0], uv[1], k) for k in range(4)]

    def _call(self, name, args):
        g = self.graph
        if name in TYPES or name in ("mat2", "mat3", "mat4"):
            flat = [v for a in args for v in a]
            if name.startswith("b"):
                flat = [g.op("ne", v, g.const(0)) for v in flat]
            elif name[0] in "iu":
                flat = [g.op("trunc", v) if g.nodes[v][0] not in ("lt", "le", "eq", "ne", "and", "or", "not") else v
                        for v in flat]
            return self._sized(flat, TYPES.get(name, len(flat)))
        size = max(map(len, args))
        a = [self._sized(x, size) for x in args]

        def each(op, *cols):
            return [g.op(op, *row) for row in zip(*cols)]

        def total(values):
            out = values[0]
            for v in values[1:]:
                out = g.op("add", out, v)
            return out

        def dot(x, y):
            return total(each("mul", x, y))
        same = {"abs": "abs", "floor": "floor", "ceil": "ceil", "fract": "fract", "sqrt": "sqrt", "exp2": "exp2",
                "log2": "log2", "exp": "exp", "log": "log", "sin": "sin", "cos": "cos", "tan": "tan", "asin": "asin",
                "acos": "acos", "sign": "sign", "round": "round", "roundEven": "round", "trunc": "trunc", "min": "min",
                "max": "max", "pow": "pow", "mod": "mod", "lessThan": "lt", "lessThanEqual": "le", "equal": "eq",
                "notEqual": "ne", "not": "not"}
        if name in same:
            return each(same[name], *a)
        if name in ("greaterThan", "greaterThanEqual"):
            return each("lt" if name == "greaterThan" else "le", a[1], a[0])
        if name == "clamp":
            return each("min", each("max", a[0], a[1]), a[2])
        if name == "mix":
            return each("add", a[0], each("mul", each("sub", a[1], a[0]), a[2]))
        if name == "step":
            return each("le", a[0], a[1])
        if name == "smoothstep":
            t = each("div", each("sub", a[2], a[0]), each("sub", a[1], a[0]))
            t = each("min", each("max", t, [g.const(0)] * size), [g.const(1)] * size)
            return each("mul", each("mul", t, t), each("sub", [g.const(3)] * size, each("mul", [g.const(2)] * size, t)))
        if name == "inversesqrt":
            return [g.op("div", g.const(1), g.op("sqrt", g.op("max", v, g.const(1e-20)))) for v in a[0]]
        if name == "atan":
            return each("atan2", *a) if len(a) == 2 else each("atan", a[0])
        if name == "dot":
            return [dot(a[0], a[1])]
        if name == "length":
            return [g.op("sqrt", dot(a[0], a[0]))]
        if name == "distance":
            d = each("sub", a[0], a[1])
            return [g.op("sqrt", dot(d, d))]
        if name == "normalize":
            n = g.op("sqrt", g.op("max", dot(a[0], a[0]), g.const(1e-20)))
            return [g.op("div", v, n) for v in a[0]]
        if name == "cross":
            (x, y) = a
            return [g.op("sub", g.op("mul", x[i], y[j]), g.op("mul", x[j], y[i])) for i, j in ((1, 2), (2, 0), (0, 1))]
        if name == "reflect":
            d = g.op("mul", g.const(2), dot(a[1], a[0]))
            return [g.op("sub", v, g.op("mul", d, n)) for v, n in zip(*a)]
        if name in ("any", "all"):
            out = a[0][0]
            for v in a[0][1:]:
                out = g.op("or" if name == "any" else "and", out, v)
            return [out]
        if name in ("floatBitsToInt", "floatBitsToUint", "intBitsToFloat", "uintBitsToFloat"):
            return a[0]                                  # only used to mask values, see _mask
        if name in ("dFdx", "dFdy", "fwidth"):
            return [g.const(0)] * size
        raise ValueError(f"function {name} is not supported")


NUMPY = {
    "add": "{} + {}", "sub": "{} - {}", "mul": "{} * {}", "div": "div({}, {})", "min": "np.minimum({}, {})",
    "max": "np.maximum({}, {})", "pow": "np.maximum({}, 0.0) ** {}", "mod": "np.mod({}, {})", "neg": "-{}",
    "abs": "np.abs({})", "floor": "np.floor({})", "ceil": "np.ceil({})", "fract": "np.mod({}, 1.0)",
    "sqrt": "np.sqrt(np.maximum({}, 0.0))", "exp2": "np.exp2({})", "log2": "np.log2(np.maximum({}, 1e-30))",
    "exp": "np.exp({})", "log": "np.log(np.maximum({}, 1e-30))", "sin": "np.sin({})", "cos": "np.cos({})",
    "tan": "np.tan({})", "asin": "np.arcsin(np.clip({}, -1, 1))", "acos": "np.arccos(np.clip({}, -1, 1))",
    "atan": "np.arctan({})", "atan2": "np.arctan2({}, {})", "sign": "np.sign({})", "round": "np.round({})",
    "trunc": "np.trunc({})", "lt": "1.0 * ({} < {})", "le": "1.0 * ({} <= {})", "eq": "1.0 * ({} == {})",
    "ne": "1.0 * ({} != {})", "and": "1.0 * (({} != 0) & ({} != 0))", "or": "1.0 * (({} != 0) | ({} != 0))",
    "not": "1.0 * ({} == 0)", "select": "np.where({} != 0, {}, {})",
}


def python_source(graph, outputs, name="run"):
    """Source of name(get, tex) -> list of arrays; get("input name") and tex(sampler, u, v) (4 columns) supply data."""
    lines = [f"def {name}(np, div, get, tex):"]
    names, used = {}, {}
    for node in graph.reachable(outputs):
        op, *args = graph.nodes[node]
        if op == "const":
            names[node] = repr(args[0])
            continue
        if op == "input":
            text = f"get({args[0]!r})"
        elif op == "tex":
            key = (args[0], args[1], args[2])
            if key not in used:
                used[key] = f"s{len(used)}"
                lines.append(f"    {used[key]} = tex({args[0]!r}, {names[args[1]]}, {names[args[2]]})")
            text = f"{used[key]}[..., {args[3]}]"
        else:
            text = NUMPY[op].format(*(f"({names[a]})" if names[a][0] == "-" else names[a] for a in args))
        names[node] = f"v{node}"
        lines.append(f"    v{node} = {text}")
    lines.append(f"    return [{', '.join(names[o] for o in outputs)}]")
    return "\n".join(lines) + "\n"


def node_list(graph, outputs):
    """(rows, output rows): each row [op, ...] refers to earlier rows by number; const and input rows carry data."""
    rows, place = [], {}
    for node in graph.reachable(outputs):
        op, *args = graph.nodes[node]
        if op == "tex":
            args = [args[0], place[args[1]], place[args[2]], args[3]]
        elif op not in ("const", "input"):
            args = [place[a] for a in args]
        place[node] = len(rows)
        rows.append([op, *args])
    return rows, [place[o] for o in outputs]
