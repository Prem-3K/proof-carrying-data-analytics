import streamlit as st

"""Visual theme for the Streamlit UI. Pure CSS/HTML: no JavaScript, no external images.
Motion is limited to: the hero seal locking in, the verdict stamp landing, the agent steps
appearing in order, and feedback on buttons. All of it is switched off for people who
ask their system for reduced motion.
"""

FONTS = (
    "@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700"
    "&family=JetBrains+Mono:wght@400;500"
    "&family=Sora:wght@600;700;800&display=swap');"
)

CSS = "<style>" + FONTS + """
:root {
  --ink: #0b0f19;
  --panel: #111827;
  --surface-hover: #1f2937;
  --line: #1f2d47;
  --line-focus: #6366f1;
  --text: #f3f4f6;
  --mute: #9ca3af;
  --ok: #10b981;
  --warn: #f59e0b;
  --bad: #ef4444;
  --info: #6366f1;
  --accent-glow: rgba(99, 102, 241, 0.28);
}

html, body, .stApp, [class*="css"] {
  font-family: 'Inter', system-ui, -apple-system, sans-serif !important;
  color: var(--text);
  letter-spacing: -0.01em;
}

h1, h2, h3, .display {
  font-family: 'Sora', sans-serif !important;
  letter-spacing: -0.02em;
}

code, pre, [data-testid="stMarkdownContainer"] code {
  font-family: 'JetBrains Mono', monospace !important;
}

.stApp {
  background: var(--ink);
}

.stApp::before {
  content: "";
  position: fixed;
  inset: -20%;
  z-index: 0;
  pointer-events: none;
  opacity: 0.65;
  background:
    radial-gradient(
      650px 450px at 15% 10%,
      rgba(99, 102, 241, 0.18),
      transparent 70%
    ),
    radial-gradient(
      550px 400px at 85% 15%,
      rgba(16, 185, 129, 0.12),
      transparent 70%
    ),
    radial-gradient(
      650px 450px at 60% 88%,
      rgba(99, 102, 241, 0.09),
      transparent 70%
    );
  animation: drift 25s ease-in-out infinite alternate;
}

@keyframes drift {
  to {
    transform: translate3d(-2%, 2%, 0) scale(1.05);
  }
}

.block-container {
  position: relative;
  z-index: 1;
  padding-top: 2rem;
  max-width: 1180px;
}

[data-testid="stSidebar"] {
  background: #070a12;
  border-right: 1px solid var(--line);
}

h2, h3 {
  color: var(--text);
}


/* ---------- HERO ---------- */

.hero {
  display: flex;
  gap: 22px;
  align-items: center;
  margin: 0 0 1.8rem 4px;
}

.seal {
  position: relative;
  width: 84px;
  height: 84px;
  flex: none;
  border-radius: 50%;
  display: grid;
  place-items: center;
  font: 800 36px 'Sora', sans-serif;
  color: var(--ok);
  background: var(--panel);
  box-shadow:
    0 0 0 1px var(--line),
    0 0 35px rgba(16, 185, 129, 0.22);
}

.seal::before {
  content: "";
  position: absolute;
  inset: -5px;
  border-radius: 50%;
  background: conic-gradient(
    from 0deg,
    var(--ok),
    var(--info),
    transparent 62%,
    var(--ok)
  );

  -webkit-mask: radial-gradient(
    farthest-side,
    transparent calc(100% - 3px),
    #000 calc(100% - 2px)
  );

  mask: radial-gradient(
    farthest-side,
    transparent calc(100% - 3px),
    #000 calc(100% - 2px)
  );

  animation:
    sweep 2.2s cubic-bezier(.3, .7, .2, 1) 1 both,
    idle 14s linear 2.2s infinite;
}

.seal span {
  animation: lock .5s cubic-bezier(.2, 1.6, .4, 1) 1.8s both;
}

@keyframes sweep {
  from {
    transform: rotate(-300deg);
    opacity: 0;
  }

  to {
    transform: rotate(0);
    opacity: 1;
  }
}

@keyframes idle {
  to {
    transform: rotate(360deg);
  }
}

@keyframes lock {
  from {
    transform: scale(.2);
    opacity: 0;
  }

  to {
    transform: scale(1);
    opacity: 1;
  }
}

.hero h1 {
  font-size: 2.45rem;
  line-height: 1.1;
  margin: 0;
  color: #fff;
  font-weight: 800;
  padding: 0;
}

.hero p {
  margin: .45rem 0 0 0;
  color: var(--mute);
  font-size: 1.05rem;
  max-width: 36em;
  animation: rise .8s ease 1s both;
}

@keyframes rise {
  from {
    opacity: 0;
    transform: translateY(10px);
  }

  to {
    opacity: 1;
    transform: translateY(0);
  }
}


/* ---------- BUTTONS ---------- */

.stButton > button {
  border-radius: 10px;
  border: 1px solid var(--line);
  background: var(--panel);
  color: var(--text);
  font-weight: 600;
  font-size: 0.95rem;
  padding: 0.55rem 1.25rem;
  box-shadow: 0 2px 6px rgba(0, 0, 0, 0.3);
  transition: all .2s cubic-bezier(0.16, 1, 0.3, 1);
}

.stButton > button:hover {
  background: var(--surface-hover);
  border-color: var(--line-focus);
  color: #ffffff;
  transform: translateY(-2px);
  box-shadow: 0 4px 18px var(--accent-glow);
}

.stButton > button:active {
  transform: translateY(1px) scale(.98);
}

.stButton > button[kind="primary"],
.stButton > button[data-testid="stBaseButton-primary"] {
  background: linear-gradient(135deg, #6366f1 0%, #4338ca 100%);
  border: 1px solid rgba(255, 255, 255, 0.15);
  color: #ffffff;
  font-weight: 700;
  box-shadow: 0 4px 16px rgba(99, 102, 241, 0.35);
}

.stButton > button[kind="primary"]:hover,
.stButton > button[data-testid="stBaseButton-primary"]:hover {
  background: linear-gradient(135deg, #818cf8 0%, #4f46e5 100%);
  transform: translateY(-2px);
  box-shadow: 0 6px 24px rgba(99, 102, 241, 0.5);
}


/* ---------- TEXT INPUT ---------- */

div[data-baseweb="input"],
.stTextInput > div > div {
  background: var(--panel) !important;
  border: 1px solid var(--line) !important;
  border-radius: 11px !important;
  transition: all .25s ease !important;
}

div[data-baseweb="input"]:focus-within,
.stTextInput > div > div:focus-within {
  border-color: var(--line-focus) !important;
  box-shadow:
    0 0 0 3px var(--accent-glow),
    0 8px 16px -4px var(--accent-glow) !important;
  transform: translateY(-1px);
}

.stTextInput input {
  color: var(--text) !important;
  padding: .75rem 1rem !important;
  font-size: 1rem !important;
}


/* ---------- FILE UPLOADER ---------- */

[data-testid="stFileUploaderDropzone"] {
  background: var(--panel);
  border: 1.5px dashed var(--line);
  border-radius: 12px;
  transition: all .2s ease;
}

[data-testid="stFileUploaderDropzone"]:hover {
  border-color: var(--line-focus);
  background: var(--surface-hover);
}


/* ---------- METRICS ---------- */

[data-testid="stMetric"] {
  background: var(--panel);
  border: 1px solid var(--line);
  border-radius: 12px;
  padding: 1rem;
}

[data-testid="stMetricValue"] {
  color: #ffffff;
}

[data-testid="stMetricLabel"] {
  color: var(--mute);
}


/* ---------- CARDS ---------- */

.card {
  background: rgba(17, 24, 39, 0.88);
  border: 1px solid var(--line);
  border-radius: 14px;
  padding: 1.2rem;
  margin: .75rem 0;
  box-shadow: 0 8px 30px rgba(0, 0, 0, 0.18);
}

.card-title {
  color: #ffffff;
  font-family: 'Sora', sans-serif;
  font-weight: 700;
  font-size: 1.05rem;
  margin-bottom: .45rem;
}

.card-text {
  color: var(--mute);
  line-height: 1.6;
}


/* ---------- VERDICT ---------- */

.verdict {
  border-radius: 14px;
  padding: 1.2rem 1.4rem;
  margin: 1rem 0;
  border: 1px solid var(--line);
  background: var(--panel);
  animation: verdict-in .5s cubic-bezier(.2, .8, .2, 1) both;
}

.verdict.ok {
  border-color: rgba(16, 185, 129, .45);
  box-shadow: 0 0 30px rgba(16, 185, 129, .08);
}

.verdict.warn {
  border-color: rgba(245, 158, 11, .45);
  box-shadow: 0 0 30px rgba(245, 158, 11, .08);
}

.verdict.bad {
  border-color: rgba(239, 68, 68, .45);
  box-shadow: 0 0 30px rgba(239, 68, 68, .08);
}

@keyframes verdict-in {
  from {
    opacity: 0;
    transform: translateY(-8px) scale(.98);
  }

  to {
    opacity: 1;
    transform: translateY(0) scale(1);
  }
}


/* ---------- EVIDENCE ---------- */

.evidence {
  background: #080c16;
  border: 1px solid var(--line);
  border-radius: 10px;
  padding: 1rem;
  overflow-x: auto;
  color: #d1d5db;
}

.evidence code {
  color: #e5e7eb;
}


/* ---------- AGENT STEPS ---------- */

.agent-step {
  display: flex;
  gap: 12px;
  align-items: flex-start;
  padding: .8rem 0;
  border-bottom: 1px solid rgba(31, 45, 71, .65);
  animation: step-in .45s ease both;
}

.agent-step:last-child {
  border-bottom: none;
}

.agent-number {
  width: 28px;
  height: 28px;
  flex: none;
  border-radius: 50%;
  display: grid;
  place-items: center;
  background: rgba(99, 102, 241, .15);
  border: 1px solid rgba(99, 102, 241, .4);
  color: #a5b4fc;
  font-size: .82rem;
  font-weight: 700;
}

.agent-step-title {
  color: #fff;
  font-weight: 600;
}

.agent-step-text {
  color: var(--mute);
  font-size: .92rem;
  margin-top: .15rem;
}

@keyframes step-in {
  from {
    opacity: 0;
    transform: translateX(-8px);
  }

  to {
    opacity: 1;
    transform: translateX(0);
  }
}


/* ---------- DATAFRAME ---------- */

.stDataFrame {
  border: 1px solid var(--line);
  border-radius: 12px;
  overflow: hidden;
}


/* ---------- EXPANDER ---------- */

.stExpander {
  background: var(--panel);
  border: 1px solid var(--line);
  border-radius: 12px;
}


/* ---------- ALERTS ---------- */

div[data-testid="stAlert"] {
  border-radius: 12px;
}


/* ---------- REDUCED MOTION ---------- */

@media (prefers-reduced-motion: reduce) {
  *,
  *::before,
  *::after {
    animation-duration: 0.001ms !important;
    animation-iteration-count: 1 !important;
    transition-duration: 0.001ms !important;
    scroll-behavior: auto !important;
  }
}


/* ---------- MOBILE ---------- */

@media (max-width: 700px) {
  .block-container {
    padding-left: 1rem;
    padding-right: 1rem;
  }

  .hero {
    gap: 14px;
  }

  .seal {
    width: 64px;
    height: 64px;
    font-size: 28px;
  }

  .hero h1 {
    font-size: 1.75rem;
  }

  .hero p {
    font-size: .95rem;
  }
}
</style>
"""


HERO = """
<div class="hero">
  <div class="seal">
    <span>✓</span>
  </div>

  <div>
    <h1>Proof-Carrying Data Analyst</h1>
    <p>
      Ask questions about your data and receive answers backed by
      traceable evidence.
    </p>
  </div>
</div>
"""


def apply_theme():
    st.markdown(CSS, unsafe_allow_html=True)