# Working in this repo

The public dashboard (Streamlit Cloud, deployed from `main`) and the copy the Macro Manv Mac app runs from this folder are the same app, and they stay in sync:

- After changing anything the dashboard runs (`dashboard/`, `fixed_income/`, `data/fetchers/`, `assets/`, `requirements.txt`, `.streamlit/config.toml`), run `pytest tests/`, then commit and push to `main`. Streamlit Cloud redeploys from there.
- The one intended difference is sign-in. The Mac app starts its copy with `MACROMANV_DESK=1` on 127.0.0.1, and that copy opens as admin with no login (`ensure_session_auth` in `dashboard/state.py`). Nothing else should depend on where the app runs.
- What stays on the Mac is listed in `.gitignore`: the agents' code and data, the desk app, the Android app, the strategy doc and the agent tests. The repo has been private since 17 Dec 2026 (the live site reads the agents feed with AGENTS_FEED_TOKEN from its secrets), but treat it as public all the same: never commit secrets or readers' personal details (for example real email addresses in `data/beta_signups.json`).
- Pages live in `dashboard/views/` and are listed in `dashboard/nav.py`, which sets the sidebar sections and who sees each page. Never create `dashboard/pages/`: with that folder present, Streamlit ignores `nav.py`. `tests/test_nav.py` checks both.
- After pulling a change on the Mac, restart the dashboard from the Macro Manv app so it runs the new code.
