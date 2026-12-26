"""Shared placement for the supplied transparent Night Owl artwork."""

from base64 import b64encode
from functools import lru_cache
from io import BytesIO

import streamlit as st
from PIL import Image

from src.config import PROJECT_ROOT

LOGO_PATH = PROJECT_ROOT / "assets" / "night-owl-logo.png"


@lru_cache(maxsize=2)
def _display_png(revision: int) -> bytes:
    with Image.open(LOGO_PATH) as original:
        image = original.convert("RGBA")
    # Keep the mark intact while removing the transparent canvas and sizing it for the UI.
    bounds = image.getchannel("A").point(lambda opacity: 255 if opacity > 8 else 0).getbbox()
    if bounds:
        left, top, right, bottom = bounds
        image = image.crop((max(0, left - 10), max(0, top - 10), min(image.width, right + 10), min(image.height, bottom + 10)))
    image.thumbnail((96, 96), Image.Resampling.LANCZOS)
    file = BytesIO()
    image.save(file, format="PNG", optimize=True)
    return file.getvalue()


def page_icon() -> Image.Image | None:
    if LOGO_PATH.is_file():
        return Image.open(BytesIO(_display_png(LOGO_PATH.stat().st_mtime_ns)))
    return None


def logo_markup() -> str:
    if not LOGO_PATH.is_file():
        return ""
    data = b64encode(_display_png(LOGO_PATH.stat().st_mtime_ns)).decode("ascii")
    return f'<img class="no-logo" src="data:image/png;base64,{data}" alt="">'


def render_header_brand() -> None:
    # Use the same native sidebar state and animation from either position.
    st.html(
        f'<div class="no-app-brand"><button id="night-owl-menu" type="button" aria-label="Toggle navigation" '
        f'aria-controls="stSidebar" aria-expanded="false"><span aria-hidden="true">☰</span></button>'
        f'{logo_markup()}<span>night owl</span></div>'
        """
        <script>
        {
          const button = document.getElementById("night-owl-menu");
          const open = () => document.querySelector('[aria-label="Collapse sidebar"]');
          const sync = () => button.setAttribute("aria-expanded", String(Boolean(open())));
          if (window.nightOwlSidebarObserver) window.nightOwlSidebarObserver.disconnect();
          const observer = new MutationObserver(sync);
          for (const testId of ["stHeader", "stSidebar"]) {
            const element = document.querySelector(`[data-testid="${testId}"]`);
            if (element) observer.observe(element, {childList: true, subtree: true});
          }
          window.nightOwlSidebarObserver = observer;
          button.addEventListener("click", () => {
            const control = open() || document.querySelector('[aria-label="Expand sidebar"]');
            if (control) control.click();
          });
          sync();
        }
        </script>
        """,
        unsafe_allow_javascript=True,
    )
