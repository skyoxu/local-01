"""Separate cited gameplay feedback from invalid prerequisite cycles."""
import re


def _components(facts):
    # Tarjan's SCC algorithm. An extraction is limited to 512 facts.
    opened, low, stack, active = {}, {}, [], set()

    def visit(key):
        opened[key] = low[key] = len(opened)
        stack.append(key)
        active.add(key)
        for link in facts[key]["depends_on"]:
            if link not in opened:
                yield from visit(link)
                low[key] = min(low[key], low[link])
            elif link in active:
                low[key] = min(low[key], opened[link])
        if opened[key] == low[key]:
            group = set()
            while key not in group:
                current = stack.pop()
                active.remove(current)
                group.add(current)
            if len(group) > 1:
                yield group

    for key in facts:
        if key not in opened:
            yield from visit(key)


def feedback_edges(facts):
    edges = set()
    for group in list(_components(facts)):
        # Keep pure gameplay feedback separate from the acyclic prerequisite graph.
        members = [facts[key] for key in group]
        kinds = [f["kind"] for f in members]
        if (not any(re.search(r"反复|循环|洗回|重复进行|repeats? until|reshuffl", ref.get("line_text", ""), re.I)
                    for f in members for ref in f.get("sources", ()))
                or "condition" not in kinds or kinds.count("result") < 2
                or not set(kinds) <= {"trigger", "condition", "constraint", "result", "feedback"}
                or any(f["status"] != "explicit" or not f["sources"]
                       or len(group.intersection(f["depends_on"])) != 1 for f in members)):
            continue
        for fact in members:
            edges.update((fact["id"], k) for k in fact["depends_on"] if k in group)
    return edges
