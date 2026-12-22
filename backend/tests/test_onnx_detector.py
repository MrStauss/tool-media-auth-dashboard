from __future__ import annotations

import numpy as np
import pytest

from analyzers.detectors.onnx_detector import OnnxDetector, _input_geometry
from tests.conftest import png_bytes


class _FakeInput:
    def __init__(self, shape, name: str = "input"):
        self.shape = shape
        self.name = name


class _FakeSession:
    def __init__(self, shape):
        self._inputs = [_FakeInput(shape)]

    def get_inputs(self):
        return self._inputs


def _prepare(shape, monkeypatch, **env):
    for key, value in env.items():
        if value is None:
            monkeypatch.delenv(key, raising=False)
        else:
            monkeypatch.setenv(key, value)
    detector = OnnxDetector(model_path="", input_size=224)
    tensor, name = detector._prepare_input(
        _FakeSession(shape),
        png_bytes(color=(255, 0, 0), size=(32, 32)),
    )
    return tensor, name


def test_symbolic_nchw_shape_produces_nchw_tensor(monkeypatch):
    tensor, name = _prepare(
        ["batch_size", "num_channels", "height", "width"],
        monkeypatch,
        ONNX_INPUT_LAYOUT=None,
        ONNX_NORMALIZATION=None,
        ONNX_RESIZE_MODE=None,
    )
    assert name == "input"
    assert tensor.shape == (1, 3, 224, 224)
    assert tensor.dtype == np.float32
    height, width, channels_first = _input_geometry(
        ["batch_size", "num_channels", "height", "width"],
        224,
    )
    assert (height, width, channels_first) == (224, 224, True)


def test_none_symbolic_dims_default_to_nchw_and_input_size():
    height, width, channels_first = _input_geometry([None, None, None, None], 224)
    assert (height, width, channels_first) == (224, 224, True)
    height, width, channels_first = _input_geometry([1, 3, None, None], 224)
    assert (height, width, channels_first) == (224, 224, True)


def test_fixed_nhwc_shape_still_produces_nhwc_tensor(monkeypatch):
    tensor, _name = _prepare(
        [1, 224, 224, 3],
        monkeypatch,
        ONNX_INPUT_LAYOUT=None,
        ONNX_NORMALIZATION=None,
    )
    assert tensor.shape == (1, 224, 224, 3)
    height, width, channels_first = _input_geometry([1, 224, 224, 3], 224)
    assert (height, width, channels_first) == (224, 224, False)


@pytest.mark.parametrize(
    ("layout", "expected_shape"),
    [
        ("nchw", (1, 3, 224, 224)),
        ("nhwc", (1, 224, 224, 3)),
    ],
)
def test_onnx_input_layout_override(monkeypatch, layout, expected_shape):
    tensor, _name = _prepare(
        ["batch_size", "num_channels", "height", "width"],
        monkeypatch,
        ONNX_INPUT_LAYOUT=layout,
        ONNX_NORMALIZATION="none",
    )
    assert tensor.shape == expected_shape


@pytest.mark.parametrize(
    ("mode", "expected"),
    [
        (
            "imagenet",
            np.array(
                [
                    (1.0 - 0.485) / 0.229,
                    (0.0 - 0.456) / 0.224,
                    (0.0 - 0.406) / 0.225,
                ],
                dtype=np.float32,
            ),
        ),
        ("half", np.array([1.0, -1.0, -1.0], dtype=np.float32)),
        ("0.5", np.array([1.0, -1.0, -1.0], dtype=np.float32)),
        ("neg1_1", np.array([1.0, -1.0, -1.0], dtype=np.float32)),
        ("none", np.array([1.0, 0.0, 0.0], dtype=np.float32)),
        ("unit", np.array([1.0, 0.0, 0.0], dtype=np.float32)),
    ],
)
def test_onnx_normalization_modes_produce_expected_pixel_ranges(monkeypatch, mode, expected):
    tensor, _name = _prepare(
        ["batch_size", "num_channels", "height", "width"],
        monkeypatch,
        ONNX_INPUT_LAYOUT="nchw",
        ONNX_NORMALIZATION=mode,
        ONNX_RESIZE_MODE="bilinear",
    )
    assert tensor.shape == (1, 3, 224, 224)
    pixel = tensor[0, :, 0, 0]
    np.testing.assert_allclose(pixel, expected, rtol=0, atol=1e-6)
    np.testing.assert_allclose(tensor[0, :, 100, 100], expected, rtol=0, atol=1e-6)
    if mode == "half":
        assert float(tensor.min()) >= -1.0 - 1e-6
        assert float(tensor.max()) <= 1.0 + 1e-6
    if mode == "none":
        assert float(tensor.min()) >= 0.0 - 1e-6
        assert float(tensor.max()) <= 1.0 + 1e-6
