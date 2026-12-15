"""Withdraw a surplus approved reference row through the real API, as yourself.

Why this exists: the withdrawal is a named person's act, and the only way to perform it was
the Withdraw button in the window panel of /gex-console/cost-indices. On 4-5 Dec 2026 three
attempts there left the rows approved and wrote no reference_version, and the cause could not
be found from the server side -- the route, its domain and its auth are indistinguishable from
`approve`, which works. This runs the SAME route with YOUR OWN token so the act is still
yours: migration 139's trigger requires withdrawn_by = approved_by, so it cannot be performed
on anyone's behalf but the approver's.

It decides nothing. It lists what is in force, you name what to withdraw and why, it posts and
then re-reads the server's answer. It holds no password: yours is read at a getpass prompt and
sent only to this machine's own backend.

    ./venv/bin/python scripts/withdraw_window_on_screen_20261205.py --index CEPCI
    ./venv/bin/python scripts/withdraw_window_on_screen_20261205.py --index CEPCI --execute
"""
from __future__ import annotations

import argparse
import base64
import getpass
import pathlib
import sys
import json
import sys
import urllib.error
import urllib.request

BASE = "http://localhost:8000/api/v1"
# Everything printed also lands here. Four attempts on 4-5 Dec 2026 were lost between the
# terminal and the person reading them; a refusal nobody can read is a refusal nobody can fix.
LOG = pathlib.Path(__file__).resolve().parent / "_out" / "withdraw_last.log"


