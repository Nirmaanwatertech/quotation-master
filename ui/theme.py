import streamlit as st
from functools import lru_cache
from pathlib import Path
from config.settings import company

_CSS = """
<style>
  @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
  
  html, body, [class*="css"] {
      font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
  }

  .block-container { 
      padding-top: 4rem; /* clear Streamlit's top bar so the Back button and banners are not hidden */ 
      padding-bottom: 3rem;
      max-width: 1350px; 
  }
  
  h1, h2, h3, h4 { 
      color: #004B87; 
      font-weight: 700;
      letter-spacing: -0.02em;
  }
  
  /* Sidebar */
  div[data-testid="stSidebar"] { 
      background: #0F172A; 
      color: #F8FAFC;
  }
  div[data-testid="stSidebar"] * {
      color: #E2E8F0;
  }
  div[data-testid="stSidebar"] hr {
      border-color: #334155;
  }

  /* Metric cards */
  .kpi-card {
      background: #FFFFFF;
      border: 1px solid #E2E8F0;
      border-radius: 8px;
      padding: 18px 20px;
      box-shadow: 0 1px 3px rgba(0, 0, 0, 0.05);
      margin-bottom: 15px;
      border-left: 4px solid #004B87;
  }
  .kpi-title {
      font-size: 13px;
      font-weight: 600;
      color: #64748B;
      text-transform: uppercase;
      letter-spacing: 0.05em;
  }
  .kpi-val {
      font-size: 28px;
      font-weight: 700;
      color: #004B87;
      margin-top: 4px;
  }
  .kpi-sub {
      font-size: 12px;
      color: #94A3B8;
      margin-top: 2px;
  }

  /* Status Pills */
  .badge-draft {
      background-color: #FEF3C7;
      color: #92400E;
      padding: 3px 10px;
      border-radius: 9999px;
      font-size: 12px;
      font-weight: 600;
  }
  .badge-approved {
      background-color: #D1FAE5;
      color: #065F46;
      padding: 3px 10px;
      border-radius: 9999px;
      font-size: 12px;
      font-weight: 600;
  }
  .badge-generated {
      background-color: #E0E7FF;
      color: #3730A3;
      padding: 3px 10px;
      border-radius: 9999px;
      font-size: 12px;
      font-weight: 600;
  }
  .badge-review {
      background-color: #FEE2E2;
      color: #991B1B;
      padding: 3px 10px;
      border-radius: 9999px;
      font-size: 12px;
      font-weight: 600;
  }

  /* Banner card */
  .brand-banner {
      background: linear-gradient(135deg, #004B87 0%, #006FB9 100%);
      color: white;
      border-radius: 8px;
      padding: 24px 28px;
      margin-bottom: 24px;
      box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.1);
  }
  .brand-banner h2 {
      color: white;
      margin: 0 0 6px 0;
  }
  .brand-banner p {
      color: #E0F2FE;
      margin: 0;
      font-size: 14px;
  }

  /* App-shell polish. Quotation editor and preview styles remain unchanged. */
  section[data-testid="stSidebar"] {background:linear-gradient(180deg,#102b43,#0f172a);border-right:1px solid #213e56;}
  section[data-testid="stSidebar"] p,section[data-testid="stSidebar"] h3,section[data-testid="stSidebar"] label,section[data-testid="stSidebar"] small {color:#e2e8f0;}
  section[data-testid="stSidebar"] [data-testid="stRadio"] label {padding:10px 12px;border-radius:9px;transition:background .15s;}
  section[data-testid="stSidebar"] [data-testid="stRadio"] label:hover {background:#1d3b53;}
  section[data-testid="stSidebar"] [data-testid="stRadio"] label:has(input:checked) {background:#214961;box-shadow:inset 3px 0 #38bdf8;}
  section[data-testid="stSidebar"] button {border-color:#456078;background:#173449;color:#f1f5f9;border-radius:9px;}
  [data-testid="stMain"]:has(.brand-banner),[data-testid="stMain"]:has(.login-brand) {background:#f3f6fa;}
  [data-testid="stMain"]:has(.brand-banner) .brand-banner {border-radius:16px;padding:28px 30px;background:linear-gradient(115deg,#123b59,#086b88);box-shadow:0 8px 24px #143b5914;}
  [data-testid="stMain"]:has(.brand-banner) .kpi-card {border-radius:12px;padding:22px;box-shadow:0 3px 12px #17344908;}
  [data-testid="stMain"]:has(.brand-banner) [data-testid="stVerticalBlockBorderWrapper"] {border-radius:12px;background:#fff;}
  [data-testid="stMain"]:has(.brand-banner) button {border-radius:9px;min-height:42px;}
  [data-testid="stMain"]:has(.brand-banner) h4 {font-size:1.05rem;margin-top:10px;}
  .login-brand {text-align:center;margin:35px 0 24px;}
  .login-brand .brand-symbol {margin:0 auto 16px;width:54px;height:54px;border-radius:16px;background:#e0f2fe;display:grid;place-items:center;font-size:28px;}
  .login-brand h1 {font-size:28px!important;line-height:1.25;}
  .login-brand .product-name {font-size:12px;font-weight:700;letter-spacing:.14em;color:#087899;margin:12px 0 7px;}
  .login-brand .tagline {color:#64748b;font-size:13px;line-height:1.6;}
  [data-testid="stMain"]:has(.login-brand) [data-testid="stForm"] {background:white;border:1px solid #e0e7ef;border-radius:16px;padding:28px;box-shadow:0 10px 30px #1734490a;}
  [data-testid="stMain"]:has(.login-brand) [data-testid="stForm"] button {border-radius:9px;min-height:44px;}
  [data-testid="stMain"]:has(.login-brand) [data-testid="stForm"] h4 {font-size:20px;}
  @media(max-width:700px) {
    .login-brand {margin-top:12px;}
    .login-brand h1 {font-size:23px!important;}
    [data-testid="stMain"]:has(.login-brand) [data-testid="stForm"] {padding:18px;}
    [data-testid="stMain"]:has(.brand-banner) .brand-banner {padding:20px;}
  }
</style>
"""


@lru_cache(maxsize=1)
def _text_input_script() -> str:
    return (Path(__file__).parent / "static" / "text-input-capitalization.js").read_text(encoding="utf-8")


def apply() -> None:
    st.set_page_config(
        page_title="Nirmaan Quotation Master",
        page_icon="💧",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    st.markdown(_CSS, unsafe_allow_html=True)
    import streamlit.components.v1 as components
    components.html(f"<script>{_text_input_script()}</script>", height=0)
