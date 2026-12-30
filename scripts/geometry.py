"""Estimate a court projection and, only with evidence, a single-view flight.
Metres. x=0 on the centre line, y=0 on the near baseline, +y away from camera.
Clip times are relative to the first live frame, not the chapter transition.
"""

from __future__ import annotations

import math

import cv2 as cv
import numpy as np
from local_media import check, load, nval, save

R = 0.033
NET = 11.885


def vec(x, n=2):
    if not isinstance(x, (list, tuple)) or len(x) != n:
        raise ValueError(f"Expected {n} coordinates")
    return np.array([nval(a, "coordinate") for a in x], float)


def camera(cal):
    w, h = vec(cal["size"])
    pts = np.array([vec(p) for p in cal["corners"]])
    check(
        w > 0
        and h > 0
        and len(pts) == 4
        and cv.isContourConvex(pts.astype("f"))
        and cv.contourArea(pts.astype("f")) > w * h * 0.004,
        "Check corner order and pixel units",
    )
    check(
        pts[0, 0] < pts[1, 0] and pts[0, 1] + pts[1, 1] < pts[2, 1] + pts[3, 1],
        "Expected far left, far right, near right, near left",
    )
    half = 4.115 if cal.get("singles") else 5.485
    m = cv.getPerspectiveTransform(
        np.float32([[-half, 23.77], [half, 23.77], [half, 0], [-half, 0]]), pts.astype("f")
    )
    centred = np.array([[1.0, 0.0, -w / 2], [0.0, 1.0, -h / 2], [0, 0, 1]]) @ m
    a, b = centred[:, 0], centred[:, 1]
    d = np.array([a[2] * b[2], a[2] ** 2 - b[2] ** 2])
    e = np.array([-a[:2] @ b[:2], b[:2] @ b[:2] - a[:2] @ a[:2]])
    f2 = (d @ e) / max(1.0e-25, d @ d)
    if not np.isfinite(f2) or f2 <= 0:
        return m, None
    f = math.sqrt(f2)
    if f < 0.27 * w or f > 6 * w:
        return m, None
    k = np.array([[f, 0, w / 2], [0, f, h / 2], [0, 0, 1.0]])
    u, v = (np.linalg.inv(k) @ m)[:, :2].T
    if (
        abs(u @ v) / (np.linalg.norm(u) * np.linalg.norm(v)) > 0.09
        or abs(np.linalg.norm(u) / np.linalg.norm(v) - 1) > 0.09
    ):
        return m, None
    z = k @ np.cross(u, v) / np.linalg.norm(u)
    if (m[1, 2] + z[1]) / (m[2, 2] + z[2]) > m[1, 2]:
        z = -z
    return m, np.column_stack([m[:, :2], z, m[:, 2]])


def footpoint(m, xy):
    p = np.linalg.solve(m, np.r_[vec(xy), 1])
    check(abs(p[2]) > 1.0e-10, "Invalid ground pixel")
    a = p[:2] / p[2]
    check(abs(a[0]) < 25 and -24 < a[1] < 48, "Ground point is too far outside calibration")
    return a.round(4).tolist()


def projection(mat, p):
    q = np.column_stack([p, np.ones(len(p))]) @ mat.T
    return q[:, :2] / q[:, 2:]


