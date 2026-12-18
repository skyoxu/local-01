"""ADR-0047. Inspect only bounded reachable joint states. Never set a gate verdict."""
from collections import defaultdict


def _components(nodes, edges):
    """Iterative Kosaraju, preserving deterministic traversal order at the exploration limit."""
    reverse = defaultdict(list)
    for node in nodes:
        for dest, _, _ in edges[node]:
            reverse[dest].append(node)
    seen, finish = set(), []
    for root in nodes:
        if root in seen:
            continue
        stack = [(root,iter(edges[root]))]
        seen.add(root)
        while stack:
            node, children = stack[-1]
            edge = next(children,None)
            if edge is None:
                finish.append(node)
                stack.pop()
            elif edge[0] not in seen:
                seen.add(edge[0])
                stack.append((edge[0],iter(edges[edge[0]])))
    seen.clear()
    for root in reversed(finish):
        if root in seen:
            continue
        component, pending = [], [root]
        seen.add(root)
        while pending:
            node = pending.pop()
            component.append(node)
            for parent in reverse[node]:
                if parent not in seen:
                    seen.add(parent)
                    pending.append(parent)
        yield component


def _regions(nodes, edges):
    for group in _components(nodes, edges):
        internal = set(group)
        multi = {}
        for node in group:
            loop = {}
            for dest, _, refs in edges[node]:
                if node == dest:
                    loop.update(dict.fromkeys(refs))
                elif dest in internal:
                    multi.update(dict.fromkeys(refs))
            if loop:
                yield [node], loop
        if multi:
            yield group, multi


def explain_cycles(prior, edges, certain, known, exits, closed, trapped, reverse):
    incoming = defaultdict(set)
    for node in certain:
        for dest, _, _ in known[node]:
            incoming[dest].add(node)
    recoverable = reverse({node for node in certain if node[0] in exits},incoming)
    result, proven = {}, set()
    for nodes, graph, definite in ((certain,known,True),(prior,edges,False)):
        for region, refs in _regions(nodes,graph):
            key = frozenset(region)
            if key in proven:
                continue
            proven.add(key)
            first = region[0]
            status = "unknown"
            if definite and first in recoverable:
                status = "reachable"
            elif definite and closed and exits and first in trapped:
                status = "no_exit"
            states = tuple(dict.fromkeys(node[0] for node in region))
            kind = "self" if len(region) == 1 else "multi"
            # Repeated variable valuations can produce identical cited loops.
            summary = (kind,states,status,tuple(refs))
            item = result.setdefault(summary,dict(kind=kind, states=list(states), exit=status, facts=list(refs)))
            # Show a bounded sample from reachable joint nodes, never inferred values.
            if first[1]:
                samples = item.setdefault("observations",[])
                for state, values in region[:3-len(samples)]:
                    samples.append(dict(state=state,values=dict(values)))
    return list(result.values())
