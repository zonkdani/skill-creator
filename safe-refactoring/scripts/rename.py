#!/usr/bin/env python3
"""Plan one lexical rename. Coordinates refer to UTF-8 bytes, as in ast."""
import ast
import builtins
import io
import keyword
import tokenize
from dataclasses import dataclass, field


class Blocked(ValueError):
    """Only fixed, public diagnostic codes may be reported."""


FUNCTION = (ast.FunctionDef, ast.AsyncFunctionDef)
REFLECTION = {"locals", "globals", "vars", "getattr", "setattr", "delattr",
              "hasattr", "__import__", "dir", "eval", "exec"}


@dataclass(eq=False)
class Scope:
    parent: object = None
    bindings: dict = field(default_factory=dict)
    children: dict = field(default_factory=dict)

    def bind(self, name, kind):
        self.bindings.setdefault(name, []).append(kind)

    def resolve(self, name):
        current = self
        while current is not None and name not in current.bindings:
            current = current.parent
        return current


class Index(ast.NodeVisitor):
    """Collect all bindings before resolving reads, including forward reads."""

    def __init__(self, old, new):
        self.old = old
        self.new = new
        self.root = self.scope = Scope()
        self.uses = []

    def visit_Name(self, node):
        if node.id in REFLECTION:
            raise Blocked("dynamic_access")
        if isinstance(node.ctx, (ast.Store, ast.Del)):
            self.scope.bind(node.id, "variable")
        if node.id in (self.old, self.new):
            self.uses.append((self.scope, node, node.id))

    def visit_FunctionDef(self, node):
        if getattr(node, "type_params", ()):
            raise Blocked("generic_scope")
        outer = self.scope
        outer.bind(node.name, "function")
        if node.name in (self.old, self.new):
            self.uses.append((outer, node, node.name))
        # Defaults, decorators and annotations belong to the enclosing scope.
        for expr in node.decorator_list:
            self.visit(expr)
        self.visit(node.args)
        if node.returns:
            self.visit(node.returns)
        inner = Scope(outer)
        outer.children.setdefault(node.name, []).append(inner)
        for arg in ast.iter_child_nodes(node.args):
            if isinstance(arg, ast.arg):
                inner.bind(arg.arg, "parameter")
        self.scope = inner
        for stmt in node.body:
            self.visit(stmt)
        self.scope = outer

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_alias(self, node):
        if node.name == "*":
            raise Blocked("wildcard_import")
        self.scope.bind(node.asname or node.name.split(".")[0], "import")

    def visit_ExceptHandler(self, node):
        if node.name:
            self.scope.bind(node.name, "exception")
        self.generic_visit(node)

    def generic_visit(self, node):
        if isinstance(node, (ast.ClassDef, ast.Lambda, ast.comprehension,
                             ast.Match, ast.Nonlocal, ast.Global, ast.TypeAlias)):
            raise Blocked("unsupported_scope")
        if isinstance(node, ast.Attribute) and node.attr in REFLECTION:
            raise Blocked("dynamic_access")
        super().generic_visit(node)


def definition_spans(data):
    """Use the token after def, even with async, tabs or continued lines."""
    lines = data.decode().split("\n")
    pending = False
    for item in tokenize.tokenize(io.BytesIO(data).readline):
        if item.type != tokenize.NAME:
            continue
        row, col = item.start
        if pending:
            offset = len(lines[row - 1][:col].encode())
            yield row, offset, item.string
        pending = item.string == "def"


def plan(data, old, new, scope=""):
    for name in (old, new):
        if (not name.isascii() or not name.isidentifier() or keyword.iskeyword(name)
                or keyword.issoftkeyword(name) or name.startswith("__")):
            raise Blocked("invalid_name")
    if new == old or old in vars(builtins) or new in vars(builtins):
        raise Blocked("name_conflict")
    tree = ast.parse(data.decode())
    index = Index(old, new)
    index.visit(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id == "__all__":
            raise Blocked("exports")
        for attr in ("annotation", "returns"):
            annotation = getattr(node, attr, None)
            if annotation and any(isinstance(n, ast.Constant) and isinstance(n.value, str)
                                  and old in n.value for n in ast.walk(annotation)):
                raise Blocked("quoted_annotation")
    target = index.root
    for part in scope.split(".") if scope else ():
        matches = target.children.get(part, [])
        if len(matches) != 1:
            raise Blocked("unknown_scope")
        target = matches[0]
    kinds = target.bindings.get(old, [])
    if not kinds or (kinds != ["function"] and set(kinds) != {"variable"}):
        raise Blocked("unsupported_binding")
    if target.resolve(new) is not None:
        raise Blocked("name_conflict")

    selected = [(s, n) for s, n, name in index.uses
                if name == old and s.resolve(old) is target]
    # Simulate the new binding, checking capture in both directions.
    target.bind(new, "planned")
    if any(s.resolve(new) is not target for s, _ in selected):
        raise Blocked("name_conflict")
    if any(name == new and s.resolve(new) is target for s, _, name in index.uses):
        raise Blocked("name_conflict")

    names = list(definition_spans(data)) if kinds == ["function"] else []
    lines = data.split(b"\n")
    edits = []
    for _, node in selected:
        if isinstance(node, FUNCTION):
            candidates = [(row, col) for row, col, word in names
                          if node.lineno <= row <= node.end_lineno and word == old]
            if not candidates:
                raise Blocked("definition_span")
            row, col = candidates[0]
            role = "definition"
            node.name = new
        else:
            row, col = node.lineno, node.col_offset
            if node.end_lineno != row or node.end_col_offset != col + len(old):
                raise Blocked("name_span")
            role = type(node.ctx).__name__.lower()
            node.id = new
        edits.append((row, col, role))
    for row, col, _ in sorted(edits, reverse=True):
        line = lines[row - 1]
        if line[col:col + len(old)] != old.encode():
            raise Blocked("name_span")
        lines[row - 1] = line[:col] + new.encode() + line[col + len(old):]
    result = b"\n".join(lines)
    if ast.dump(ast.parse(result.decode())) != ast.dump(tree):
        raise Blocked("unexpected_ast_change")
    return result, sorted(edits)
