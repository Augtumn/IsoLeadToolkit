"""Model age calculations."""
from __future__ import annotations

import logging
import math
from typing import Any, Callable

import numpy as np
from scipy import optimize

from .engine import (
    engine,
    ALBAREDE_MU_STAR,
    ALBAREDE_T0,
    ALBAREDE_X_STAR,
    ALBAREDE_Y_STAR,
    EPSILON,
    calculate_model_slope,
)

logger = logging.getLogger(__name__)


_RATIO_DIFF_FLOOR = 1e-10
_SOLVER_GUARD_VALUE = 1e10
_AGE_SOLVER_XTOL = 1e-6
_AGE_SOLVER_ENDPOINT_MARGIN = 1.0
_AGE_SOLVER_BOUNDS = (-4700e6, 4700e6)
_SOLVER_ZERO_EPSILON: float = 1e-15


def _safe_scalar_denominator(value: float) -> float:
    """Apply shared scalar denominator floor to avoid division singularity.

    Preserves the sign of tiny values: flipping small negative denominators
    to +EPSILON changes the sign of the quotient and can manufacture
    spurious model ages or ±1e50 μ/ω near t ≈ T.
    """
    value = float(value)
    if abs(value) < EPSILON:
        return math.copysign(EPSILON, value)
    return value


def _solve_age_scipy(
    f: Callable[[float], float],
    bounds: tuple[float, float],
    search_points: int = 200,
) -> float | None:
    """Find a root of the age equation with Brent's method.

    Args:
        f (callable): objective f(t) = 0
        bounds (tuple): search interval (t_min, t_max)

    Returns:
        float or None: age in years, or None when the solve fails
    """
    t_min, t_max = bounds
    t_max_safe = t_max - _AGE_SOLVER_ENDPOINT_MARGIN  # avoid the endpoint singularity

    def _eval(val: float) -> float:
        try:
            out = f(val)
            return out if np.isfinite(out) else np.nan
        except Exception as exc:
            logger.debug("Age objective evaluation failed at t=%s: %s", val, exc)
            return np.nan

    try:
        f_min = _eval(t_min)
        f_max = _eval(t_max_safe)

        # If the endpoints bracket a root, solve directly.
        if np.isfinite(f_min) and np.isfinite(f_max) and f_min * f_max <= 0:
            return optimize.brentq(f, t_min, t_max_safe, xtol=_AGE_SOLVER_XTOL)

        # Like R's extendInt: scan the interval for a sign change.
        t_samples = np.linspace(t_min, t_max_safe, search_points)
        f_samples = np.array([_eval(t) for t in t_samples])

        for i in range(len(t_samples) - 1):
            f1, f2 = f_samples[i], f_samples[i + 1]
            if not (np.isfinite(f1) and np.isfinite(f2)):
                continue
            if abs(float(f1)) < _SOLVER_ZERO_EPSILON:
                return t_samples[i]
            if f1 * f2 < 0:
                return optimize.brentq(f, t_samples[i], t_samples[i + 1], xtol=_AGE_SOLVER_XTOL)

        return None
    except Exception as exc:
        logger.warning("Age solver failed over bounds %s: %s", bounds, exc)
        return None


def _stage_age_residual(
    t_years: float,
    s206: float,
    s207: float,
    anchor_206: float,
    anchor_207: float,
    evolution_start: float,
    l238: float,
    l235: float,
    u_ratio: float,
) -> float:
    """Residual of a single-stage model-age equation, for one sample and one time.

    Both stages solve the same shape and differ only in the anchor ratio and the
    time the evolution started, so the equation lives here once. It used to be
    written out four times - scalar and array, single and two stage - and a
    change to the equation would have had to find all four.
    """
    denom = np.exp(l238 * evolution_start) - np.exp(l238 * t_years)
    denom = _safe_scalar_denominator(float(denom))
    num = np.exp(l235 * evolution_start) - np.exp(l235 * t_years)

    if abs(s206 - anchor_206) < _RATIO_DIFF_FLOOR:
        return _SOLVER_GUARD_VALUE

    ratio = (s207 - anchor_207) / (s206 - anchor_206)
    return ratio - u_ratio * num / denom


