"""Numerical study of a BMAP/G/1 queue using the textbook algorithms.

Main implementation: PH or deterministic service, Y_l/V_m matrices,
Newts' G-matrix method for embedded-chain stationary probabilities,
and recurrence for arbitrary-time probabilities p(i).

Dependencies: numpy, scipy, matplotlib (matplotlib is needed only for plots).
"""
from __future__ import annotations

from dataclasses import dataclass
from itertools import permutations
from math import factorial, sqrt
from typing import Iterable, Sequence

import numpy as np
from numpy.typing import NDArray
from scipy.linalg import solve, expm
from scipy.stats import poisson

Array = NDArray[np.float64]


def as_row(v: Array) -> Array:
    return np.asarray(v, dtype=float).reshape(1, -1)


def ones(n: int) -> Array:
    return np.ones((n, 1), dtype=float)


def right_solve(A: Array, B: Array) -> Array:
    """Return B @ inv(A), avoiding an explicit inverse."""
    return solve(A.T, B.T, assume_a="gen").T


def stationary_row(Q: Array, tol: float = 1e-10) -> Array:
    """Stationary row vector theta for an irreducible generator/stochastic matrix."""
    Q = np.asarray(Q, dtype=float)
    n = Q.shape[0]
    A = Q.T.copy()
    b = np.zeros(n)
    A[-1, :] = 1.0
    b[-1] = 1.0
    try:
        x = solve(A, b)
    except Exception:
        x, *_ = np.linalg.lstsq(A, b, rcond=None)
    x[np.abs(x) < tol] = 0.0
    if np.min(x) < -1e-7:
        raise ValueError(f"Stationary vector has negative components: {x}")
    x = np.maximum(x, 0.0)
    x /= x.sum()
    return x.reshape(1, -1)


def validate_bmap(D: Sequence[Array], tol: float = 1e-9) -> tuple[int, Array]:
    if len(D) < 2:
        raise ValueError("Need D_0 and at least D_1.")
    D = [np.asarray(x, dtype=float) for x in D]
    d = D[0].shape[0]
    if any(x.shape != (d, d) for x in D):
        raise ValueError("All D_k must be square matrices of the same size.")
    if np.any(np.diag(D[0]) >= 0):
        raise ValueError("The diagonal of D_0 must be strictly negative.")
    off_D0 = D[0].copy()
    np.fill_diagonal(off_D0, 0.0)
    if np.min(off_D0) < -tol:
        raise ValueError("The off-diagonal entries of D_0 must be nonnegative.")
    for k in range(1, len(D)):
        if np.min(D[k]) < -tol:
            raise ValueError(f"D_{k} must be elementwise nonnegative.")
    Q = sum(D)
    if np.max(np.abs(Q @ ones(d))) > 1e-7:
        raise ValueError("BMAP validity check failed: (sum_k D_k) e must equal zero.")
    off = Q.copy()
    np.fill_diagonal(off, 0.0)
    if np.min(off) < -tol:
        raise ValueError("D(1)=sum D_k is not a valid Markov generator.")
    return d, Q


def bmap_characteristics(D: Sequence[Array]) -> dict[str, float | Array]:
    """Book formulas (3.9)-(3.14): lambda, group rate, Tg, CVg^2 and c_cor."""
    d, Q = validate_bmap(D)
    e = ones(d)
    theta = stationary_row(Q)
    Dprime1 = sum(k * D[k] for k in range(1, len(D)))
    lam = float((theta @ Dprime1 @ e)[0, 0])
    lambda_g = float((-theta @ D[0] @ e)[0, 0])
    if lam <= 0 or lambda_g <= 0:
        raise ValueError("Arrival intensities must be positive.")
    A = -D[0]
    Ainv_e = solve(A, e)
    Tg = 1.0 / lambda_g
    Tg2 = 2.0 * float((theta @ Ainv_e)[0, 0]) / lambda_g
    variance = Tg2 - Tg * Tg
    if variance <= 0:
        variance = max(variance, 0.0)
    cv2 = variance / (Tg * Tg)
    dsum = sum(D[1:])
    cross = float((theta @ solve(A, dsum @ Ainv_e))[0, 0])
    corr = (cross / lambda_g - 1.0 / (lambda_g * lambda_g)) / variance if variance > 0 else 0.0
    return {
        "theta": theta,
        "Q": Q,
        "lambda": lam,
        "lambda_g": lambda_g,
        "T_g": Tg,
        "v": variance,
        "cv_g2": cv2,
        "c_cor": corr,
    }


