"""Point d'entrée de l'application (Streamlit)."""
import hmac
import os

import streamlit as st

from portefeuille.config import DISCLAIMER
from portefeuille import ui

st.set_page_config(page_title="Mon portefeuille", page_icon="◐", layout="centered")
ui.style()


def _secret(key: str) -> str | None:
    try:
        return st.secrets.get(key) or os.environ.get(key)
    except Exception:
        return os.environ.get(key)


def password_ok() -> bool:
    expected = _secret("APP_PASSWORD")
    if not expected:
        st.error("Aucun mot de passe configuré (APP_PASSWORD). L'application reste fermée.")
        return False
    if st.session_state.get("auth"):
        return True
    st.title("Bonjour Sophie")
    pwd = st.text_input("Mot de passe", type="password")
    if st.button("Entrer", type="primary"):
        if hmac.compare_digest(pwd, expected):
            st.session_state["auth"] = True
            st.rerun()
        st.error("Mot de passe incorrect.")
    return False


if password_ok():
    if _secret("DATABASE_URL"):
        os.environ["DATABASE_URL"] = _secret("DATABASE_URL")
    nav = st.navigation([
        st.Page(ui.page_today, title="Aujourd'hui", url_path="aujourdhui", default=True),
        st.Page(ui.page_portfolio, title="Portefeuille", url_path="portefeuille"),
        st.Page(ui.page_projection, title="Projections", url_path="projections"),
        st.Page(ui.page_signals, title="Signaux", url_path="signaux"),
        st.Page(ui.page_news, title="Actualité", url_path="actualite"),
        st.Page(ui.page_duel, title="Duel", url_path="duel"),
        st.Page(ui.page_journal, title="Journal", url_path="journal"),
        st.Page(ui.page_settings, title="Réglages", url_path="reglages"),
    ], position="top")
    nav.run()
    st.markdown(f"<div class='foot'>{DISCLAIMER}</div>", unsafe_allow_html=True)
