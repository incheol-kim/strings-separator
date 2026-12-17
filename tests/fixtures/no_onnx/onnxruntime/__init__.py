"""Stands in for ONNX Runtime when the tests run with STRINGS_SEPARATOR_TEST_NO_ONNX=1 (tests/conftest.py puts the folder
above this one first on the path, the tests' own and their children's): importing it fails as it does on a computer
ONNX Runtime has no wheel for, so that the tests see the program as it is there."""

raise ModuleNotFoundError("No module named 'onnxruntime' (STRINGS_SEPARATOR_TEST_NO_ONNX is set)", name="onnxruntime")
