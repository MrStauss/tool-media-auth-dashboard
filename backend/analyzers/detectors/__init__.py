"""Pluggable AI-image detector providers."""

from analyzers.detectors.base import Detector, unavailable_result
from analyzers.detectors.factory import get_detector, resolve_provider

__all__ = ["Detector", "get_detector", "resolve_provider", "unavailable_result"]
