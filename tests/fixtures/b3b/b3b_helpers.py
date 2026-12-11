"""Helpers for batch B3b's regression tests (Neon 3.3, 3.4): F-56's and F-41's helpers loaded
read-only by file path, a spy on onnxruntime's sessions, and BiRefNet-shaped ONNX stand-ins in the
shapes Neon describes (several outputs with the final matte last; a matte smaller than the input;
a two-channel output). Nothing here is product code; no real weights are downloaded or committed.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np

FIXTURES = Path(__file__).resolve().parents[1]


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def f56():
    """F-56's helpers (settings in isolation, the examples, spies, the tiny ONNX stand-ins)."""
    return _load("_b3b_f56_helpers", FIXTURES / "f56" / "f56_helpers.py")


def f41():
    """F-41's helpers (the examples as `render_portrait` takes them, F-30's copies)."""
    return _load("_b3b_f41_helpers", FIXTURES / "f41" / "f41_helpers.py")


# ---------- a spy on onnxruntime's sessions ----------


def spy_on_sessions(monkeypatch) -> list:
    """Every `onnxruntime.InferenceSession` made from now on is recorded (the session itself);
    sessions are made as usual. Whatever way the options are passed, the test reads them back
    with `session.get_session_options()`."""
    import onnxruntime as ort

    real = ort.InferenceSession
    made: list = []

    class SpySession(real):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            made.append(self)

    monkeypatch.setattr(ort, "InferenceSession", SpySession)
    return made


# ---------- BiRefNet-shaped stand-ins in Neon's shapes ----------


def _save(model, path: Path) -> Path:
    import onnx

    model.ir_version = 8
    onnx.checker.check_model(model)
    onnx.save(model, str(path))
    return path


def _conv(size: int, weights, input_name: str):
    from onnx import TensorProto, helper, numpy_helper

    x = helper.make_tensor_value_info(input_name, TensorProto.FLOAT, [1, 3, size, size])
    w = numpy_helper.from_array(np.asarray(weights, np.float32).reshape(1, 3, 1, 1), "w")
    node = helper.make_node("Conv", [input_name, "w"], ["final_raw"], kernel_shape=[1, 1])
    return x, w, node


def make_side_outputs_matter_onnx(path: Path, size: int, weights=(0.5, 0.3, 0.2)) -> Path:
    """Two outputs, as multi-output BiRefNet exports give: first a side output (the negated
    weighted sum, 1 x 1 x S x S), then the final matte LAST (the weighted sum of the normalised
    channels, F-56's stand-in, 1 x 1 x S x S)."""
    from onnx import TensorProto, helper

    x, w, conv = _conv(size, weights, "pixel_values")
    final = helper.make_node("Identity", ["final_raw"], ["final_alpha"])
    side = helper.make_node("Neg", ["final_raw"], ["side_alpha"])
    outs = [
        helper.make_tensor_value_info("side_alpha", TensorProto.FLOAT, [1, 1, size, size]),
        helper.make_tensor_value_info("final_alpha", TensorProto.FLOAT, [1, 1, size, size]),
    ]
    graph = helper.make_graph([conv, side, final], "matter_side_outputs", [x], outs, [w])
    return _save(helper.make_model(graph, opset_imports=[helper.make_opsetid("", 17)]), path)


def make_half_size_matter_onnx(path: Path, size: int, weights=(0.5, 0.3, 0.2)) -> Path:
    """One output, 1 x 1 x (S/2) x (S/2): the weighted sum, averaged over 2 x 2 blocks (a matte
    smaller than the model's input, which `.reshape(S, S)` can't take)."""
    from onnx import TensorProto, helper

    x, w, conv = _conv(size, weights, "pixel_values")
    pool = helper.make_node(
        "AveragePool", ["final_raw"], ["alpha"], kernel_shape=[2, 2], strides=[2, 2]
    )
    half = size // 2
    y = helper.make_tensor_value_info("alpha", TensorProto.FLOAT, [1, 1, half, half])
    graph = helper.make_graph([conv, pool], "matter_half_size", [x], [y], [w])
    return _save(helper.make_model(graph, opset_imports=[helper.make_opsetid("", 17)]), path)


def make_two_channel_matter_onnx(path: Path, size: int) -> Path:
    """One output of 1 x 2 x S x S (not a one-channel matte): the input's first two channels."""
    from onnx import TensorProto, helper, numpy_helper

    x = helper.make_tensor_value_info("pixel_values", TensorProto.FLOAT, [1, 3, size, size])
    y = helper.make_tensor_value_info("alpha", TensorProto.FLOAT, [1, 2, size, size])
    starts = numpy_helper.from_array(np.array([0], np.int64), "starts")
    ends = numpy_helper.from_array(np.array([2], np.int64), "ends")
    axes = numpy_helper.from_array(np.array([1], np.int64), "axes")
    node = helper.make_node("Slice", ["pixel_values", "starts", "ends", "axes"], ["alpha"])
    graph = helper.make_graph([node], "matter_two_channels", [x], [y], [starts, ends, axes])
    return _save(helper.make_model(graph, opset_imports=[helper.make_opsetid("", 17)]), path)
