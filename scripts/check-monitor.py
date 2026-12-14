"""Read-only stability check via the same loopback dashboard as the operator."""
import base64
import http.client
from html.parser import HTMLParser
from pathlib import Path
import time


class Samples(HTMLParser):
    def __init__(self):
        super().__init__()
        self.values = {}

    def handle_starttag(self, tag, attrs):
        data = dict(attrs)
        if tag == "article" and data.get("data-monitor") in ("prop", "personal"):
            self.values[data["data-monitor"]] = (
                int(data["data-samples"]), int(data["data-checked"])
            )


def main():
    key = Path("/etc/twosides-lab/operator").read_bytes().strip()
    auth = "Basic " + base64.b64encode(b"operator:" + key).decode("ascii")
    end = time.monotonic() + 180
    baseline = {}
    while time.monotonic() < end:
        conn = http.client.HTTPConnection("127.0.0.1", 8792, timeout=4)
        try:
            conn.request("GET", "/phase/1", headers={"Authorization": auth})
            res = conn.getresponse()
            if res.status != 200:
                raise SystemExit("Local panel HTTP " + str(res.status))
            page = Samples()
            page.feed(res.read(262144).decode("utf-8"))
        except OSError:
            time.sleep(3)
            continue
        finally:
            conn.close()
        if len(page.values) != 2:
            raise SystemExit("Enable phase 1 monitoring in the panel first.")
        ready = True
        for role, (count, checked) in page.values.items():
            first = baseline.setdefault(role, checked)
            ready &= count >= 3 and checked > first and 0 <= time.time() - checked < 45
        print("Consecutive reads:", {r: v[0] for r,v in page.values.items()}, flush=True)
        if ready:
            print("PASS: both accounts have fresh, repeated observations. No orders sent.")
            return
        time.sleep(10)
    raise SystemExit("Monitoring not verified. Check each role in the dashboard.")


if __name__ == "__main__":
    main()
