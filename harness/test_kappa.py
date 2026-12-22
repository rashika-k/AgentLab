"""Checks cohens_kappa against small examples worked out by hand.
Run from inside harness/:  python test_kappa.py"""
from kappa import cohens_kappa, agreement_table, bootstrap_kappa_ci

P, F = "pass", "fail"
results = []


def check(name, got, want):
    ok = abs(got - want) < 1e-9
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {name}: got {got:.6f}, want {want:.6f}")


# 1. Perfect agreement. p_o = 1, so kappa = 1.
check("perfect", cohens_kappa([P, F, P, F], [P, F, P, F]), 1.0)

# 2. Total disagreement on a balanced set. p_o = 0, p_e = 0.5*0.5 + 0.5*0.5 = 0.5.
#    kappa = (0 - 0.5) / 0.5 = -1.
check("opposite", cohens_kappa([P, P, F, F], [F, F, P, P]), -1.0)

# 3. 10 items. Agree on 8 (5 pass-pass, 3 fail-fail), disagree on 2 (1 pass-fail, 1 fail-pass).
#    A: 6 pass, 4 fail. B: 6 pass, 4 fail.
#    p_o = 0.8. p_e = 0.6*0.6 + 0.4*0.4 = 0.52. kappa = 0.28 / 0.48 = 7/12.
a = [P] * 5 + [F] * 3 + [P] + [F]
b = [P] * 5 + [F] * 3 + [F] + [P]
check("worked 10 items", cohens_kappa(a, b), 7 / 12)

# 4. Classic 2x2 example, 50 items: both pass 20, A pass B fail 5, A fail B pass 10, both fail 15.
#    p_o = 35/50 = 0.7. A pass rate 25/50 = 0.5, B pass rate 30/50 = 0.6.
#    p_e = 0.5*0.6 + 0.5*0.4 = 0.5. kappa = 0.2 / 0.5 = 0.4.
a = [P] * 20 + [P] * 5 + [F] * 10 + [F] * 15
b = [P] * 20 + [F] * 5 + [P] * 10 + [F] * 15
check("worked 50 items", cohens_kappa(a, b), 0.4)

# 5. Accuracy looks high but kappa is 0. 10 items, A says pass for all,
#    B says pass for 9 and fail for 1. p_o = 0.9. p_e = 1.0*0.9 + 0*0.1 = 0.9. kappa = 0.
check("high accuracy, zero kappa", cohens_kappa([P] * 10, [P] * 9 + [F]), 0.0)

# 6. Both always say pass: the formula would divide by zero. We return 1.0.
check("single shared label", cohens_kappa([P] * 4, [P] * 4), 1.0)

# 7. Three labels work too. A=[x,y,z,x], B=[x,y,y,x].
#    p_o = 3/4. rates A: x .5 y .25 z .25; B: x .5 y .5 z 0.
#    p_e = .25 + .125 + 0 = .375. kappa = (.75-.375)/(.625) = 0.6.
check("three labels", cohens_kappa(list("xyzx"), list("xyyx")), 0.6)

# 8. Bad input raises.
for name, args in [("length mismatch", ([P], [P, F])), ("empty", ([], []))]:
    try:
        cohens_kappa(*args)
        ok = False
    except ValueError:
        ok = True
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  raises on {name}")

t = agreement_table([P, P, F], [P, F, F])
ok = t[(P, P)] == 1 and t[(P, F)] == 1 and t[(F, F)] == 1
results.append(ok)
print(f"{'PASS' if ok else 'FAIL'}  agreement_table counts")

# 9. Bootstrap. Perfect agreement with both labels present: every resample that has
#    both labels gives kappa 1, so the interval is exactly (1, 1). Resamples with only
#    one label are dropped, so fewer than all 2000 are used.
lo, hi, used = bootstrap_kappa_ci([P, F] * 5, [P, F] * 5, n_boot=500, seed=1)
ok = lo == 1.0 and hi == 1.0 and 0 < used <= 500
results.append(ok)
print(f"{'PASS' if ok else 'FAIL'}  bootstrap perfect: ({lo}, {hi}), {used} resamples used")

# Opposite labels: every resample has p_o = 0 and kappa = -p_e/(1-p_e) <= 0, never above 0.
lo, hi, used = bootstrap_kappa_ci([P, P, F, F], [F, F, P, P], n_boot=500, seed=1)
ok = -1.0 <= lo <= hi <= 0.0
results.append(ok)
print(f"{'PASS' if ok else 'FAIL'}  bootstrap opposite: ({lo:.2f}, {hi:.2f}) within [-1, 0]")

# Interval brackets the point estimate and is reproducible with the same seed.
a = [P] * 5 + [F] * 3 + [P] + [F]
b = [P] * 5 + [F] * 3 + [F] + [P]
r1 = bootstrap_kappa_ci(a, b, seed=3)
ok = r1[0] <= 7 / 12 <= r1[1] and r1 == bootstrap_kappa_ci(a, b, seed=3)
results.append(ok)
print(f"{'PASS' if ok else 'FAIL'}  bootstrap brackets 7/12 and is reproducible: ({r1[0]:.2f}, {r1[1]:.2f})")

# All resamples degenerate raises.
try:
    bootstrap_kappa_ci([P] * 4, [P] * 4)
    ok = False
except ValueError:
    ok = True
results.append(ok)
print(f"{'PASS' if ok else 'FAIL'}  bootstrap raises when always one label")

print(f"\n{sum(results)}/{len(results)} passed")
raise SystemExit(0 if all(results) else 1)
