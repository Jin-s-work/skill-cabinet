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


def questions_by_id(registry):
    require(isinstance(registry, list) and registry, "등록 질문 목록이 비어 있습니다.")
    questions = {}
    for q in registry:
        require(isinstance(q, dict) and string(q.get("id")) and string(q.get("label")),
                "각 질문에 ID와 표시 문구가 필요합니다.")
        key, kind, args = q["id"], q.get("kind"), q.get("args")
        require(key not in questions, f"중복 질문 ID: {key}")
        require(isinstance(args, list) and all(string(x) for x in args)
                and ((kind == "ask" and len(args) == 3) or (kind == "resolve" and len(args) in (1, 2))),
                f"질문 형식 오류: {key}")
        questions[key] = q
    return questions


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
        self.predicate_labels = mapping(data.get("predicate_labels", {}), "predicate_labels")
        for key, label in self.predicate_labels.items():
            require(key in self.predicates and string(label), f"invalid predicate label: {key}")
        for key, entity in self.entities.items():
            labels = entity.get("labels")
            require(entity.get("type") in self.types and isinstance(labels, list)
                    and labels and all(string(label) for label in labels), f"invalid entity: {key}")
            for label, source in mapping(entity.get("label_sources", {}), "label_sources").items():
                require(label in labels and string(source) and source in self.sources,
                        f"invalid label source: {key}/{label}")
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

    def fact_entry(self, key, fact):
        source = fact["source"]
        return {"id": key, "subject": fact["s"], "predicate": fact["p"], "object": fact["o"],
                "value": fact["value"], "approved": self.approved(fact, key),
                "fact_confirmed": fact["confirmed"], "source_confirmed": self.sources[source]["confirmed"],
                "citation": self.cite(source)}

    def related(self, entity):
        require(entity in self.entities, "unknown entity ID")
        facts = []
        for key, fact in self.facts.items():
            subject, predicate, obj = fact["s"], fact["p"], fact["o"]
            if entity not in (subject, obj):
                continue
            entry = self.fact_entry(key, fact)
            entry["direction"] = "self" if subject == obj else "outgoing" if subject == entity else "incoming"
            entry["conflict"] = len(self.direct.get((subject, predicate, obj), {})) == 2
            facts.append(entry)
        return {"entity": entity, "type": self.entities[entity]["type"], "facts": facts}

    def describe(self, predicate):
        require(predicate in self.predicates, "unknown predicate")
        subject_type, object_type = self.predicates[predicate]
        facts = [self.fact_entry(key, fact) for key, fact in self.facts.items() if fact["p"] == predicate]
        rules = [{"id": key, "left": rule["left"], "right": rule["right"], "then": rule["then"],
                  "approved": self.approved(rule, key), "citation": self.cite(rule["source"])}
                 for key, rule in self.rules.items() if predicate in (rule["left"], rule["right"], rule["then"])]
        return {"predicate": predicate, "subject_type": subject_type, "object_type": object_type,
                "facts": facts, "rules": rules}

    def resolve(self, label, source_id=None, *, explain=False):
        entities = [k for k, e in self.entities.items() if label in e["labels"]]
        evidence = []
        if source_id is not None:
            require(source_id in self.sources, "unknown context source")
            source = self.sources[source_id]
            if source["confirmed"] and source.get("mentions"):
                entities = [k for k in entities if k in source["mentions"]]
                evidence.append(self.cite(source_id))
        status = "ambiguous" if len(entities) > 1 else "supported" if entities else "unknown"
        result = {"status": status, "candidates": entities, "evidence": evidence}
        if explain:
            origins = []
            for key in entities:
                source = self.entities[key].get("label_sources", {}).get(label)
                if source and self.sources[source]["confirmed"]:
                    origins.append({"entity": key, **self.cite(source)})
            result["label_evidence"] = origins
        return result

    def ask(self, subject, predicate, obj, *, explain=False):
        self.check_triple(subject, predicate, obj)
        evidence = []

        def proof(value, fact_ids, rule_id=None):
            citations = [self.cite(self.facts[f]["source"]) for f in fact_ids]
            if rule_id:
                citations.append(self.cite(self.rules[rule_id]["source"]))
            record = {"value": value, "facts": fact_ids, "rule": rule_id, "sources": citations}
            if explain:
                steps = []
                for fact_id in fact_ids:
                    fact = self.facts[fact_id]
                    s, p, o = fact["s"], fact["p"], fact["o"]
                    steps.append({"kind": "fact", "id": fact_id, "triple": [s, p, o], "value": fact["value"],
                                  "labels": [self.entities[s]["labels"][0], self.predicate_labels.get(p, p),
                                             self.entities[o]["labels"][0]], "citation": self.cite(fact["source"])})
                if rule_id:
                    rule = self.rules[rule_id]
                    terms = [rule[k] for k in ("left", "right", "then")]
                    steps.append({"kind": "rule", "id": rule_id, "predicates": terms,
                                  "labels": [self.predicate_labels.get(p, p) for p in terms],
                                  "citation": self.cite(rule["source"])})
                record["steps"] = steps
            evidence.append(record)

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
                    proof(True, [min(left[True]), min(right[True])], key)

        values = {p["value"] for p in evidence}
        status = "conflict" if len(values) > 1 else "supported" if values else "unknown"
        query = [subject, predicate, obj]
        result = {"status": status, "value": next(iter(values)) if len(values) == 1 else None,
                  "query": query, "proofs": evidence}
        if explain:
            pending = [self.fact_entry(key, f) for key, f in self.facts.items()
                       if [f["s"], f["p"], f["o"]] == query and not self.approved(f, key)]
            if pending:
                result["pending_facts"] = pending
        return result

    def question(self, registry, question_id):
        questions = questions_by_id(registry)
        require(question_id in questions, f"미등록 질문 ID: {question_id}")
        q = questions[question_id]
        execute = self.resolve if q["kind"] == "resolve" else self.ask
        return {"question_id": question_id, **execute(*q["args"], explain=True)}