def _solve_stage_ages(
    Pb206_204_S: Any,
    Pb207_204_S: Any,
    *,
    anchor_206: float,
    anchor_207: float,
    evolution_start: float,
    params: dict[str, Any],
) -> np.ndarray | float | None:
    """Model ages (Ma) for a scalar or an array, one solve per sample.

    A scalar that cannot be solved returns None; an array reports NaN in that
    position. The two conventions are the module's existing contract - callers
    depend on them - so they are kept, in one place.
    """
    l238 = params['lambda_238']
    l235 = params['lambda_235']
    u_ratio = params['U_ratio']

    S206 = np.asarray(Pb206_204_S)
    S207 = np.asarray(Pb207_204_S)

    def _solve(s206: float, s207: float) -> float:
        def f(t: float) -> float:
            return _stage_age_residual(
                t, s206, s207, anchor_206, anchor_207, evolution_start,
                l238, l235, u_ratio,
            )

        t_result = _solve_age_scipy(f, bounds=_AGE_SOLVER_BOUNDS)
        return float(t_result) / 1e6 if t_result is not None else np.nan

    if S206.ndim == 0:
        solved = _solve(float(S206), float(S207))
        return None if np.isnan(solved) else solved

    results = []
    for s206, s207 in zip(S206.ravel(), S207.ravel()):
        if np.isnan(s206) or np.isnan(s207):
            results.append(np.nan)
            continue
        results.append(_solve(s206, s207))
    return np.array(results).reshape(S206.shape)


def calculate_single_stage_age(
    Pb206_204_S: np.ndarray | float,
    Pb207_204_S: np.ndarray | float,
    params: dict[str, Any] | None = None,
    initial_age: float | None = None,
) -> np.ndarray | float | None:
    """Single-stage model age (Holmes-Houtermans / CDT model age).

    Based on:
    (207Pb/204Pb_S - b0) / (206Pb/204Pb_S - a0) =
        (1/137.88) * (e^λ5*T - e^λ5*t) / (e^λ8*T - e^λ8*t)

    Args:
        Pb206_204_S: sample 206Pb/204Pb ratio (scalar or array)
        Pb207_204_S: sample 207Pb/204Pb ratio (scalar or array)
        params: parameter dict (optional)
        initial_age: initial evolution time T (defaults to params['T2'])

    Returns:
        np.ndarray or float: model age (Ma); None (scalar) or NaN (array) when unsolved.
    """
    if params is None:
        params = engine.params
    return _solve_stage_ages(
        Pb206_204_S,
        Pb207_204_S,
        anchor_206=params['a0'],
        anchor_207=params['b0'],
        evolution_start=initial_age if initial_age is not None else params['T2'],
        params=params,
    )


def calculate_two_stage_age(
    Pb206_204_S: np.ndarray | float,
    Pb207_204_S: np.ndarray | float,
    params: dict[str, Any] | None = None,
) -> np.ndarray | float | None:
    """Two-stage model age (Stacey & Kramers).

    Solves the SK stage-2 equation.

    Args:
        Pb206_204_S: sample 206Pb/204Pb ratio
        Pb207_204_S: sample 207Pb/204Pb ratio

    Returns:
        np.ndarray or float: model age (Ma); None (scalar) or NaN (array) when unsolved.
    """
    if params is None:
        params = engine.params
    return _solve_stage_ages(
        Pb206_204_S,
        Pb207_204_S,
        anchor_206=params['a1'],
        anchor_207=params['b1'],
        evolution_start=params['Tsec'],
        params=params,
    )


# =============================================================================
# Albarède & Juteau (1984) T–μ–κ model - model ages
# =============================================================================
# Reference: Albarède, F. & Juteau, M. (1984). GCA 48(1), 207-212.
#       doi:10.1016/0016-7037(84)90364-8
# Constants in engine.py §1.9 (same as ASTR::albarede_juteau_1984()).
#
# AJ84 solves the two growth equations simultaneously for (T_i, μ_i)
# (rootSolve::multiroot in the original script / ASTR):
#     x_i = x0 + μ_i (e^{λT0} − e^{λT_i})
#     y_i = y0 + (μ_i/U)(e^{λ'T0} − e^{λ'T_i})
# This module uses the equivalent 1-D residual after eliminating μ_i
# (agreement within 3.5e-12 Ma under identical constants).
#
# Solve interval T_i ∈ (−4·T0, T0) ≈ (−15.2 Ga, 3.8 Ga):
#   negative ages are legitimate results - a ²⁰⁷Pb/²⁰⁴Pb below the modern
#   reference implies source μ < μ* (relative U depletion); the reference ore
#   library has 407 of 6938 rows with Tmod < 0 (down to −8980 Ma).
#   NaN is returned only when the interval brackets no root (e.g. with
#   206/204 = x*, y is solvable only within (14.06, 22.68)).

