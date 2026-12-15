"""Mechanical representation of shared cadence and feedback in a complete, cited GDD."""
from collections import defaultdict
import re


_CADENCE = re.compile(r"每(?:个)?(?:回合|轮|局|场|天)|(?:each|every) (?:turn|round|match|day)", re.I)


def _anchor(fact):
    if fact["status"] == "explicit" and len(fact["sources"]) == 1:
        ref, = fact["sources"]
        return ref["source_id"], ref["line"], ref["start"], ref["end"]


def _shared_cadence(mechanisms):
    # A time qualifier attached to different actions is a scope, not multiple player operations.
    ticks = defaultdict(list)
    for mechanism in mechanisms:
        for fact in mechanism["facts"]:
            anchor = _anchor(fact)
            if (anchor and fact["kind"] == "trigger" and not fact["depends_on"] and not fact["quantity_id"]
                    and _CADENCE.fullmatch(fact["sources"][0]["excerpt"])):
                ticks[anchor].append((mechanism, fact))
    for anchor, group in ticks.items():
        if len(group) < 2 or len({m["id"] for m, _ in group}) != len(group):
            continue
        effects = []
        for mechanism, tick in group:
            spans = [key for f in mechanism["facts"] if f["kind"] == "result" and tick["id"] in f["depends_on"]
                     and (key := _anchor(f)) and key[:2] == anchor[:2] and key[2] >= anchor[3]]
            if not spans:
                break
            effects.append(spans[0])
        if len(effects) == len(group) and all(a[3] <= b[2] for a, b in zip(sorted(effects), sorted(effects)[1:])):
            for _, tick in group:
                tick["kind"] = "scope"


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


def action_claims(mechanisms):
    # Only compare actions for ownership. Preserve all original trigger IDs, citations and relationships.
    groups = [{**m, "facts": [dict(f) for f in m["facts"]]} for m in mechanisms]
    _shared_cadence(groups)
    return groups
