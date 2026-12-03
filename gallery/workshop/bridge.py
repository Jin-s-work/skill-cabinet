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
    if tool == "dint":
        from check import check
        return check(request["source"], request["body"], mode="minimal")
    if tool == "seme":
        from model import Model
        model = Model(model_data)
        args = request["args"]
        return model.resolve(*args) if request["kind"] == "resolve" else model.ask(*args)
    if tool == "submission":
        from requirements import analyze, read_source
        with text_input(request["notice"]):
            return analyze(read_source("-"))
    raise ValueError("unknown tool")