def service_moments_ph(beta: Array, S: Array, order: int = 2) -> list[float]:
    beta = as_row(beta)
    S = np.asarray(S, dtype=float)
    M = S.shape[0]
    e = ones(M)
    A = -S
    powers = [e]
    for _ in range(order):
        powers.append(solve(A, powers[-1]))
    return [float(factorial(k) * (beta @ powers[k])[0, 0]) for k in range(1, order + 1)]


def make_exponential_service(mean: float) -> tuple[Array, Array]:
    mu = 1.0 / mean
    return np.array([1.0]), np.array([[-mu]])


def make_erlang_service(mean: float, phases: int = 2) -> tuple[Array, Array]:
    if phases < 2:
        return make_exponential_service(mean)
    rate = phases / mean
    beta = np.zeros(phases)
    beta[0] = 1.0
    S = np.zeros((phases, phases))
    for i in range(phases):
        S[i, i] = -rate
        if i < phases - 1:
            S[i, i + 1] = rate
    return beta, S


def make_hyperexponential_service(mean: float, cv2: float = 2.0) -> tuple[Array, Array]:
    """Balanced two-branch hyperexponential; representable for 1 < cv^2 < 3."""
    if not (1.0 < cv2 < 3.0):
        raise ValueError("Balanced H2 helper requires 1 < cv^2 < 3; use another PH fit outside this range.")
    d = sqrt((cv2 - 1.0) / 2.0)
    branch_means = np.array([mean * (1.0 + d), mean * (1.0 - d)])
    beta = np.array([0.5, 0.5])
    S = np.diag(-1.0 / branch_means)
    return beta, S


def make_mmpp_batch_bmap(switch_scale: float = 1.0) -> list[Array]:
    """Two-state BMAP example (group sizes 1 or 2), same mean request rate for all scales.

    Phase transition rates: 0->1 = 0.4*scale, 1->0 = 0.6*scale.
    Group arrival rates in phases: 1 and 3.
    Batch probabilities: phase 0: (0.8, 0.2); phase 1: (0.2, 0.8).
    """
    if switch_scale <= 0:
        raise ValueError("switch_scale must be positive.")
    a, b = 0.4 * switch_scale, 0.6 * switch_scale
    Q = np.array([[-a, a], [b, -b]], dtype=float)
    group_rates = np.array([1.0, 3.0])
    Lambda = np.diag(group_rates)
    D0 = Q - Lambda
    D1 = np.diag(group_rates * np.array([0.8, 0.2]))
    D2 = np.diag(group_rates * np.array([0.2, 0.8]))
    return [D0, D1, D2]


def make_two_state_bmap(switch_scale: float = 1.0, contrast: float = 0.4,
                        mean_group_rate: float = 1.8,
                        probability_single: float = 0.7) -> list[Array]:
    """Two-state BMAP/BMMAP family with a controlled phase-rate contrast.

    The phase generator has stationary probabilities (0.6, 0.4). The
    phase-specific group rates are chosen so their stationary mean equals
    mean_group_rate for every contrast. Groups have size 1 with probability
    probability_single and size 2 otherwise. Therefore lambda is unchanged
    when switch_scale/contrast change, while c_cor and Var(T_g)/E[T_g]^2 vary.
    """
    if switch_scale <= 0 or mean_group_rate <= 0:
        raise ValueError("switch_scale and mean_group_rate must be positive.")
    if not (0.0 <= contrast < 1.0):
        raise ValueError("contrast must be in [0, 1).")
    if not (0.0 <= probability_single <= 1.0):
        raise ValueError("probability_single must be in [0, 1].")
    a, b = 0.4 * switch_scale, 0.6 * switch_scale
    Q = np.array([[-a, a], [b, -b]], dtype=float)
    # With theta=(0.6,0.4), this choice keeps theta @ rates = mean_group_rate.
    group_rates = mean_group_rate * np.array([1.0 - contrast, 1.0 + 1.5 * contrast])
    Lambda = np.diag(group_rates)
    D0 = Q - Lambda
    D1 = np.diag(group_rates * probability_single)
    D2 = np.diag(group_rates * (1.0 - probability_single))
    return [D0, D1, D2]


def scale_bmap_to_lambda(D: Sequence[Array], target_lambda: float) -> list[Array]:
    """Scale all BMAP intensities so the request rate equals target_lambda."""
    if target_lambda <= 0:
        raise ValueError("target_lambda must be positive.")
    current = float(bmap_characteristics(D)["lambda"])
    factor = target_lambda / current
    return [factor * np.asarray(block, dtype=float) for block in D]