_ALBAREDE_SEARCH_POINTS = 400
#: Negative scan span (in units of T0) covering the negative-age branch of the
#: reference growth curve.
_ALBAREDE_NEGATIVE_SPAN = 4.0


def albarede_model_age_residual(
    t_Ma: np.ndarray | float,
    Pb206_204_S: np.ndarray | float,
    Pb207_204_S: np.ndarray | float,
    params: dict[str, Any] | None = None,
) -> np.ndarray | float:
    """Residual of the Albarède & Juteau (1984) model-age equation.

    After eliminating μ_i (s from engine.calculate_model_slope, U = params['U_ratio']):
        f(T_i) = (y_i − y*)/(x_i − x*) − s(T0, T_i)
                 − μ*(e^{λT_i} − 1)/(x_i − x*) · [s(T0, T_i) − s(T_i, 0)]

    Returns the denominator-cleared form g = (x_i − x*)·f: same zeros as f but
    non-singular at x_i = x* (i.e. 206/204 = 18.750, common in practice), where
    it degrades to the limit equation
        (y_i − y*) = μ*(e^{λT_i} − 1)·[s(T0, T_i) − s(T_i, 0)].

    Args:
        t_Ma: model age to solve for (Ma, may be negative)
        Pb206_204_S, Pb207_204_S: sample 206Pb/204Pb and 207Pb/204Pb
        params: parameter dict (optional; must be the AJ84 preset supplying
            U_ratio = 1/137.79)

    Returns:
        np.ndarray or float: residual (dimensionless; = f·(x_i − x*))
    """
    if params is None:
        params = engine.params
    t_years = np.asarray(t_Ma, dtype=float) * 1e6

    x = np.asarray(Pb206_204_S, dtype=float)
    y = np.asarray(Pb207_204_S, dtype=float)
    dx = x - ALBAREDE_X_STAR

    s_t0_t = calculate_model_slope(ALBAREDE_T0, t_years, params)
    s_t_0 = calculate_model_slope(t_years, 0.0, params)

    residual = (
        (y - ALBAREDE_Y_STAR)
        - dx * s_t0_t
        - ALBAREDE_MU_STAR * (np.exp(float(params['lambda_238']) * t_years) - 1.0)
        * (s_t0_t - s_t_0)
    )
    if np.ndim(residual) == 0:
        return float(residual)
    return residual


def _solve_albarede_age_scalar(
    x_i: float,
    y_i: float,
    params: dict[str, Any],
) -> float | None:
    """Solve the model-age equation for one sample; years (may be negative) or None."""
    if not (np.isfinite(x_i) and np.isfinite(y_i)):
        return None

    def _f(t_years: float) -> float:
        try:
            value = float(albarede_model_age_residual(t_years / 1e6, x_i, y_i, params))
        except Exception as exc:  # pragma: no cover - numeric guard
            logger.debug("Albarède age evaluation failed at t=%s: %s", t_years, exc)
            return np.nan
        return value if np.isfinite(value) else np.nan

    t_min = -_ALBAREDE_NEGATIVE_SPAN * ALBAREDE_T0
    try:
        f_low = _f(t_min)
        f_high = _f(ALBAREDE_T0)
        if np.isfinite(f_low) and np.isfinite(f_high) and f_low * f_high <= 0:
            return float(optimize.brentq(_f, t_min, ALBAREDE_T0, xtol=_AGE_SOLVER_XTOL))

        # When the endpoints do not bracket a root, scan sub-intervals for a sign
        # change (the residual is steep near T0).
        grid = np.linspace(t_min, ALBAREDE_T0, _ALBAREDE_SEARCH_POINTS)
        for t_left, t_right in zip(grid[:-1], grid[1:]):
            f_left = _f(float(t_left))
            f_right = _f(float(t_right))
            if not (np.isfinite(f_left) and np.isfinite(f_right)):
                continue
            if f_left == 0.0:
                return float(t_left)
            if f_left * f_right < 0:
                return float(optimize.brentq(_f, float(t_left), float(t_right), xtol=_AGE_SOLVER_XTOL))
        return None
    except Exception as exc:
        logger.warning("Albarède model-age solve failed (x=%s, y=%s): %s", x_i, y_i, exc)
        return None


