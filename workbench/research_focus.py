"""Stage-specific public research angles. No free-form query fragments (ADR-0050)."""

from collections import Counter
import re
from urllib.parse import urlsplit


DEFAULTS = {
    "step-02-domain-analysis.md": "game industry and market analysis",
    "step-03-competitive-landscape.md": "game competitors and design comparisons",
    "step-04-regulatory-focus.md": "official video game age rating and storefront requirements ESRB PEGI IARC",
    "step-05-technical-trends.md": "game engines platform requirements and technology trends",
    "step-06-research-synthesis.md": "game design research official sources and implementation recommendations",
}


ANGLES = {
    "step-02-domain-analysis.md": {
        "player_needs": "game audience player motivations player feedback",
        "core_play": "gameplay core loop player decisions design analysis",
        "genre": "genre trends game audience player expectations",
    },
    "step-03-competitive-landscape.md": {
        "mechanics": "similar games gameplay mechanics design comparison",
        "tradeoffs": "competing games design tradeoffs developer postmortem",
        "player_reviews": "similar games player reviews strengths weaknesses",
    },
    "step-04-regulatory-focus.md": {
        "ratings": "official video game age rating content descriptors ESRB PEGI IARC",
        "distribution": "official game storefront publishing requirements content policy",
        "privacy": "official game privacy requirements player data children",
    },
    "step-05-technical-trends.md": {
        "prototyping": "game prototype implementation developer case study",
        "performance": "game performance platform constraints developer postmortem",
        "accessibility": "game accessibility interaction design technical guidelines",
    },
    "step-06-research-synthesis.md": {
        "primary_sources": "official gameplay guide developer interviews patch notes",
        "playtesting": "game prototype playtest findings design lessons",
        "risks": "game design risks developer postmortem lessons learned",
    },
}


def select(phase, value):
    if isinstance(value, str) and value in ANGLES.get(phase, {}):
        return value
    return ""


def goal(phase, angle):
    return ANGLES.get(phase, {}).get(angle, DEFAULTS.get(phase))


def for_next(step):
    from .gds_stage_sequence import native_steps
    from .gds_research import RESEARCH_ID
    steps = native_steps(RESEARCH_ID)
    index = steps.index(step) + 1
    return steps[index].rsplit("/", 1)[-1] if index < len(steps) else ""


def add_field(properties, step):
    if phase := for_next(step):
        properties["next_search_focus"] = {"type": "string", "enum": ["default", *ANGLES[phase]]}


def normalize(output, schema):
    # An optional planning hint from an older turn cannot invalidate a synthesis or report.
    if "next_search_focus" in schema["properties"]:
        output.setdefault("next_search_focus", "default")
    else:
        output.pop("next_search_focus", None)


def remember(progress, step, output):
    if focus := select(for_next(step), output.get("next_search_focus")):
        progress["next_search_focus"] = focus


def instructions(step):
    phase = for_next(step)
    if not phase:
        return ""
    return (
        f"With a reviewable proposal or draft, choose next_search_focus for {phase} from "
        f"{tuple(ANGLES[phase])} or 'default'. Choose the best angle for the public objective and remaining "
        "evidence gap. Prefer decisions relevant to the prototype. This is a suggestion for the next approved "
        "step only. Do not search ahead. Never include free text, dialogue or URLs in this field. "
        "For an aside or an unconfirmed clarification return 'default'. "
    )


def _terms(text):
    words = re.findall(r"[a-z0-9]+|[\u3400-\u9fff]+", text.casefold())
    terms = set()
    for word in words:
        if word.isascii():
            if len(word) >= 3 and word not in {"and", "the", "for", "game", "games"}:
                terms.add(word)
        else:
            terms.update(word[i:i+2] for i in range(len(word)-1))
    return terms


def rank(results, topic, query_goal, observed):
    """Preserve the leading six and use the other six slots for relevant, varied evidence."""
    if len(results) <= 12:
        return results
    def host(item):
        return urlsplit(item["url"]).hostname.removeprefix("www.")
    chosen = results[:6]
    seen = Counter(map(host, chosen))
    known = set(observed)
    subject, focus = _terms(topic), _terms(query_goal)
    def score(item):
        terms = _terms(item["title"] + " " + item["excerpt"])
        return (len(subject & terms), len(focus & terms), item["url"] not in known)
    pending = [(score(item), item) for item in results[6:]]
    while len(chosen) < 12:
        # Stable provider order breaks ties. Never discard a source only for sharing a host.
        best = max(range(len(pending)), key=lambda i: (pending[i][0], -seen[host(pending[i][1])]))
        _, item = pending.pop(best)
        seen[host(item)] += 1
        chosen.append(item)
    return chosen