def embedded_stability_metric(Y: Sequence[Array]) -> float:
    """Compute x Y'(1)e from textbook condition (3.66)."""
    d = Y[0].shape[0]
    Y1 = sum(Y)
    x = stationary_row(Y1 - np.eye(d))
    Yprime1 = sum(k * Y[k] for k in range(1, len(Y)))
    return float((x @ Yprime1 @ ones(d))[0, 0])


def _get_D(D: Sequence[Array], k: int, d: int) -> Array:
    return D[k] if 0 <= k < len(D) else np.zeros((d, d))


def uniformization_K(D: Sequence[Array], max_n: int, max_j: int) -> list[list[Array]]:
    """Matrices K_n^(j) via textbook recurrence (3.8)."""
    d, _ = validate_bmap(D)
    I = np.eye(d)
    theta_tilde = float(np.max(-np.diag(D[0])))
    if theta_tilde <= 0:
        raise ValueError("Uniformization rate must be positive.")
    A = I + D[0] / theta_tilde
    K = [[np.zeros((d, d)) for _ in range(max_j + 1)] for _ in range(max_n + 1)]
    K[0][0] = I.copy()
    for j in range(max_j):
        K[0][j + 1] = K[0][j] @ A
        for n in range(1, max_n + 1):
            accum = np.zeros((d, d))
            for i in range(n):
                accum += K[i][j] @ _get_D(D, n - i, d)
            K[n][j + 1] = accum / theta_tilde + K[n][j] @ A
    return K


def compute_Y_deterministic(D: Sequence[Array], T: float, tol: float = 1e-12,
                            max_arrivals: int = 300) -> list[Array]:
    """Y_l for deterministic service using (3.7)-(3.8) and gamma_j Poisson weights."""
    d, _ = validate_bmap(D)
    theta_tilde = float(np.max(-np.diag(D[0])))
    mean_poisson = theta_tilde * T
    max_j = int(max(30, poisson.ppf(1.0 - tol, mean_poisson)))
    K = uniformization_K(D, max_arrivals, max_j)
    weights = poisson.pmf(np.arange(max_j + 1), mean_poisson)
    target_sum = expm(sum(D) * T)
    Y = []
    for n in range(max_arrivals + 1):
        block = np.zeros((d, d))
        for j, w in enumerate(weights):
            block += w * K[n][j]
        Y.append(block)
        mass = sum(Y)
        tail = target_sum - mass
        if np.max(np.abs(tail)) < tol:
            break
    else:
        raise RuntimeError("Y_l tail did not converge; increase max_arrivals.")
    # Absorb tiny numerical truncation error in the last retained block.
    Y[-1] += target_sum - sum(Y)
    return Y


def compute_Y_ph(D: Sequence[Array], beta: Array, S: Array, tol: float = 1e-12,
                 max_arrivals: int = 300) -> list[Array]:
    """Y_l via the PH formulas (3.18)-(3.20)."""
    d, _ = validate_bmap(D)
    beta = as_row(beta)
    S = np.asarray(S, dtype=float)
    M = S.shape[0]
    if beta.shape != (1, M) or S.shape != (M, M):
        raise ValueError("Incompatible beta and S dimensions.")
    if np.max(np.abs(beta.sum() - 1.0)) > 1e-9:
        raise ValueError("PH initial vector beta must sum to 1.")
    if np.any(beta < 0):
        raise ValueError("PH beta must be nonnegative.")
    S0 = -S @ ones(M)
    if np.min(S0) < -1e-9:
        raise ValueError("S must be a transient subgenerator: -S e >= 0.")
    A = np.kron(D[0], np.eye(M)) + np.kron(np.eye(d), S)
    rhs0 = np.kron(np.eye(d), beta)
    Z0 = -right_solve(A, rhs0)
    end = np.kron(np.eye(d), S0)
    Q = sum(D)
    A_sum = np.kron(Q, np.eye(M)) + np.kron(np.eye(d), S)
    target_sum = rhs0 @ np.linalg.inv(-A_sum) @ end
    Z: list[Array] = [Z0]
    Y: list[Array] = [Z0 @ end]
    for ell in range(1, max_arrivals + 1):
        accum = np.zeros((d, d * M))
        for i in range(ell):
            D_block = np.kron(_get_D(D, ell - i, d), np.eye(M))
            accum += Z[i] @ D_block
        Z_ell = -right_solve(A, accum)
        Z.append(Z_ell)
        Y.append(Z_ell @ end)
        tail = target_sum - sum(Y)
        if np.max(np.abs(tail)) < tol:
            break
    else:
        raise RuntimeError("Y_l tail did not converge; increase max_arrivals.")
    Y[-1] += target_sum - sum(Y)
    return Y