def calculate_albarede_model_age(
    Pb206_204_S: np.ndarray | float,
    Pb207_204_S: np.ndarray | float,
    params: dict[str, Any] | None = None,
) -> np.ndarray | float | None:
    """Albarède & Juteau (1984) model age T_i (Ma).

    Scalar input returns a scalar (None when unsolvable); array input returns an
    array (NaN where unsolvable). Interval (−4·T0, T0); negative ages are
    legitimate (²⁰⁷Pb/²⁰⁴Pb below the modern reference implies source μ < μ*).

    Args:
        Pb206_204_S, Pb207_204_S: sample 206Pb/204Pb and 207Pb/204Pb
        params: parameter dict (optional; the AJ84 preset supplies
            U_ratio = 1/137.79)

    Returns:
        np.ndarray or float or None: model age (Ma)
    """
    if params is None:
        params = engine.params

    x = np.asarray(Pb206_204_S, dtype=float)
    y = np.asarray(Pb207_204_S, dtype=float)

    if x.ndim == 0:
        t_years = _solve_albarede_age_scalar(float(x), float(y), params)
        return None if t_years is None else t_years / 1e6

    ages = []
    for x_i, y_i in zip(x.ravel(), y.ravel()):
        t_years = _solve_albarede_age_scalar(float(x_i), float(y_i), params)
        ages.append(np.nan if t_years is None else t_years / 1e6)
    return np.array(ages, dtype=float).reshape(x.shape)


def calculate_albarede_age_sensitivity(
    t_Ma: np.ndarray | float | None,
    delta_mu: np.ndarray | float,
    mu_value: np.ndarray | float,
    params: dict[str, Any] | None = None,
) -> np.ndarray | float:
    """Sensitivity of the model age to the reference model T0, dT_i/dT_0 (dimensionless).

        dT_i = (Δμ_i/μ_i) · [λ'e^{λ'T0} − U·λ·s(T0,T_i)·e^{λT0}]
                          / [λ'e^{λ'T_i} − U·λ·s(T0,T_i)·e^{λT_i}] · dT0

    From Albarède et al. (2012) eq. (16) (not listed in AJ84), used as a T0
    sensitivity diagnostic for this model family; U = 1/U_ratio and the
    exponentials are in years. Correctness is verified against the numerical
    derivative obtained by perturbing T0 and re-solving the model age, see
    tests/test_geochemistry_albarede.py.

    Args:
        t_Ma: model age T_i (Ma), may be negative
        delta_mu: Δμ_i = μ_i − μ* (from calculate_albarede_delta_mu)
        mu_value: μ_i
        params: parameter dict (optional)

    Returns:
        np.ndarray or float: dT_i/dT_0; NaN when μ_i is unusable
    """
    if params is None:
        params = engine.params

    l238 = float(params['lambda_238'])
    l235 = float(params['lambda_235'])
    u8u5 = 1.0 / float(params['U_ratio'])

    # Ma -> years (None/NaN stay NaN); signs are preserved - the formula also
    # holds for negative model ages.
    t_years = np.asarray(t_Ma, dtype=float) * 1e6

    delta_mu_arr = np.asarray(delta_mu, dtype=float)
    mu_arr = np.asarray(mu_value, dtype=float)
    mu_safe = np.where(np.abs(mu_arr) < EPSILON, np.copysign(EPSILON, mu_arr), mu_arr)

    s_t0_t = calculate_model_slope(ALBAREDE_T0, t_years, params)
    numerator = l235 * np.exp(l235 * ALBAREDE_T0) - u8u5 * l238 * s_t0_t * np.exp(l238 * ALBAREDE_T0)
    denominator = l235 * np.exp(l235 * t_years) - u8u5 * l238 * s_t0_t * np.exp(l238 * t_years)
    denominator = np.where(
        np.abs(denominator) < EPSILON, np.copysign(EPSILON, denominator), denominator
    )

    result = (delta_mu_arr / mu_safe) * numerator / denominator
    if np.ndim(result) == 0:
        return float(result)
    return result


