"""Adapter for the public browser and native parity checks."""
import io
import sys
from contextlib import contextmanager


@contextmanager
def text_input(value):
    previous = sys.stdin
    try:
        sys.stdin = io.StringIO(value)
        yield
    finally:
        sys.stdin = previous


def run_example(request, model_data=None):
    tool = request["tool"]
    if tool == "dint" and "pin_action" in request:
        from pins import choice_keys, edit_pins, restore_choices
        try:
            if request["pin_action"] == "resume":
                packet = request["packet"]
                return {"keys": choice_keys(packet), "keep": restore_choices(packet, request.get("memory", {}))}
            return edit_pins(request["packet"], request["pin_action"], **request.get("args", {}))
        except (ValueError, TypeError, KeyError) as error:
            return {"error": str(error)}
    if tool == "dint" and "keep" in request:
        from polish import select_changes
        return select_changes(request["packet"], request["keep"])
    if tool == "dint":
        from check import check
        return check(request["source"], request["body"], mode="minimal")
    if tool == "seme":
        if "comparison_action" in request:
            from compare import compare, confirm
            inputs = model_data, request["candidate"], request["questions"]
            if request["comparison_action"] == "preview":
                return compare(*inputs)
            if request["comparison_action"] == "confirm":
                return confirm(*inputs, request["review_id"])
            raise ValueError("unknown comparison action")
        if "review_action" in request:
            from review import inspect_fact, decide, undo
            action = request["review_action"]
            if action == "inspect":
                return inspect_fact(model_data, request["fact_id"])
            if action == "decide":
                return decide(model_data, **request["decision"])
            if action == "undo":
                return undo(model_data)
            raise ValueError("unknown review action")
        from model import Model
        if request["kind"] == "open_case":
            import json
            from model import case_bundle, unique_keys
            try:
                case = json.loads(request["text"], object_pairs_hook=unique_keys)
                return case_bundle(case["title"], case["model"], case["questions"], case["memo"])
            except (ValueError, KeyError, TypeError, AttributeError) as error:
                return {"error": str(error)}
        if request["kind"] == "open_version":
            import json
            from model import unique_keys
            from review import model_id
            data = json.loads(request["text"], object_pairs_hook=unique_keys)
            opened = Model(data)
            for question in request["questions"]:
                opened.question(request["questions"], question["id"])
            return {"model": data, "model_id": model_id(data)}
        model = Model(model_data)
        if request["kind"] == "related":
            return model.related(*request["args"])
        if request["kind"] == "describe":
            return model.describe(*request["args"])
        if request["kind"] == "question":
            answer = model.question(request["questions"], request["question_id"])
        else:
            query = model.resolve if request["kind"] == "resolve" else model.ask
            answer = query(*request["args"], explain=request.get("explain", False))
        if request.get("with_model_id"):
            from review import model_id
            return {"answer": answer, "model_id": model_id(model_data)}
        return answer
    if tool == "submission" and request.get("action") == "example_zip":
        from zipfile import ZIP_DEFLATED, ZipFile
        stream = io.BytesIO()
        with ZipFile(stream, "w", compression=ZIP_DEFLATED) as archive:
            for member in request["members"]:
                archive.writestr(member["name"], bytes(member["bytes"]))
        return list(stream.getvalue())
    if tool == "submission":
        from requirements import analyze, read_source
        with text_input(request["notice"]):
            return analyze(read_source("-"))
    raise ValueError("unknown tool")