def estimate(s, mat, width):
    # The ball is not on the ground until impact. Only use observations on the
    # outgoing arc. Fit contact height, vertical curvature and mild longitudinal drag.
    if s.get("result") not in ("visible", "estimated") or not s.get("land") or not s.get("hit"):
        return
    if mat is None or len(s.get("pixels", [])) < 6:
        return
    t0 = s["t"]
    duration = s["end"] - t0
    check(duration > 0, "Impossible shot times")
    pts = np.array([vec(z, 3) for z in s["pixels"]])
    u = (pts[:, 0] - t0) / duration
    if min(u) < -0.01 or max(u) > 1.01 or min(u) > 0.22 or max(u) < 0.79 or np.min(np.diff(u)) <= 0:
        return
    h, l = vec(s["hit"]), vec(s["land"])
    disp = l - h

    def basis(t):
        k = t * (1.0 - t)
        base = np.column_stack([h + t[:, None] * disp, np.full_like(t, R), np.ones_like(t)])
        b = np.zeros((len(t), 4, 3))
        b[:, 2, 0] = 1.0 - t
        b[:, 2, 1] = k * (1.0 - 0.19 * (t - 0.5))
        b[:, :2, 2] = k[:, None] * disp
        return base, b

    f, a = basis(u)
    cons = mat[:2, :][None] - pts[:, 1:, None] * mat[2][None, None, :]
    inv = cons @ a
    target = -(cons @ f[:, :, None])
    weights = 1.0 / np.maximum(0.05, (f @ mat[2]))
    if np.linalg.cond(inv.reshape(-1, 3)) > 700:
        return
    for _ in range(3):
        q = np.linalg.lstsq(
            (inv * weights[:, None, None]).reshape(-1, 3),
            (target * weights[:, None, None]).reshape(-1),
            rcond=None,
        )[0]
        xyz = (f + a @ q)[:, :3]
        err = np.linalg.norm(projection(mat, xyz) - pts[:, 1:], axis=1) * 1600 / width
        weights = np.minimum(1, 4 / np.maximum(err, 0.001)) / np.maximum(0.05, f @ mat[2])
    if not (
        0.12 <= q[0] + R <= 3.95
        and 0.46 < q[1] / (4.905 * duration**2) < 1.72
        and -0.06 < q[2] < 0.46
    ):
        return
    if np.median(err) > 3.6 or np.mean(err < 6) < 0.8:
        return
    ts = np.linspace(0, 1, 33)
    f, a = basis(ts)
    curve = (f + a @ q)[:, :3]
    if (curve[0, 1] - NET) * (curve[-1, 1] - NET) >= 0:
        return
    v = curve[:, 1].argsort()
    at = float(np.interp(NET, curve[v, 1], ts))
    f, a = basis(np.array([at]))
    x, _y, z = (f + a @ q)[0, :3]
    gap = z - R - (0.914 + 0.156 * (x / 6.4) ** 2)
    if gap < 0.02 or gap > 10:
        return
    s["xyz"] = curve.round(4).tolist()
    s["error_px_1600"] = round(float(np.median(err)), 2)
    if min(abs(u[err < 5] - at)) <= 0.1 and np.median(err) < 2.9 and gap >= 0.07:
        s["gap"] = round(float(gap), 2)


def ready(d):
    m = mat = None
    cal = d.get("calibration")
    if cal:
        m, mat = camera(cal)
    for name, points in (d.get("feet_px") or {}).items():
        check(cal, "Missing court calibration")
        d.setdefault("tracks", {})[name] = [[q[0], *footpoint(m, q[1:3]), *q[3:]] for q in points]
    for s in d.get("shots", []):
        if "land_px" in s:
            check(cal, "Missing court calibration")
            s["land"] = footpoint(m, s["land_px"])
        if "hit_ground_px" in s:
            check(cal, "Missing ground calibration")
            s["hit"] = footpoint(m, s["hit_ground_px"])
        if s.get("pixels") and not s.get("xyz") and cal:
            estimate(s, mat, cal["size"][0])
        if "xyz" in s:
            samples = np.array([vec(p, 3) for p in s["xyz"]])
            check(
                len(samples) >= 3
                and "end" in s
                and min(samples[:, 2]) >= -0.06
                and max(samples[:, 2]) <= 26,
                "Invalid 3D flight",
            )
            check(
                s.get("hit") and np.linalg.norm(samples[0, :2] - vec(s["hit"])) < 0.22,
                "3D flight start mismatch",
            )
            if s.get("land"):
                check(
                    np.linalg.norm(samples[-1, :2] - vec(s["land"])) < 0.22
                    and samples[-1, 2] < 0.12,
                    "3D flight endpoint mismatch",
                )
        end = s.get("land") or (s.get("to") if s.get("result") == "volley" else None)
        s.pop("speed", None)
        if end and s.get("hit") and not s.get("omit_speed") and s.get("end") is not None:
            dur = s["end"] - s["t"]
            if 0.055 < dur < 6 and np.linalg.norm(vec(end) - vec(s["hit"])) > 0.1:
                val = 3.6 * np.linalg.norm(vec(end) - vec(s["hit"])) / dur
                if 5 <= val <= 225:
                    s["speed"] = 5 * round(float(val) / 5)
    return d


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan")
    parser.add_argument("--out", required=True)
    opt = parser.parse_args()
    data = load(opt.plan)
    for d in data["items"]:
        ready(d)
    save(opt.out, data)