def compute_V(D: Sequence[Array], Y: Sequence[Array], max_m: int | None = None) -> list[Array]:
    """Boundary blocks V_m via formula (4.2).

    If max_m is omitted, include the full finite support implied by the
    retained Y blocks and the largest nonzero batch size in D.
    """
    d, _ = validate_bmap(D)
    nonzero_batch_sizes = [k for k in range(1, len(D)) if np.any(np.abs(D[k]) > 0)]
    max_batch = max(nonzero_batch_sizes, default=1)
    if max_m is None:
        max_m = len(Y) - 1 + max_batch - 1
    inv_factor = np.linalg.inv(-D[0])
    zero = np.zeros((d, d))
    V: list[Array] = []
    for m in range(max_m + 1):
        accum = np.zeros((d, d))
        for k in range(1, m + 2):
            y_index = m + 1 - k
            y_block = Y[y_index] if 0 <= y_index < len(Y) else zero
            accum += _get_D(D, k, d) @ y_block
        V.append(inv_factor @ accum)
    return V


def _matrix_powers(G: Array, max_power: int) -> list[Array]:
    d = G.shape[0]
    powers = [np.eye(d)]
    for _ in range(max_power):
        powers.append(powers[-1] @ G)
    return powers


def solve_G_matrix(Y: Sequence[Array], tol: float = 1e-12, max_iter: int = 100000) -> tuple[Array, int, float]:
    """Minimal nonnegative solution of G=sum_j Y_j G^j (book eq. 3.92)."""
    d = Y[0].shape[0]
    I = np.eye(d)
    if len(Y) < 2:
        raise ValueError("At least Y_0 and Y_1 are required.")
    left = I - Y[1]
    G = np.zeros((d, d))
    for it in range(1, max_iter + 1):
        powers = _matrix_powers(G, len(Y) - 1)
        rhs = np.zeros((d, d))
        for j, Yj in enumerate(Y):
            if j != 1:
                rhs += Yj @ powers[j]
        G_new = solve(left, rhs)
        G_new[np.abs(G_new) < 1e-14] = 0.0
        err = float(np.max(np.abs(G_new - G)))
        G = G_new
        if err < tol:
            residual = float(np.max(np.abs(G - sum(Y[j] @ _matrix_powers(G, len(Y)-1)[j] for j in range(len(Y))))))
            return G, it, residual
    raise RuntimeError("G iteration did not converge; try lower load or higher max_iter.")


def P_block(i: int, j: int, Y: Sequence[Array], V: Sequence[Array]) -> Array:
    d = Y[0].shape[0]
    if i == 0:
        return V[j] if j < len(V) else np.zeros((d, d))
    if j < i - 1:
        return np.zeros((d, d))
    ell = j - i + 1
    return Y[ell] if ell < len(Y) else np.zeros((d, d))


def stationary_from_G(Y: Sequence[Array], V: Sequence[Array], levels: int = 80,
                       tol_G: float = 1e-12, max_iter_G: int = 100000) -> tuple[list[Array], dict]:
    """Book algorithm on pp. 171-174: G, Pbar, Phi, pi_0, pi_i."""
    d = Y[0].shape[0]
    I = np.eye(d)
    e = ones(d)
    G, iterations, G_resid = solve_G_matrix(Y, tol=tol_G, max_iter=max_iter_G)
    Gpow = _matrix_powers(G, len(Y) + levels + 2)

    Pbar: dict[tuple[int, int], Array] = {}
    for i in range(levels + 1):
        for ell in range(i, levels + 1):
            block = P_block(i, ell, Y, V).copy()
            n_stop = max(len(V), i + len(Y) - 1)
            for n in range(ell + 1, n_stop):
                block += P_block(i, n, Y, V) @ Gpow[n - ell]
            Pbar[(i, ell)] = block

    Phi: list[Array] = [I]
    for ell in range(1, levels + 1):
        accum = Pbar[(0, ell)].copy()
        for i in range(1, ell):
            accum += Phi[i] @ Pbar[(i, ell)]
        Phi_ell = right_solve(I - Pbar[(ell, ell)], accum)
        Phi.append(Phi_ell)

    P00 = Pbar[(0, 0)]
    q = stationary_row(P00 - I)
    sum_phi_e = sum((ph @ e for ph in Phi), start=np.zeros((d, 1)))
    norm = float((q @ sum_phi_e)[0, 0])
    pi0 = q / norm
    pi = [pi0 @ ph for ph in Phi]
    cumulative = sum(float((x @ e)[0, 0]) for x in pi)
    info = {
        "G": G,
        "G_iterations": iterations,
        "G_residual": G_resid,
        "Pbar00_row_sum_error": float(np.max(np.abs(P00 @ e - e))),
        "embedded_mass_truncated": cumulative,
    }
    return pi, info


