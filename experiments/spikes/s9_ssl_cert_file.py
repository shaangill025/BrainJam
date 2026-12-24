"""S9: does httpx 0.28.1 read SSL_CERT_FILE? No network request. Usage: PYTHONPATH=<folder with httpx 0.28.1> python s9_ssl_cert_file.py"""
import json, os, pathlib, platform, httpx
def client(**kw):
    try: httpx.Client(**kw).close(); return "client created"
    except Exception as e: return type(e).__name__
os.environ.pop("SSL_CERT_FILE", None); out = {"httpx": httpx.__version__, "python": platform.python_version(), "variable not set": client()}
os.environ["SSL_CERT_FILE"] = "/nonexistent.pem"
out |= {"variable set to a missing file": client(), "same, trust_env=False": client(trust_env=False)}
out["conclusion"] = "The variable is read when trust_env is on." if out["variable set to a missing file"] == "FileNotFoundError" and out["same, trust_env=False"] == "client created" else "unexpected"
print(json.dumps(out, indent=1)); pathlib.Path(__file__).with_name("results").joinpath("s9.json").write_text(json.dumps(out, indent=1))
assert out["conclusion"] != "unexpected"
