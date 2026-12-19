"""Knowledge Hub UI: a thin client. It holds no rules; it only calls the API."""
import os

import requests
import streamlit as st

API_URL = os.environ.get("API_URL", "http://localhost:8000")

st.set_page_config(page_title="Knowledge Hub", layout="wide")
st.title("Knowledge Hub")
st.caption("Governed knowledge and search prototype. All data is made up.")

try:
    r = requests.get(f"{API_URL}/health", timeout=60)
    st.success(f"API connected: {r.json().get('status')}")
except Exception as exc:  # shown to the user, not swallowed
    st.error(f"API not reachable at {API_URL}: {exc}")
