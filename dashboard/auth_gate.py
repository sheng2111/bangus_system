import hashlib
import hmac
import time

import streamlit as st

MAX_TRIES = 5
COOKIE_NAME = "bangus_session"
DEFAULT_SESSION_DAYS = 30

LOGIN_CSS = """<style>
.login-head { text-align: center; margin: 2.5rem 0 1rem; }
.login-head svg { width: 110px; height: auto; }
.login-title { font-family: 'Poppins', 'Segoe UI', sans-serif; font-size: 1.6rem; font-weight: 700; color: #08324A; margin-top: 0.5rem; }
.login-sub { color: #5F7A88; margin-top: 0.2rem; }
</style>"""


# ---------- Passwords and settings ----------

def _passwords():
    """(admin, viewer) passwords from .streamlit/secrets.toml; None where not set."""
    try:
        admin = st.secrets.get("admin_password", None)
        viewer = st.secrets.get("viewer_password", None)
    except Exception:
        return None, None
    return (str(admin) if admin else None, str(viewer) if viewer else None)


def _session_days():
    """How long a sign-in is remembered. Optional 'session_days' in secrets.toml."""
    try:
        return float(st.secrets.get("session_days", DEFAULT_SESSION_DAYS))
    except Exception:
        return DEFAULT_SESSION_DAYS


def login_enabled():
    return _passwords()[0] is not None


def _matches(typed, expected):
    if expected is None:
        return False
    return hmac.compare_digest(typed.encode("utf-8"), expected.encode("utf-8"))


# ---------- Remembered sign-in (signed token kept in a browser cookie) ----------

def _signing_key(admin, viewer):
    # Built from the passwords, so changing a password signs everybody out.
    return hashlib.sha256(f"bangus-session|{admin}|{viewer or ''}".encode("utf-8")).digest()


def _sign(key, role, expires):
    return hmac.new(key, f"{role}.{expires}".encode("utf-8"), hashlib.sha256).hexdigest()


def make_token(admin, viewer, role, days, now=None):
    expires = int((time.time() if now is None else now) + days * 86400)
    return f"{role}.{expires}.{_sign(_signing_key(admin, viewer), role, expires)}"


def read_token(admin, viewer, token, now=None):
    """The role inside a genuine, unexpired token, otherwise None."""
    try:
        role, expires, signature = token.split(".")
        expires = int(expires)
    except (AttributeError, ValueError):
        return None
    if role not in ("admin", "viewer"):
        return None
    if role == "viewer" and viewer is None:
        return None  # the viewer login no longer exists
    expected = _sign(_signing_key(admin, viewer), role, expires)
    if not hmac.compare_digest(signature.encode("utf-8"), expected.encode("utf-8")):
        return None
    if expires < (time.time() if now is None else now):
        return None
    return role


def _read_cookie():
    """The session cookie the browser sent when this page was opened."""
    try:
        return st.context.cookies.get(COOKIE_NAME)
    except Exception:
        return None


def _write_cookie(value, max_age):
    """Ask the browser to store (or, with max_age=0, delete) the session cookie."""
    script = (
        "<script>(function () {"
        f"var cookie = '{COOKIE_NAME}={value}; max-age={int(max_age)}; path=/; SameSite=Strict';"
        "try {"
        "if (window.parent.location.protocol === 'https:') { cookie += '; Secure'; }"
        "window.parent.document.cookie = cookie;"
        "} catch (e) { document.cookie = cookie; }"
        "})();</script>"
    )
    # st.iframe replaces the deprecated components.html. The page we send is
    # made only of this fixed script and a signed token, never of user input.
    st.iframe(script, height=1)


# ---------- The sign-in screen ----------

def require_login(fish_html):
    """Show a sign-in screen until a valid password is typed. Returns the role.

    "admin" can use every page. "viewer" only sees the read-only pages.
    If no admin_password is set, there is no login and everyone is "admin",
    which is fine on your own computer but not for a dashboard on the internet.
    A successful sign-in is remembered in the browser, so a page reload does
    not ask for the password again.
    """
    admin, viewer = _passwords()
    if admin is None:
        return "admin"

    role = st.session_state.get("role")
    if role in ("admin", "viewer"):
        return role

    # Remembered from an earlier visit? (Not after an explicit sign-out.)
    if not st.session_state.get("signed_out"):
        remembered = read_token(admin, viewer, _read_cookie())
        if remembered:
            st.session_state["role"] = remembered
            return remembered

    login_box = st.empty()
    signed_in = None  # (role, token, days) once the right password is typed
    with login_box.container():
        if st.session_state.get("signed_out"):
            _write_cookie("", 0)  # forget the remembered sign-in in this browser

        st.markdown(LOGIN_CSS, unsafe_allow_html=True)
        st.markdown(
            f'<div class="login-head">{fish_html}'
            '<div class="login-title">Bangus Mortality Monitor</div>'
            '<div class="login-sub">Sign in to see your cages.</div></div>',
            unsafe_allow_html=True,
        )

        tries = st.session_state.get("login_tries", 0)
        _, middle, _ = st.columns([1, 1.4, 1])
        with middle:
            if tries >= MAX_TRIES:
                st.error("Too many wrong attempts. Close this tab and try again later.")
                st.stop()

            with st.form("login"):
                typed = st.text_input("Password", type="password")
                submitted = st.form_submit_button("Sign in", type="primary")

            if submitted:
                is_admin = _matches(typed, admin)
                is_viewer = _matches(typed, viewer)
                if not (is_admin or is_viewer):
                    st.session_state["login_tries"] = tries + 1
                    time.sleep(1.5)  # slows down guessing
                    st.error("Wrong password. Please try again.")
                    st.stop()

                role = "admin" if is_admin else "viewer"
                days = _session_days()
                signed_in = (role, make_token(admin, viewer, role, days), days)

        if signed_in is None:
            st.stop()

    # Outside the sign-in box: clear it, then ask the browser to remember the sign-in.
    role, token, days = signed_in
    st.session_state["role"] = role
    st.session_state["signed_out"] = False
    st.session_state["login_tries"] = 0
    login_box.empty()
    _write_cookie(token, days * 86400)
    return role


def sign_out_button():
    """Sidebar button and role note; only shown when a login is configured."""
    if not login_enabled():
        return
    role = st.session_state.get("role", "admin")
    st.sidebar.caption(f"Signed in as {role}")
    if st.sidebar.button("Sign out"):
        st.session_state["role"] = None
        st.session_state["signed_out"] = True
        st.rerun()