def stationary_from_root_method(Y: Sequence[Array], V: Sequence[Array], levels: int = 80,
                                 root_tol: float = 1e-5) -> tuple[list[Array], dict]:
    """Textbook generating-function method (pp. 159-166), simple roots only.

    The determinant polynomial is built from truncated Y_l. This method is
    numerically sensitive to multiple/clustered roots, exactly as discussed
    in the book; the G-matrix method is recommended as the main calculation.
    """
    d = Y[0].shape[0]
    if d > 4:
        raise NotImplementedError("Root-based polynomial method is limited to d<=4.")
    # Build polynomial matrix coefficients A(z)=zI-Y(z) and H(z)=zV(z)-Y(z).
    y_len = len(Y)
    v_len = len(V)
    deg = max(y_len, v_len + 1) + 1
    Acoef = np.zeros((deg, d, d), dtype=float)
    Hcoef = np.zeros((deg, d, d), dtype=float)
    for k, block in enumerate(Y):
        Acoef[k] -= block
        Hcoef[k] -= block
    for k, block in enumerate(V):
        Hcoef[k + 1] += block
    Acoef[1] += np.eye(d)

    def padd(a: Array, b: Array) -> Array:
        n = max(len(a), len(b)); c = np.zeros(n, dtype=complex)
        c[:len(a)] += a; c[:len(b)] += b
        return c
    def pmul(a: Array, b: Array) -> Array:
        return np.polynomial.polynomial.polymul(a, b)
    def pscale(a: Array, s: float) -> Array:
        return np.asarray(a) * s
    def det_poly(M: list[list[Array]]) -> Array:
        n = len(M); out = np.array([0.0], dtype=complex)
        for perm in permutations(range(n)):
            inversions = sum(perm[i] > perm[j] for i in range(n) for j in range(i+1, n))
            term = np.array([1.0], dtype=complex)
            for i in range(n):
                term = pmul(term, M[i][perm[i]])
            out = padd(out, pscale(term, -1.0 if inversions % 2 else 1.0))
        return out
    A_poly = [[Acoef[:, i, j].astype(complex) for j in range(d)] for i in range(d)]
    H_poly = [[Hcoef[:, i, j].astype(complex) for j in range(d)] for i in range(d)]
    detA = det_poly(A_poly)
    while len(detA) > 2 and abs(detA[-1]) < 1e-14 * max(1.0, np.max(np.abs(detA))):
        detA = detA[:-1]
    roots = np.polynomial.polynomial.polyroots(detA)
    inside = [z for z in roots if abs(z) < 1.0 - root_tol and abs(z - 1.0) > root_tol]
    inside.sort(key=lambda z: (z.real, z.imag))
    if len(inside) != d - 1:
        raise RuntimeError(
            f"Expected {d-1} roots inside unit disk excluding z=1, found {len(inside)}. "
            "Try more Y terms or use the G-matrix method."
        )

    # Polynomial adjugate: adj(A)[i,j] = cofactor[j,i].
    adj: list[list[Array]] = [[np.array([0.0], dtype=complex) for _ in range(d)] for _ in range(d)]
    if d == 1:
        adj[0][0] = np.array([1.0], dtype=complex)
    else:
        for i in range(d):
            for j in range(d):
                minor = [[A_poly[r][c] for c in range(d) if c != i]
                         for r in range(d) if r != j]
                sign = -1.0 if (i + j) % 2 else 1.0
                adj[i][j] = pscale(det_poly(minor), sign)

    def peval(p: Array, z: complex) -> complex:
        return np.polynomial.polynomial.polyval(z, p)
    def matrix_eval(M: list[list[Array]], z: complex) -> Array:
        return np.array([[peval(M[i][j], z) for j in range(d)] for i in range(d)], dtype=complex)

    rows = []
    rhs = []
    for z in inside:
        Hz = matrix_eval(H_poly, z)
        Adjz = matrix_eval(adj, z)
        # Equation pi_0 H(z) adj(zI-Y(z)) e_1 = 0 (simple-root form).
        rows.append((Hz @ Adjz)[:, 0])
        rhs.append(0.0)

    # Compute derivative at z=1 of H(z) adj(A(z)) e and det(A(z)).
    C_poly = [[np.array([0.0], dtype=complex) for _ in range(d)] for _ in range(d)]
    for i in range(d):
        for j in range(d):
            for k in range(d):
                C_poly[i][j] = padd(C_poly[i][j], pmul(H_poly[i][k], adj[k][j]))
    g = np.zeros(d, dtype=complex)
    for j in range(d):
        for col in range(d):
            deriv = np.polynomial.polynomial.polyder(C_poly[j][col])
            g[j] += peval(deriv, 1.0)
    det_deriv = peval(np.polynomial.polynomial.polyder(detA), 1.0)
    rows.append(g)
    rhs.append(det_deriv)
    Msys = np.vstack(rows)
    bsys = np.asarray(rhs, dtype=complex)
    pi0_col = np.linalg.solve(Msys, bsys)
    if np.max(np.abs(pi0_col.imag)) > 1e-6:
        raise RuntimeError("Root method returned a non-negligible imaginary pi_0.")
    pi0 = pi0_col.real.reshape(1, -1)
    if np.min(pi0) < -1e-7:
        raise RuntimeError(f"Root method returned negative pi_0: {pi0}")
    pi0 = np.maximum(pi0, 0.0)

    # Textbook recurrence (3.80): subtractive, may be less stable than G method.
    if np.linalg.cond(Y[0]) > 1e12:
        raise np.linalg.LinAlgError("Y_0 is singular/ill-conditioned; use the G-matrix method.")
    pi: list[Array] = [pi0]
    Y0inv = np.linalg.inv(Y[0])
    for ell in range(levels):
        accum = pi[ell] - pi0 @ V[ell]
        for i in range(1, ell + 1):
            accum -= pi[i] @ (Y[ell - i + 1] if ell - i + 1 < len(Y) else np.zeros((d, d)))
        pi_next = accum @ Y0inv
        pi.append(pi_next)
    mass = sum(float((x @ ones(d))[0, 0]) for x in pi)
    info = {"roots_inside": inside, "embedded_mass_truncated": mass}
    return pi, info


