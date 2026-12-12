"""Executes app.py against a stub of Streamlit to catch NameErrors / bad attribute use.
This is NOT a substitute for running the real app (`streamlit run app.py`)."""
import os, runpy, sys, types
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


class SS(dict):
    __getattr__ = dict.get
    def __setattr__(self, k, v): self[k] = v


def run(query, pressed=True):
    st = mock.MagicMock()
    st.session_state = SS()
    st.cache_data = lambda *a, **k: (lambda f: f)
    st.columns = lambda spec, **k: [mock.MagicMock() for _ in range(spec if isinstance(spec, int) else len(spec))]
    st.file_uploader.return_value = []
    st.button.return_value = pressed
    def text_input(label, value="", **k):
        if k.get("key") == "query":
            st.session_state["query"] = query
            return query
        return value
    st.text_input = text_input
    st.sidebar.__enter__ = lambda s: s
    sys.modules["streamlit"] = st
    st.session_state["files"] = {}
    sample = os.path.join(ROOT, "sample_data")
    for f in os.listdir(sample):
        st.session_state["files"][f] = open(os.path.join(sample, f), "rb").read()
    # first button call is the sidebar one; emulate "Analyze" pressed for all -> harmless
    runpy.run_path(os.path.join(ROOT, "app.py"), run_name="__main__")
    return st.session_state["result"]


if __name__ == "__main__":
    for q in ["notebook north revenue", "notebok north price", "desk lamp", "revenue west", "What is the employee satisfaction score?",
              "total revenue", "revenue by region", "markes", "revenue o-1007", "nothing here xyz", ""]:
        r = run(q)
        print(f"{q!r:50} -> {r.kind if r else None}")
