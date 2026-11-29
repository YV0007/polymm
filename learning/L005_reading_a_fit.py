"""L005 quick test: weight in effect, variance share and R² by horizon for the gap and the band runs.
Predict before running: which band owns the largest share at 0.25 s, and what R² does the band forecast reach there?"""
import subprocess, sys
for name, feats in (("gap", "g"), ("bands", "m0,m1,m2,m3,m4,u0,u1")):
    print(f"\n===== {name} =====", flush=True)
    subprocess.run([sys.executable, "research/fv/analyse_fit.py", name, feats], check=True)
