"""
Autopilot core package for the Quadrotor LQG Imaging UAV platform.

This package EXTENDS the existing FastAPI + Webots project. It does not replace
backend/, frontend/, or webots/. Higher layers (estimators, mission, GCS)
consume these modules through stable interfaces.
"""

__version__ = "3.0.0"
__phases__ = "3-10"
