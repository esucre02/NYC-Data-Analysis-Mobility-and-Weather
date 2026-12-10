import sys, urllib.request, xml.etree.ElementTree as ET, os, ssl
base, prefix = sys.argv[1], sys.argv[2]
ns={'s':'http://s3.amazonaws.com/doc/2006-03-01/'}
tok=None; out=[]
ctx=ssl.create_default_context(cafile=os.path.expanduser('~/.ccr/ca-bundle.crt')) if os.path.exists(os.path.expanduser('~/.ccr/ca-bundle.crt')) else None
while True:
    url=f"{base}/?list-type=2&prefix={prefix}"+(f"&continuation-token={urllib.parse.quote(tok)}" if tok else "")
    x=ET.fromstring(urllib.request.urlopen(url, context=ctx).read())
    for c in x.findall('s:Contents',ns): out.append((c.find('s:Key',ns).text, int(c.find('s:Size',ns).text)))
    t=x.find('s:NextContinuationToken',ns)
    if t is None: break
    tok=t.text
for k,s in out: print(k, s)