def case_bundle(title, data, questions, memo):
    """Bind registered questions and excerpts to a separately supplied source text."""
    require(string(title), "자료 제목을 입력하세요.")
    require(string(memo), "원문 메모가 필요합니다.")
    model = Model(data)
    for key in questions_by_id(questions):
        model.question(questions, key)
    passages = {}
    for line in memo.splitlines():
        key, separator, text = line.partition(" | ")
        if separator:
            require(string(key) and not any(ch.isspace() for ch in key), "원문의 위치 ID를 확인하세요.")
            require(key not in passages, f"원문 위치가 겹칩니다: {key}")
            passages[key] = text
    for key, source in model.sources.items():
        require(source["quote"] in passages.get(key, ""), f"원문 위치와 인용을 확인하세요: {key}")
    return {"title": title.strip(), "model": data, "questions": questions, "memo": memo}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("validate")
    commands.add_parser("related", help="list direct facts touching an entity ID").add_argument("entity")
    commands.add_parser("describe").add_argument("predicate")
    bundle = commands.add_parser("case", help="package a model, questions and independent source text for the workshop")
    bundle.add_argument("registry", type=Path)
    bundle.add_argument("memo", type=Path)
    bundle.add_argument("--title", required=True)
    registered = commands.add_parser("question", help="run a registered question ID with cited relations")
    registered.add_argument("registry", type=Path)
    registered.add_argument("id")
    query = commands.add_parser("ask")
    for key in ("subject", "predicate", "object"):
        query.add_argument(key)
    sense = commands.add_parser("resolve")
    sense.add_argument("label")
    sense.add_argument("--source", help="ID of the context passage whose referents were reviewed")
    for command in (query, sense):
        command.add_argument("--explain", action="store_true", help="attach each relation or alias to its quoted source")
    args = parser.parse_args()
    try:
        data = json.loads(args.model.read_text(encoding="utf8"), object_pairs_hook=unique_keys)
        model = Model(data)
        if args.command == "validate":
            result = {"status": "valid", "types": len(model.types), "facts": len(model.facts),
                      "rules": len(model.rules)}
        elif args.command == "related":
            result = model.related(args.entity)
        elif args.command == "describe":
            result = model.describe(args.predicate)
        elif args.command == "case":
            registry = json.loads(args.registry.read_text(encoding="utf8"), object_pairs_hook=unique_keys)
            result = case_bundle(args.title, data, registry, args.memo.read_text(encoding="utf8"))
        elif args.command == "question":
            registry = json.loads(args.registry.read_text(encoding="utf8"), object_pairs_hook=unique_keys)
            result = model.question(registry, args.id)
        elif args.command == "ask":
            result = model.ask(args.subject, args.predicate, args.object, explain=args.explain)
        else:
            result = model.resolve(args.label, args.source, explain=args.explain)
    except (OSError, ValueError, TypeError, AttributeError, KeyError) as exc:
        print(f"invalid model or query: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