def arbitrary_time_probabilities(D: Sequence[Array], lam: float, pi: Sequence[Array],
                                 levels: int = 80) -> list[Array]:
    """p(i) via textbook equations (4.12)-(4.13). pi must include levels+1."""
    d, _ = validate_bmap(D)
    if len(pi) < levels + 2:
        raise ValueError("Need pi_0,...,pi_(levels+1) for p(0),...,p(levels).")
    A = -D[0]
    p: list[Array] = [lam * pi[0] @ np.linalg.inv(A)]
    for i in range(levels):
        accum = np.zeros((1, d))
        for j in range(i + 1):
            accum += p[j] @ _get_D(D, i + 1 - j, d)
        accum -= lam * (pi[i] - pi[i + 1])
        p.append(right_solve(A, accum))
    return p


def summarize_solution(D: Sequence[Array], service_mean: float, pi: Sequence[Array],
                       p: Sequence[Array], embedded_info: dict) -> dict:
    stats = bmap_characteristics(D)
    lam = float(stats["lambda"])
    rho = lam * service_mean
    e = ones(D[0].shape[0])
    L = sum(i * float((p_i @ e)[0, 0]) for i, p_i in enumerate(p))
    total_p = sum(float((p_i @ e)[0, 0]) for p_i in p)
    return {
        **stats,
        "rho": rho,
        "L": L,
        "prob_empty": float((p[0] @ e)[0, 0]),
        "p_total_truncated": total_p,
        **embedded_info,
    }