class Tee:
    """Duplicate stdout into LOG. The password is never printed, so it is never logged."""

    def __init__(self, path: pathlib.Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.real, self.fh = sys.stdout, open(path, "w", encoding="utf-8")

    def write(self, s):
        self.real.write(s); self.fh.write(s); self.fh.flush()

    def flush(self):
        self.real.flush(); self.fh.flush()


def claims_of(token: str) -> dict:
    """The token's own claims, read WITHOUT verifying and WITHOUT printing the token.

    The refusal compares the row's approver against the token's user_id, so the only way to see
    why it refuses is to see what the token says the caller is.
    """
    try:
        body = token.split(".")[1]
        return json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    except Exception as exc:
        return {"unreadable": str(exc)}


def one_or_two_codebases() -> str:
    """Is more than one worker answering on :8000?

    Measured on 5 Dec 2026: two children of the same --reload parent both held the listening
    socket, one of them running 30 November's code, which has no withdraw route at all. A
    request landing there cannot succeed and the result is irreproducible.
    """
    seen = set()
    for _ in range(12):
        try:
            with urllib.request.urlopen("http://localhost:8000/openapi.json", timeout=10) as r:
                seen.add("parameters/{ref_id}/withdraw" in r.read().decode(errors="replace"))
        except Exception as exc:
            return f"could not be checked: {exc}"
    if seen == {True}:
        return "one codebase answering, and it has the withdraw route"
    if seen == {False}:
        return "the route is ABSENT: this server is running code older than migration 139"
    return ("TWO CODEBASES are answering on :8000 and only one has the withdraw route. "
            "Kill the stale worker before trusting anything below.")


def call(path: str, token: str | None = None, body: dict | None = None) -> dict:
    req = urllib.request.Request(
        BASE + path,
        data=json.dumps(body).encode() if body is not None else None,
        method="POST" if body is not None else "GET",
        headers={"Content-Type": "application/json",
                 **({"Authorization": f"Bearer {token}"} if token else {})},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode(errors="replace")
        raise SystemExit(f"{exc.code} on {path}\n  {detail}") from exc
    except urllib.error.URLError as exc:
        raise SystemExit(f"cannot reach the backend at {BASE}: {exc.reason}") from exc


def run() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", default="CEPCI")
    ap.add_argument("--email", default=None, help="your GEX sign-in; prompted if omitted")
    ap.add_argument("--execute", action="store_true", help="without this, nothing is posted")
    args = ap.parse_args()

    email = args.email or input("GEX email: ").strip()
    token = call("/auth/login", body={
        "email": email, "password": getpass.getpass(f"Password for {email}: ")}
    ).get("access_token")
    if not token:
        raise SystemExit("sign-in returned no access token")

    c = claims_of(token)
    print("server: " + one_or_two_codebases())
    print(f"token claims: user_id={c.get('user_id')!r} sub={c.get('sub')!r} "
          f"is_platform_admin={c.get('is_platform_admin')!r}")

    me = call("/gex-console/cost-indices?code=" + args.index, token)
    caller = me.get("caller_user_id")
    policy = me.get("window_policy") or {}
    approved = policy.get("approved") or ([policy["window"]] if policy.get("window") else [])
    print(f"\nsigned in as {caller}")
    print(f"window policy for {args.index}: {policy.get('state')}")
    if not approved:
        print("nothing is in force; there is nothing to withdraw.")
        return 0

    print("\nin force:")
    for a in approved:
        mine = " <- you approved this" if a.get("decided_by") == caller else \
               f" <- approved by {a.get('decided_by')}, only they may withdraw it"
        print(f"  {a['parameter_key']:44s} {a['terms']:8s} from {a.get('window_first')}"
              f"  approved_by={a.get('decided_by')!r}{mine}")

    if len(approved) < 2:
        print("\nonly one window is in force. Withdraw it only if you mean to leave none.")

    print("\nName the keys to withdraw (comma separated, exactly as above), or blank to stop:")
    wanted = [k.strip() for k in (input("  keys: ") or "").split(",") if k.strip()]
    if not wanted:
        print("nothing named; stopping.")
        return 0
    by_key = {a["parameter_key"]: a for a in approved}
    unknown = [k for k in wanted if k not in by_key]
    if unknown:
        raise SystemExit(f"not in force for {args.index}: {', '.join(unknown)}")
    if len(wanted) == len(approved):
        print("\nThat is every window in force. The index would then have none and no forward "
              "could be proposed. Stopping; name one fewer.")
        return 2
    reason = input("  reason (recorded on each row): ").strip()
    if not reason:
        raise SystemExit("a withdrawal must record why; nothing posted")

    if not args.execute:
        print("\n--execute not given. Would withdraw, as " + str(caller) + ":")
        for k in wanted:
            print(f"  {k}  ({by_key[k]['ref_id']})  reason: {reason}")
        return 0

    for k in wanted:
        out = call(f"/reference/parameters/{by_key[k]['ref_id']}/withdraw", token,
                   {"reason": reason})
        row = out.get("parameter") or {}
        ver = (out.get("version") or {}).get("version_number")
        print(f"  {k}: state={row.get('state')} withdrawn_by={row.get('withdrawn_by')}"
              + (f" reference version {ver}" if ver else ""))
        if row.get("state") != "withdrawn":
            raise SystemExit(f"the server answered but left {k} as {row.get('state')}; stopping")

    after = (call("/gex-console/cost-indices?code=" + args.index, token)
             .get("window_policy") or {})
    print(f"\nwindow policy for {args.index} is now: {after.get('state')}")
    if after.get("state") == "APPROVED":
        w = after["window"]
        print(f"  in force: {w['parameter_key']} ({w['terms']}, from {w.get('window_first')})")
        print("\nNow propose the forward:")
        print("  ./venv/bin/python scripts/propose_cepci_forward_20261203.py --execute")
    else:
        print(f"  {after.get('message', '')}")
    return 0

def main() -> int:
    """Wrap run() so the log is written whatever happens, including on a refusal."""
    tee = Tee(LOG)
    sys.stdout = tee
    try:
        return run()
    except SystemExit as exc:
        # argparse exits with an int (--help, a bad flag); only a message is a refusal of ours.
        if not isinstance(exc.code, str):
            raise
        print(f"\nSTOPPED: {exc.code}")
        return 1
    finally:
        sys.stdout = tee.real
        tee.fh.close()
        print(f"\nfull log written to {LOG}")

if __name__ == "__main__":
    sys.exit(main())
