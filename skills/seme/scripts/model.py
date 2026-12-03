"""Query a reviewed, local v1 model. A rule joins two confirmed, direct facts."""
import argparse
import json
import sys
from pathlib import Path


class ModelError(ValueError):
    pass


def require(test, message):
    if not test:
        raise ModelError(message)


def mapping(value, name):
    require(isinstance(value, dict), f"{name}: expected an object")
    return value


def string(value):
    return isinstance(value, str) and bool(value.strip())


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"duplicate JSON key: {key}")
        result[key] = value
    return result


class Model:
    def __init__(self, raw):
        data = mapping(raw, "model")
        require(type(data.get("version")) is int and data["version"] == 1, "unsupported version")
        self.types, self.entities, self.predicates, self.sources, self.facts, self.rules = (
            mapping(data.get(key), key)
            for key in ("types", "entities", "predicates", "sources", "facts", "rules")
        )
        require(self.types, "declare at least one type")
        for kind in self.types:
            chain = set()
            current = kind
            while current is not None:
                require(string(current) and current in self.types and current not in chain,
                        f"invalid type hierarchy at {kind}")
                chain.add(current)
                current = self.types[current]
        for key, entity in self.entities.items():
            labels = entity.get("labels")
            require(entity.get("type") in self.types and isinstance(labels, list)
                    and labels and all(string(label) for label in labels), f"invalid entity: {key}")
        for key, signature in self.predicates.items():
            require(isinstance(signature, list) and len(signature) == 2
                    and all(t in self.types for t in signature), f"invalid signature: {key}")
        for key, source in self.sources.items():
            mentions = source.get("mentions", [])
            require(string(source.get("quote")) and string(source.get("locator"))
                    and type(source.get("confirmed")) is bool and isinstance(mentions, list)
                    and all(e in self.entities for e in mentions), f"invalid source: {key}")

        self.direct = {}
        for key, fact in self.facts.items():
            triple = fact["s"], fact["p"], fact["o"]
            self.check_triple(*triple)
            require(type(fact.get("value")) is bool, f"invalid truth value: {key}")
            if self.approved(fact, key):
                self.direct.setdefault(triple, {}).setdefault(fact["value"], []).append(key)

        for key, rule in self.rules.items():
            self.approved(rule, key)
            first, second, target = (self.predicates[rule[field]] for field in ("left", "right", "then"))
            require((self.is_a(first[1], second[0]) or self.is_a(second[0], first[1]))
                    and self.is_a(first[0], target[0]) and self.is_a(second[1], target[1]),
                    f"rule type mismatch: {key}")

    def approved(self, record, key):
        require(record.get("source") in self.sources and type(record.get("confirmed")) is bool,
                f"invalid source or confirmation: {key}")
        return record["confirmed"] and self.sources[record["source"]]["confirmed"]

    def is_a(self, kind, expected):
        while kind is not None:
            if kind == expected:
                return True
            kind = self.types[kind]
        return False

    def check_triple(self, subject, predicate, obj):
        require(subject in self.entities and obj in self.entities and predicate in self.predicates,
                "unknown entity or predicate")
        domain, target = self.predicates[predicate]
        require(self.is_a(self.entities[subject]["type"], domain)
                and self.is_a(self.entities[obj]["type"], target), "subject/object type mismatch")

    def cite(self, source):
        entry = self.sources[source]
        return {"source": source, "locator": entry["locator"], "quote": entry["quote"]}

    def resolve(self, label, source_id=None):
        entities = [k for k, e in self.entities.items() if label in e["labels"]]
        evidence = []
        if source_id is not None:
            require(source_id in self.sources, "unknown context source")
            source = self.sources[source_id]
            if source["confirmed"] and source.get("mentions"):
                entities = [k for k in entities if k in source["mentions"]]
                evidence.append(self.cite(source_id))
        status = "ambiguous" if len(entities) > 1 else "supported" if entities else "unknown"
        return {"status": status, "candidates": entities, "evidence": evidence}

    def ask(self, subject, predicate, obj):
        self.check_triple(subject, predicate, obj)
        evidence = []

        def proof(value, fact_ids, rule_id=None):
            citations = [self.cite(self.facts[f]["source"]) for f in fact_ids]
            if rule_id:
                citations.append(self.cite(self.rules[rule_id]["source"]))
            evidence.append({"value": value, "facts": fact_ids, "rule": rule_id, "sources": citations})

        for value, fact_ids in self.direct.get((subject, predicate, obj), {}).items():
            for fact_id in fact_ids:
                proof(value, [fact_id])
        for key, rule in self.rules.items():
            if rule["then"] != predicate or not self.approved(rule, key):
                continue
            for (start, edge, middle), left in self.direct.items():
                if start != subject or edge != rule["left"] or set(left) != {True}:
                    continue
                right = self.direct.get((middle, rule["right"], obj), {})
                if set(right) == {True}:
                    proof(True, [left[True][0], right[True][0]], key)

        values = {p["value"] for p in evidence}
        status = "conflict" if len(values) > 1 else "supported" if values else "unknown"
        return {"status": status, "value": next(iter(values)) if len(values) == 1 else None,
                "query": [subject, predicate, obj], "proofs": evidence}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("validate")
    query = commands.add_parser("ask")
    for key in ("subject", "predicate", "object"):
        query.add_argument(key)
    sense = commands.add_parser("resolve")
    sense.add_argument("label")
    sense.add_argument("--source", help="ID of the context passage whose referents were reviewed")
    args = parser.parse_args()
    try:
        model = Model(json.loads(args.model.read_text(encoding="utf8"), object_pairs_hook=unique_keys))
        if args.command == "validate":
            result = {"status": "valid", "types": len(model.types), "facts": len(model.facts),
                      "rules": len(model.rules)}
        elif args.command == "ask":
            result = model.ask(args.subject, args.predicate, args.object)
        else:
            result = model.resolve(args.label, args.source)
    except (OSError, ValueError, TypeError, AttributeError, KeyError) as exc:
        print(f"invalid model or query: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