def run_case(D: Sequence[Array], service: tuple, levels: int = 80,
             tol: float = 1e-12, max_levels: int = 320,
             mass_tol: float = 2e-6) -> tuple[dict, list[Array], list[Array], list[Array]]:
    """Solve one BMAP/G/1 case, expanding the level cutoff if needed.

    service=('PH', beta, S) or ('D', T). The cutoff is increased until the
    arbitrary-time probabilities sum to one within mass_tol, or max_levels
    is reached. This is important near heavy traffic, where the queue tail
    decays slowly.
    """
    stats = bmap_characteristics(D)
    if service[0] == "PH":
        beta, S = service[1], service[2]
        moments = service_moments_ph(beta, S, order=2)
        b1 = moments[0]
        cv2 = moments[1] / (b1 * b1) - 1.0
        Y = compute_Y_ph(D, beta, S, tol=tol)
    elif service[0] == "D":
        T = float(service[1])
        b1 = T
        cv2 = 0.0
        Y = compute_Y_deterministic(D, T, tol=tol)
    else:
        raise ValueError("Service must be ('PH', beta, S) or ('D', T).")
    lam = float(stats["lambda"])
    rho = lam * b1
    if rho >= 1.0:
        raise ValueError(f"No stationary distribution: rho=lambda*b1={rho:.6g} >= 1.")
    stability_metric = embedded_stability_metric(Y)
    if stability_metric >= 1.0:
        raise ValueError(f"Embedded-chain stability condition fails: xY'(1)e={stability_metric:.6g} >= 1.")
    if abs(stability_metric - rho) > 2e-6:
        raise ValueError(
            f"Stability checks disagree: lambda*b1={rho:.8g}, xY'(1)e={stability_metric:.8g}. "
            "Check the input matrices and service representation."
        )
    max_batch = max((k for k in range(1, len(D)) if np.any(np.abs(D[k]) > 0)), default=1)
    V_support = compute_V(D, Y, max_m=len(Y) - 1 + max_batch - 1)
    current_levels = max(10, int(levels))
    max_levels = max(current_levels, int(max_levels))
    while True:
        pi, info = stationary_from_G(Y, V_support, levels=current_levels + 1)
        p = arbitrary_time_probabilities(D, lam, pi, levels=current_levels)
        p_total = sum(float((p_i @ ones(D[0].shape[0]))[0, 0]) for p_i in p)
        info["levels_used"] = current_levels
        info["p_total_truncated"] = p_total
        if abs(p_total - 1.0) <= mass_tol or current_levels >= max_levels:
            break
        current_levels = min(max_levels, max(current_levels + 40, int(np.ceil(current_levels * 1.5))))
    result = summarize_solution(D, b1, pi, p, info)
    result["service_mean"] = b1
    result["service_cv2"] = cv2
    result["embedded_stability_metric"] = stability_metric
    result["Y_blocks"] = len(Y)
    result["V_row_sum_error"] = float(np.max(np.abs(sum(V_support) @ ones(D[0].shape[0]) - ones(D[0].shape[0]))))
    result["mass_tolerance_met"] = abs(result["p_total_truncated"] - 1.0) <= mass_tol
    return result, pi, p, Y


def run_traffic_experiment(output_dir: str = ".", levels: int = 100,
                           lambdas: Sequence[float] = (0.8, 1.8, 2.8, 3.8, 4.8)) -> list[dict]:
    """Experiment 1: change BMAP correlation/inter-group CV at fixed lambda."""
    from pathlib import Path
    import csv
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    service_mean = 0.15
    beta, S = make_exponential_service(service_mean)
    service = ("PH", beta, S)
    flow_specs = [
        ("слабая модуляция", 2.0, 0.2),
        ("средняя модуляция", 0.8, 0.4),
        ("сильная модуляция", 0.35, 0.65),
    ]
    rows: list[dict] = []
    for label, switch_scale, contrast in flow_specs:
        base_D = make_two_state_bmap(switch_scale=switch_scale, contrast=contrast)
        base_stats = bmap_characteristics(base_D)
        for lam in lambdas:
            D = scale_bmap_to_lambda(base_D, float(lam))
            result, _, _, _ = run_case(D, service, levels=levels, tol=1e-11)
            rows.append({
                "flow": label,
                "switch_scale": switch_scale,
                "contrast": contrast,
                "lambda": result["lambda"],
                "lambda_g": result["lambda_g"],
                "c_cor": result["c_cor"],
                "cv_g2": result["cv_g2"],
                "rho": result["rho"],
                "L": result["L"],
                "p_total_truncated": result["p_total_truncated"],
                "embedded_mass_truncated": result["embedded_mass_truncated"],
                "levels_used": result["levels_used"],
                "mass_tolerance_met": result["mass_tolerance_met"],
            })
    csv_path = out / "experiment_1_traffic.csv"
    with csv_path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader(); writer.writerows(rows)

    fig, ax = plt.subplots(figsize=(8, 5))
    for label, _, _ in flow_specs:
        subset = [r for r in rows if r["flow"] == label]
        ax.plot([r["lambda"] for r in subset], [r["L"] for r in subset], marker="o", label=label)
    ax.set_xlabel("Интенсивность потока заявок λ")
    ax.set_ylabel("Среднее число заявок L")
    ax.set_title("Эксперимент 1. Влияние характеристик BMAP-потока")
    ax.grid(True, alpha=0.3); ax.legend()
    fig.tight_layout(); fig.savefig(out / "experiment_1_traffic.png", dpi=180); plt.close(fig)
    return rows


