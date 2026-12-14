"""Add newly published Citi Bike monthly files to data/ref/citibike_keys.txt (Jersey City files are skipped)."""
import re
import urllib.request
import xml.etree.ElementTree as ET

from common import REF

BUCKET = "https://s3.amazonaws.com/tripdata"
NS = {"s": "http://s3.amazonaws.com/doc/2006-03-01/"}
MONTHLY = re.compile(r"^(\d{6})-citibike-tripdata(\.csv)?\.zip$")


def list_bucket():
    keys, token = [], None
    while True:
        url = f"{BUCKET}/?list-type=2" + (f"&continuation-token={urllib.parse.quote(token)}" if token else "")
        x = ET.fromstring(urllib.request.urlopen(url, timeout=60).read())
        keys += [(c.find("s:Key", NS).text, int(c.find("s:Size", NS).text)) for c in x.findall("s:Contents", NS)]
        t = x.find("s:NextContinuationToken", NS)
        if t is None:
            return keys
        token = t.text


if __name__ == "__main__":
    path = REF / "citibike_keys.txt"
    lines = [l for l in path.read_text().split("\n") if l.strip()]
    newest = max(m[1] for l in lines if (m := MONTHLY.match(l.split()[0])))
    new = sorted((k, s) for k, s in list_bucket() if (m := MONTHLY.match(k)) and m[1] > newest)
    if new:
        path.write_text("\n".join(lines + [f"{k} {s}" for k, s in new]) + "\n")
    print(f"{len(new)} new Citi Bike files:", " ".join(k for k, _ in new))
