"""Policy-as-code. Rules live in the domain config and are evaluated by a small,
safe expression interpreter (no eval, no attribute access, no calls)."""

import ast
import operator

OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
       ast.Lt: operator.lt, ast.LtE: operator.le, ast.Gt: operator.gt, ast.GtE: operator.ge,
       ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.USub: operator.neg}


class MissingValue(Exception):
    pass


def evaluate(expr, env):
    def walk(node):
        if isinstance(node, ast.Expression):
            return walk(node.body)
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Name):
            if env.get(node.id) is None:
                raise MissingValue(node.id)
            return env[node.id]
        if isinstance(node, ast.BinOp) and type(node.op) in OPS:
            right = walk(node.right)
            if isinstance(node.op, ast.Div) and right == 0:
                raise MissingValue("division by zero")
            return OPS[type(node.op)](walk(node.left), right)
        if isinstance(node, ast.UnaryOp) and type(node.op) in OPS:
            return OPS[type(node.op)](walk(node.operand))
        if isinstance(node, ast.Compare):
            left = walk(node.left)
            for op, comp in zip(node.ops, node.comparators):
                right = walk(comp)
                if not OPS[type(op)](left, right):
                    return False
                left = right
            return True
        if isinstance(node, ast.BoolOp):
            vals = [walk(v) for v in node.values]
            return all(vals) if isinstance(node.op, ast.And) else any(vals)
        raise ValueError(f"Unsupported policy expression: {ast.dump(node)}")
    return walk(ast.parse(expr, mode="eval"))


def check(rules, env):
    """Return one result per rule: passed, failed, or cannot_evaluate (missing input)."""
    results = []
    for r in rules:
        try:
            ok = bool(evaluate(r["expr"], env))
            status = "passed" if ok else "failed"
            missing = None
        except MissingValue as exc:
            status, missing = "cannot_evaluate", str(exc)
        results.append({"id": r["id"], "name": r["name"], "rule": r["expr"], "status": status,
                        "effect": None if status == "passed" else r["on_fail"], "why": r["why"],
                        "missing_input": missing})
    return results
