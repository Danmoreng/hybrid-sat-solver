"""Independently verify a small deletion backdoor and all its restricted queries."""
from collections import deque
from hashlib import sha256
from itertools import product

from model import read_formula


def restrict(clauses, fixed):
    return [tuple(lit for lit in row if abs(lit) not in fixed)
            for row in clauses if not any(fixed.get(abs(lit)) == (lit > 0) for lit in row)]


def source_clauses(original, assumptions):
    variables, rows = read_formula(original)
    if variables > 16_000 or len(rows) > 20_000 or sum(len(row) + 1 for _, row in rows) > 120_000:
        raise ValueError("backdoor source exceeds size limits")
    fixed = {}
    for lit in assumptions:
        value = lit > 0
        if not 1 <= abs(lit) <= variables or fixed.get(abs(lit), value) != value:
            raise ValueError("invalid backdoor scope")
        fixed[abs(lit)] = value
    clauses = set()
    for _, row in rows:
        literals = set(row)
        if all(-lit not in literals for lit in literals):
            clauses.add(tuple(sorted(literals)))
    reduced = set(restrict(clauses, fixed))
    return variables, reduced, fixed


def horn_satisfiable(variables, clauses):
    waiting = [[] for _ in range(variables + 1)]
    pending, heads, queue = [], [], deque()
    for i, row in enumerate(clauses):
        head = next((lit for lit in row if lit > 0), 0)
        antecedents = [-lit for lit in row if lit < 0]
        pending.append(len(antecedents))
        heads.append(head)
        for var in antecedents:
            waiting[var].append(i)
        if not antecedents:
            if not head:
                return False
            queue.append(head)
    reached = set()
    while queue:
        var = queue.popleft()
        if var in reached:
            continue
        reached.add(var)
        for index in waiting[var]:
            pending[index] -= 1
            if not pending[index]:
                if not heads[index]:
                    return False
                queue.append(heads[index])
    return True


def two_sat_satisfiable(clauses):
    graph, reverse = {}, {}

    def add(left, right):
        graph.setdefault(left, []).append(right)
        graph.setdefault(right, [])
        reverse.setdefault(right, []).append(left)
        reverse.setdefault(left, [])

    for row in clauses:
        if not row:
            return False
        left, right = row[0], row[-1]
        add(-left, right)
        add(-right, left)
    seen = set()
    done = []
    for start in graph:
        if start in seen:
            continue
        seen.add(start)
        stack = [(start, iter(graph[start]))]
        while stack:
            var, edges = stack[-1]
            for other in edges:
                if other not in seen:
                    seen.add(other)
                    stack.append((other, iter(graph[other])))
                    break
            else:
                done.append(var)
                stack.pop()
    component = {}
    for start in reversed(done):
        if start in component:
            continue
        stack = [start]
        component[start] = start
        while stack:
            var = stack.pop()
            if component.get(-var) == start:
                return False
            for other in reverse[var]:
                if other not in component:
                    component[other] = start
                    stack.append(other)
    return True


def verify_selection(original, assumptions, target, cut):
    if target not in ("horn", "2sat"):
        raise ValueError("invalid strong backdoor class")
    variables, clauses, fixed = source_clauses(original, assumptions)
    if len(cut) > 6 or len(set(cut)) != len(cut) or any(v in fixed or not 1 <= v <= variables for v in cut):
        raise ValueError("backdoor variable outside its scope")
    cut_set = set(cut)
    horn = target == "horn"
    limit = 1 if horn else 2
    for row in clauses:
        if sum(abs(lit) not in cut_set and (not horn or lit > 0) for lit in row) > limit:
            raise ValueError("deletion does not give the stated tractable class")
    if (variables + sum(len(row) + 1 for row in clauses)) * (1 << len(cut)) > 8_000_000:
        raise ValueError("backdoor verification work cap exceeded")
    return variables, clauses


def verify(original, proof, native, assumptions):
    if native or proof.stat().st_size > 4096:
        raise ValueError("invalid backdoor proof size or source format")
    with proof.open(encoding="ascii") as trace:
        header = trace.readline().split()
        if len(header) != 4 or header[:2] != ["hybrid-backdoor", "1"] or header[3] not in ("horn", "2sat"):
            raise ValueError("invalid backdoor proof header")
        if sha256(original.read_bytes()).hexdigest() != header[2]:
            raise ValueError("backdoor input digest mismatch")
        if trace.readline().split() != ["assumptions", str(len(assumptions)), *map(str, assumptions)]:
            raise ValueError("backdoor proof scope mismatch")
        fields = trace.readline().split()
        if len(fields) < 2 or fields[0] != "variables" or fields[1] != str(len(fields) - 2) or trace.read(1):
            raise ValueError("invalid backdoor variable list")
        cut = tuple(map(int, fields[2:]))
    variables, clauses = verify_selection(original, assumptions, header[3], cut)
    horn = header[3] == "horn"
    for values in product((False, True), repeat=len(cut)):
        branches = restrict(clauses, dict(zip(cut, values)))
        sat = horn_satisfiable(variables, branches) if horn else two_sat_satisfiable(branches)
        if sat:
            raise ValueError("backdoor proof contains a satisfiable restriction")
