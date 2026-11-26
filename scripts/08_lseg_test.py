"""
Step 8 (test) - Check that Python can talk to LSEG Workspace before the full download.

Needs:
  * LSEG Workspace desktop app installed, open and signed in
  * pip install lseg-data
  * your App Key saved as an environment variable called LSEG_APP_KEY (see instructions in chat)

Prints a small table for Vodafone. If that works, the full download script will work too.
"""

import os

import lseg.data as ld

key = os.environ.get("LSEG_APP_KEY")
if not key:
    raise SystemExit("LSEG_APP_KEY is not set - see the setup steps, then open a NEW PowerShell window.")

ld.open_session(app_key=key)          # connects to the Workspace app running on this laptop
try:
    print(ld.get_data(universe=["VOD.L"],
                      fields=["TR.CommonName", "TR.CompanyMarketCap", "TR.EBITDA"]))
    print(ld.get_history(universe="VOD.L", fields=["TR.PriceClose"],
                         start="2024-01-02", end="2024-01-10"))
    # A delisted takeover target, found by its ISIN (Dechra Pharmaceuticals, taken private 2024)
    print(ld.get_data(universe=["GB0009633180"], fields=["TR.CommonName", "TR.RIC"]))
    print("\nOK - connection works.")
finally:
    ld.close_session()
