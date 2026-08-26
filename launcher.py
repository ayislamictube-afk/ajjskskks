"""
launcher.py

This file exists ONLY so that app.py can be started from Android without
touching a single line of app.py's own logic.

app.py guards its server startup with:

    if __name__ == '__main__':
        ...
        app.run(host=HOST, port=PORT, debug=False, threaded=True)

That block only runs when app.py is executed as the main module - not when
it's simply imported. runpy.run_module(..., run_name="__main__") re-executes
app.py with __name__ forced to "__main__", which triggers that block exactly
as if you had run `python app.py` yourself. app.py itself is never modified.
"""

import runpy

runpy.run_module("app", run_name="__main__", alter_sys=True)