def run_service_experiment(output_dir: str = ".", levels: int = 100,
                           lambdas: Sequence[float] = (0.8, 1.8, 2.8, 3.8, 4.8)) -> list[dict]:
    """Experiment 2: change service-time variability with fixed mean."""
    from pathlib import Path
    import csv
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    service_mean = 0.15
    base_D = make_two_state_bmap(switch_scale=0.8, contrast=0.4)
    service_specs = [
        ("D: постоянное", ("D", service_mean)),
        ("PH: Эрланг-4, c²=0.25", ("PH",) + make_erlang_service(service_mean, phases=4)),
        ("M: экспоненциальное, c²=1", ("PH",) + make_exponential_service(service_mean)),
        ("PH: гиперэкспоненциальное, c²=2", ("PH",) + make_hyperexponential_service(service_mean, cv2=2.0)),
    ]
    rows: list[dict] = []
    for label, service in service_specs:
        for lam in lambdas:
            D = scale_bmap_to_lambda(base_D, float(lam))
            result, _, _, _ = run_case(D, service, levels=levels, tol=1e-11)
            rows.append({
                "service": label,
                "lambda": result["lambda"],
                "service_mean": result["service_mean"],
                "service_cv2": result["service_cv2"],
                "rho": result["rho"],
                "L": result["L"],
                "p_total_truncated": result["p_total_truncated"],
                "embedded_mass_truncated": result["embedded_mass_truncated"],
                "levels_used": result["levels_used"],
                "mass_tolerance_met": result["mass_tolerance_met"],
            })
    csv_path = out / "experiment_2_service.csv"
    with csv_path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader(); writer.writerows(rows)

    fig, ax = plt.subplots(figsize=(8, 5))
    for label, _ in service_specs:
        subset = [r for r in rows if r["service"] == label]
        ax.plot([r["lambda"] for r in subset], [r["L"] for r in subset], marker="o", label=label)
    ax.set_xlabel("Интенсивность потока заявок λ")
    ax.set_ylabel("Среднее число заявок L")
    ax.set_title("Эксперимент 2. Влияние распределения времени обслуживания")
    ax.grid(True, alpha=0.3); ax.legend(fontsize=8)
    fig.tight_layout(); fig.savefig(out / "experiment_2_service.png", dpi=180); plt.close(fig)
    return rows


def run_root_method_check() -> None:
    """Compare algorithms 7.1 and 7.2 on the small demonstration model."""
    D = make_mmpp_batch_bmap(switch_scale=1.0)
    beta, S = make_exponential_service(mean=0.15)
    Y = compute_Y_ph(D, beta, S, tol=1e-10)
    V = compute_V(D, Y, max_m=60)
    pi_G, _ = stationary_from_G(Y, V, levels=60)
    pi_root, root_info = stationary_from_root_method(Y, V, levels=60, root_tol=1e-4)
    print("Root method vs G-matrix method (demonstration case)")
    print("Roots inside unit circle:", root_info["roots_inside"])
    print("pi_0 from G:", pi_G[0])
    print("pi_0 from roots:", pi_root[0])
    print("max |difference|:", float(np.max(np.abs(pi_G[0] - pi_root[0]))))
    print("Note: root method is implemented for simple roots and d<=4; use G as the main method.")


def run_demo() -> None:
    np.set_printoptions(precision=6, suppress=True)
    D = make_mmpp_batch_bmap(switch_scale=1.0)
    beta, S = make_exponential_service(mean=0.15)
    result, pi, p, Y = run_case(D, ("PH", beta, S), levels=60)
    result["embedded_stability_metric"] = embedded_stability_metric(Y)
    print("BMAP/G/1 control calculation (self-generated valid parameters)")
    for key in ["lambda", "lambda_g", "T_g", "cv_g2", "c_cor", "service_mean", "service_cv2",
                "rho", "embedded_stability_metric", "prob_empty", "L", "p_total_truncated",
                "G_iterations", "G_residual", "embedded_mass_truncated"]:
        print(f"{key:>30}: {result[key]}")
    print("First embedded probabilities (total over phase):", [float((x @ ones(2))[0, 0]) for x in pi[:5]])
    print("First arbitrary-time probabilities:", [float((x @ ones(2))[0, 0]) for x in p[:5]])


def run_experiments(output_dir: str = "bmap_results") -> None:
    traffic = run_traffic_experiment(output_dir)
    service = run_service_experiment(output_dir)
    print(f"Experiment 1: {len(traffic)} rows -> {output_dir}/experiment_1_traffic.csv / .png")
    print(f"Experiment 2: {len(service)} rows -> {output_dir}/experiment_2_service.csv / .png")
    print("These outputs use the self-generated parameters documented in bmap_g1_lab_report_with_parameters.docx.")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="BMAP/G/1 laboratory implementation")
    parser.add_argument("--experiments", action="store_true", help="run both laboratory experiments and save CSV/PNG")
    parser.add_argument("--check-root", action="store_true", help="compare root-based and G-matrix algorithms")
    parser.add_argument("--output-dir", default="bmap_results", help="directory for CSV tables and PNG charts")
    args = parser.parse_args()
    if args.experiments:
        run_experiments(args.output_dir)
    elif args.check_root:
        run_root_method_check()
    else:
        run_demo()
